"""PDF invoice input: text-layer extraction, rendering, scan endpoint and batch upload."""

import base64
import io

import pytest
from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from services import pdf_service


def make_invoice_pdf(pages: int = 1) -> bytes:
    """Two-column invoice like the SuperStore set: labels on the left, values far right."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for page in range(pages):
        c.setFont("Helvetica-Bold", 20)
        c.drawString(50, 790, "Kiran Traders")
        c.setFont("Helvetica", 11)
        c.drawString(50, 760, "Invoice No: KT-2291")
        c.drawString(50, 745, "Date: 14/02/2026")
        c.drawString(50, 700, "Basmati Rice 25kg")
        c.drawRightString(540, 700, "2,400.00")
        c.drawString(350, 640, "Subtotal:")
        c.drawRightString(540, 640, "2,400.00")
        c.drawString(350, 625, "GST 5%:")
        c.drawRightString(540, 625, "120.00")
        c.drawString(350, 610, "Total:")
        c.drawRightString(540, 610, "2,520.00")
        c.drawString(50, 580, f"Page {page + 1}")
        c.showPage()
    c.save()
    return buf.getvalue()


def make_scanned_pdf() -> bytes:
    """A PDF that is only a picture (no text layer), like a scanner produces."""
    img = Image.new("RGB", (1200, 600), "white")
    ImageDraw.Draw(img).rectangle([100, 100, 1100, 500], outline="black", width=4)
    img_buf = io.BytesIO()
    img.save(img_buf, format="PNG")
    img_buf.seek(0)

    from reportlab.lib.utils import ImageReader
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(1200, 600))
    c.drawImage(ImageReader(img_buf), 0, 0, width=1200, height=600)
    c.showPage()
    c.save()
    return buf.getvalue()


def test_labels_and_values_share_a_line():
    pdf = pdf_service.open_pdf(make_invoice_pdf())
    lines = pdf_service.extract_lines(pdf)
    assert "Total: 2,520.00" in lines
    assert "Subtotal: 2,400.00" in lines
    assert lines[0] == "Kiran Traders"
    assert pdf_service.has_text_layer(lines)


def test_scanned_pdf_has_no_text_layer():
    pdf = pdf_service.open_pdf(make_scanned_pdf())
    assert not pdf_service.has_text_layer(pdf_service.extract_lines(pdf))


def test_render_stacks_pages_into_one_png():
    one = Image.open(io.BytesIO(pdf_service.render_png(pdf_service.open_pdf(make_invoice_pdf(1)))))
    two = Image.open(io.BytesIO(pdf_service.render_png(pdf_service.open_pdf(make_invoice_pdf(2)))))
    assert one.format == "PNG"
    assert two.height == 2 * one.height
    assert two.width == one.width


def test_page_cap_limits_rendering():
    many = pdf_service.open_pdf(make_invoice_pdf(pdf_service.MAX_PAGES + 2))
    one = Image.open(io.BytesIO(pdf_service.render_png(pdf_service.open_pdf(make_invoice_pdf(1)))))
    capped = Image.open(io.BytesIO(pdf_service.render_png(many)))
    assert capped.height == pdf_service.MAX_PAGES * one.height


def test_invalid_pdf_raises():
    with pytest.raises(pdf_service.PdfError):
        pdf_service.open_pdf(b"not a pdf at all")


def _scan(client, data: bytes, name="invoice.pdf", ctype="application/pdf"):
    return client.post("/api/ocr/scan", files={"file": (name, data, ctype)})


def test_scan_endpoint_reads_pdf_text_layer(auth_client):
    resp = _scan(auth_client, make_invoice_pdf())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["source"] == "pdf_text"
    assert body["vendor"] == "Kiran Traders"
    assert body["invoice_no"] == "KT-2291"
    assert body["date"] == "2026-02-14"
    assert float(body["total"]) == 2520.00
    png = base64.b64decode(body["preview_png"])
    assert Image.open(io.BytesIO(png)).format == "PNG"


def test_scan_endpoint_accepts_pdf_by_extension(auth_client):
    """Some browsers send an empty or generic content type for PDFs."""
    resp = _scan(auth_client, make_invoice_pdf(), ctype="application/octet-stream")
    assert resp.status_code == 200
    assert resp.json()["source"] == "pdf_text"


def test_scan_endpoint_rejects_broken_pdf(auth_client):
    resp = _scan(auth_client, b"%PDF-1.4 truncated garbage")
    assert resp.status_code == 400


def test_scan_endpoint_ocrs_scanned_pdf(auth_client):
    resp = _scan(auth_client, make_scanned_pdf())
    assert resp.status_code == 200, resp.text
    assert resp.json()["source"] == "pdf_ocr"


def test_batch_upload_stores_pdf_as_png_receipt(auth_client):
    batch = auth_client.post("/api/batches", json={"name": "PDF batch"}).json()
    resp = auth_client.post(
        f"/api/batches/{batch['id']}/upload",
        files=[("files", ("../../kiran.pdf", make_invoice_pdf(), "application/pdf"))],
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["images"] == 1

    receipts = auth_client.get(f"/api/receipts?batch_id={batch['id']}").json()
    items = receipts["receipts"] if isinstance(receipts, dict) else receipts
    assert len(items) == 1
    assert items[0]["image_path"] == f"images/{batch['id']}/kiran.png"
    assert float(items[0]["total"]) == 2520.00

    # Same PDF again is recognised as a duplicate.
    again = auth_client.post(
        f"/api/batches/{batch['id']}/upload",
        files=[("files", ("kiran-copy.pdf", make_invoice_pdf(), "application/pdf"))],
    ).json()
    assert len(again["duplicates"]) == 1
