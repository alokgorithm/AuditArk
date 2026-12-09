"""Tests for Baseline DocTR OCR integration, preprocessing, line sorting, and offline weights."""

import io
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw

from services.bill_extractor import (
    ALL_FIELD_NAMES,
    BillEngine,
    MAX_IMAGE_DIM,
    MIN_IMAGE_DIM,
    _configure_doctr_cache,
)
from routes.ocr import _normalize_date_for_input


def test_offline_doctr_cache_resolves_to_bundled_assets(monkeypatch):
    monkeypatch.delenv("DOCTR_CACHE_DIR", raising=False)
    _configure_doctr_cache()
    cache_dir = Path(os.environ["DOCTR_CACHE_DIR"])
    assert (cache_dir / "models" / "db_mobilenet_v3_large-21748dd0.pt").is_file()
    assert (cache_dir / "models" / "crnn_vgg16_bn-0417f351.pt").is_file()


def test_preprocess_outputs_rgb_and_caps_dimension():
    eng = BillEngine.__new__(BillEngine)

    gray = np.zeros((100, 200), dtype=np.uint8)
    bgra = np.zeros((100, 200, 4), dtype=np.uint8)
    huge = np.zeros((2400, 3200, 3), dtype=np.uint8)

    assert eng._preprocess(gray).shape == (100, 200, 3)
    assert eng._preprocess(bgra).shape == (100, 200, 3)
    resized = eng._preprocess(huge)
    assert resized.shape[2] == 3
    assert max(resized.shape[:2]) == MAX_IMAGE_DIM


def test_extract_doctr_lines_orders_words_and_lines_cleanly():
    w = lambda val, x0, conf: SimpleNamespace(
        value=val, geometry=((x0, 0.1), (x0 + 0.1, 0.15)), confidence=conf
    )
    line_bottom = SimpleNamespace(
        words=[w("3900.00", 0.5, 0.96), w("Grand", 0.1, 0.90), w("Total", 0.25, 0.94)],
        geometry=((0.1, 0.8), (0.6, 0.85)),
    )
    line_top = SimpleNamespace(
        words=[w("BROTHERS", 0.4, 0.92), w("PARKASH", 0.1, 0.88)],
        geometry=((0.1, 0.1), (0.6, 0.15)),
    )
    doc = SimpleNamespace(
        pages=[SimpleNamespace(blocks=[SimpleNamespace(lines=[line_bottom]), SimpleNamespace(lines=[line_top])])]
    )

    lines, flat, conf = BillEngine._extract_doctr_lines(doc)
    assert lines == ["PARKASH BROTHERS", "Grand Total 3900.00"]
    assert flat == "PARKASH BROTHERS Grand Total 3900.00"
    assert abs(conf - 0.92) < 1e-4


def test_scan_endpoint_runs_baseline_doctr_on_png_image(auth_client):
    img = Image.new("RGB", (900, 500), "white")
    draw = ImageDraw.Draw(img)
    lines = [
        "SHARMA HARDWARE TRADERS",
        "TAX INVOICE",
        "Invoice No: SH-2045",
        "Date: 14-02-2026",
        "Grand Total: 2520.00",
    ]
    for idx, line in enumerate(lines):
        draw.text((40, 40 + idx * 70), line, fill="black")

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    resp = auth_client.post(
        "/api/ocr/scan",
        files={"file": ("synthetic_bill.png", buf.getvalue(), "image/png")},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["source"] == "image"
    assert body["ocr_line_count"] >= 4
    assert body["confidence"] > 0.5
    assert "SHARMA" in (body["vendor"] or "").upper()
    assert float(body["total"]) == 2520.0


def test_preprocess_upscales_small_rasters():
    eng = BillEngine.__new__(BillEngine)
    small_web = np.zeros((474, 670, 3), dtype=np.uint8)
    upscaled = eng._preprocess(small_web)
    assert max(upscaled.shape[:2]) == MIN_IMAGE_DIM


def test_doctr_visual_row_clustering_keeps_right_aligned_amounts_with_labels():
    box = lambda val, x0, y0, x1, y1, conf=0.95: SimpleNamespace(
        words=[SimpleNamespace(value=val, geometry=((x0, y0), (x1, y1)), confidence=conf)],
        geometry=((x0, y0), (x1, y1)),
    )
    # Right-column R750.00 has a 1px smaller y_center than VAT (15%); INVOICE spans tall heading height
    boxes = [
        box("Invoice Date", 0.1, 0.12, 0.25, 0.14),
        box("07/05/2025", 0.27, 0.12, 0.38, 0.14),
        box("INVOICE", 0.70, 0.12, 0.90, 0.19),
        box("Due Date", 0.1, 0.17, 0.25, 0.19),
        box("22/05/2025", 0.27, 0.17, 0.38, 0.19),
        box("R750.00", 0.80, 0.720, 0.90, 0.740),
        box("VAT (15%)", 0.65, 0.722, 0.77, 0.742),
    ]
    doc = SimpleNamespace(pages=[SimpleNamespace(blocks=[SimpleNamespace(lines=boxes)])])
    lines, _, _ = BillEngine._extract_doctr_lines(doc)
    assert "VAT (15%) R750.00" in lines
    assert any("Invoice Date 07/05/2025" in ln for ln in lines)
    assert any("Due Date 22/05/2025" in ln for ln in lines)


def test_clear_digital_invoice_regressions():
    za_lines = [
        "SELLER",
        "Acme Logistics Pty Ltd",
        "Invoice Number 639",
        "Invoice Date 07/05/2025",
        "Your Products 6 Items 1,000.00 6,000.00 900.00",
        "Discount 1 -1,000.00 -1,000.00 -150.00",
        "Subtotal R5,000.00",
        "FIVE THOUSAND SEVEN HUNDRED FIFTY ZAR AND 00 CENTS",
        "VAT (15%) R750.00",
        "Total to Pay R5,750.00",
    ]
    r_za = BillEngine.extract(za_lines, " ".join(za_lines), fields=ALL_FIELD_NAMES)
    assert (r_za["grand_total"], r_za["sub_total"], r_za["total_tax"], r_za["currency"]) == (5750.0, 5000.0, 750.0, "ZAR")

    simple_lines = [
        "Your Company, Inc.",
        "INVOICE NUMBER |536524",
        "INVOICE DATE October: 21, 2015",
        "Sales Tax Rate: 5.00%",
        "SUBTOTAL 2400.00",
        "TAX 120.00",
        "FREIGHT",
        "$2520.00",
    ]
    r_simple = BillEngine.extract(simple_lines, " ".join(simple_lines), fields=ALL_FIELD_NAMES)
    assert r_simple["invoice_number"] == "536524"
    assert _normalize_date_for_input(r_simple["date"]) == "2015-10-21"
    assert (r_simple["sub_total"], r_simple["total_tax"], r_simple["grand_total"]) == (2400.0, 120.0, 2520.0)
    assert r_simple["shipping_amount"] is None

    lawn_lines = ["INVOICE NO: 76543", "INVOICE DATE. 12/23/24", "DUE DATE: 01/02/25", "AMOUNT DUE $248.98"]
    assert _normalize_date_for_input(BillEngine.extract(lawn_lines, " ".join(lawn_lines), fields=ALL_FIELD_NAMES)["date"]) == "2024-12-23"

    x2_lines = ["RECEIPT", "BILL TO", "John Smith", "2 Court Square", "East Repair Inc.", "RECEIPT TOTAL $154.06"]
    assert BillEngine.extract(x2_lines, " ".join(x2_lines), fields=ALL_FIELD_NAMES)["vendor_name"] == "East Repair Inc."

    x7_lines = ["Culbertson", "Hotel", "RECEIPT", "Parking 3 days $15.00 $45.00", "Total $616.25"]
    assert BillEngine.extract(x7_lines, " ".join(x7_lines), fields=ALL_FIELD_NAMES)["vendor_name"] == "Culbertson Hotel"

    cad_lines = ["Invoice # 2379", "FOUR THOUSAND FIVE HUNDRED CAD AND 60 CENTS", "Total $4,542.60"]
    assert BillEngine.extract(cad_lines, " ".join(cad_lines), fields=ALL_FIELD_NAMES)["currency"] == "CAD"
