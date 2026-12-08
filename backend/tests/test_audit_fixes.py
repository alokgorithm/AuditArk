"""Regression tests for startup/DB health checks, path security, export safety, transactions, and OCR retry."""

import csv
import io
import json
import zipfile
from pathlib import Path

import pytest
from openpyxl import load_workbook

import config
from database.connection import get_db
from services import template_service
from services.receipt_service import insert_receipt
from tests.conftest import TEST_DATA_DIR, TEST_TOKEN


def test_health_reports_db_and_token_status(client, auth_client):
    unauth = client.get("/api/health")
    assert unauth.status_code == 200
    body = unauth.json()
    assert body["status"] == "ok"
    assert body["db_ready"] is True
    assert body["auth_required"] is True
    assert body["token_valid"] is False

    authed = auth_client.get("/api/health")
    assert authed.status_code == 200
    assert authed.json()["token_valid"] is True
    assert authed.json()["db_ready"] is True

    query_tok = client.get(f"/api/health?token={TEST_TOKEN}")
    assert query_tok.json()["token_valid"] is True


def test_static_data_blocks_db_and_backups_even_when_authenticated(client, auth_client):
    assert client.get("/data/receipts.db").status_code == 401
    assert auth_client.get("/data/receipts.db").status_code == 403
    assert auth_client.get("/data/receipts.db-wal").status_code == 403
    assert auth_client.get("/data/backups/anything.zip").status_code == 403


def test_zip_upload_blocks_path_traversal(auth_client):
    batch = auth_client.post("/api/batches", json={"name": "ZipSlip Test"}).json()

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../../escaped.png", b"\x89PNG\r\n\x1a\n")

    resp = auth_client.post(
        f"/api/batches/{batch['id']}/upload",
        files=[("files", ("evil.zip", buf.getvalue(), "application/zip"))],
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["zip_images"] == 0
    assert body["errors"] and "Unsafe" in body["errors"][0]
    assert not (Path(TEST_DATA_DIR).parent / "escaped.png").exists()
    assert not (Path(TEST_DATA_DIR) / "escaped.png").exists()


def test_post_export_pdf_blocks_path_traversal_and_allows_exports_dir(auth_client, tmp_path):
    row = {
        "vendor": "A & B <Traders>",
        "date": "2026-03-01",
        "invoice_no": "INV-1",
        "amount": 100.0,
        "tax": 10.0,
        "total": 110.0,
        "hostel_no": "1",
        "remarks": "test",
    }

    outside = tmp_path / "outside_evil.pdf"
    resp = auth_client.post("/api/export/pdf", json={"path": str(outside), "data": [row]})
    assert resp.status_code == 400
    assert not outside.exists()

    rel_escape = auth_client.post("/api/export/pdf", json={"path": "../../rel_evil.pdf", "data": [row]})
    assert rel_escape.status_code == 400

    valid = auth_client.post("/api/export/pdf", json={"path": "safe_report.pdf", "data": [row]})
    assert valid.status_code == 200, valid.text
    assert Path(valid.json()["path"]).resolve().is_relative_to(config.EXPORTS_DIR.resolve())
    assert Path(valid.json()["path"]).is_file()


def test_spreadsheet_exports_neutralize_formula_injection_and_pdf_escapes_xml(auth_client):
    batch = auth_client.post("/api/batches", json={"name": "ExportSafety Batch"}).json()
    with get_db() as conn:
        insert_receipt(conn, {
            "batch_id": batch["id"],
            "vendor": "=CMD|' /C calc'!A0 & <Co>",
            "date": "2026-04-02",
            "invoice_no": "+1+2",
            "amount": 500,
            "tax": 25,
            "total": 525,
            "remarks": "@SUM(1,1) & <script>",
            "status": "reviewed",
        })

    templates = auth_client.get("/api/templates").json()
    ledger_tpl = next(t for t in templates if t.get("layout") == "table")

    # CSV v2 neutralizes formula prefixes
    csv_resp = auth_client.get(f"/api/export/csv/v2?template_id={ledger_tpl['id']}&batch_id={batch['id']}")
    assert csv_resp.status_code == 200, csv_resp.text
    rows = list(csv.reader(io.StringIO(csv_resp.content.decode("utf-8-sig"))))
    joined = "\n".join(",".join(r) for r in rows)
    assert "'=CMD" in joined
    assert "'+1+2" in joined or "'@SUM" in joined

    # Excel v2 neutralizes formula cells while keeping SUM formula intact
    xlsx_resp = auth_client.get(f"/api/export/excel/v2?template_id={ledger_tpl['id']}&batch_id={batch['id']}")
    assert xlsx_resp.status_code == 200, xlsx_resp.text
    ws = load_workbook(io.BytesIO(xlsx_resp.content)).active
    cell_vals = [str(c.value) for row in ws.iter_rows() for c in row if c.value is not None]
    assert any(v.startswith("'=CMD") for v in cell_vals)
    assert any(v.startswith("=SUM(") for v in cell_vals)

    # PDF v2 handles XML special characters (&, <, >) without crashing
    pdf_resp = auth_client.get(f"/api/export/pdf/v2?template_id={ledger_tpl['id']}&batch_id={batch['id']}")
    assert pdf_resp.status_code == 200, pdf_resp.text
    assert pdf_resp.content[:4] == b"%PDF"

    # Legacy PDF vendor export also handles &, <, > safely
    vend_pdf = auth_client.get(f"/api/export/pdf", params={"report_type": "vendor", "vendor": "CMD C CALC CO"})
    assert vend_pdf.status_code == 200
    assert vend_pdf.content[:4] == b"%PDF"


def test_template_create_rolls_back_atomically_inside_get_db():
    with pytest.raises(RuntimeError):
        with get_db() as conn:
            tpl = template_service.create_template(conn, {
                "template_name": "ShouldRollbackTemplate",
                "table_columns_json": json.dumps([{"field": "vendor", "label": "Vendor"}]),
            })
            assert tpl["template_name"] == "ShouldRollbackTemplate"
            raise RuntimeError("boom")

    with get_db() as conn:
        row = conn.execute(
            "SELECT id FROM export_templates WHERE template_name = ?",
            ("ShouldRollbackTemplate",),
        ).fetchone()
        assert row is None


def test_retry_failed_ocr_updates_all_fields_and_blocks_traversal(auth_client, monkeypatch):
    batch = auth_client.post("/api/batches", json={"name": "RetryOCR Batch"}).json()
    img_dir = Path(TEST_DATA_DIR) / "images" / str(batch["id"])
    img_dir.mkdir(parents=True, exist_ok=True)
    ok_img = img_dir / "retry_ok.png"
    ok_img.write_bytes(b"fake-img")

    with get_db() as conn:
        rid_ok = insert_receipt(conn, {
            "batch_id": batch["id"],
            "image_path": f"images/{batch['id']}/retry_ok.png",
            "remarks": "OCR failed: earlier crash",
            "status": "pending",
        })
        rid_bad = insert_receipt(conn, {
            "batch_id": batch["id"],
            "image_path": "../../outside.png",
            "remarks": "OCR failed: earlier crash",
            "status": "pending",
        })

    monkeypatch.setattr(
        "routes.receipts.process_receipt_image",
        lambda _p: {
            "vendor_name": "Kiran Traders Pvt Ltd",
            "date": "14/02/2026",
            "invoice_number": "KT-99",
            "sub_total": "1000.00",
            "total_tax": "50.00",
            "grand_total": "1050.00",
            "hostel_number": "3",
            "account_number": "123456",
            "ifsc_code": "SBIN0001234",
            "confidence": 0.91,
            "gstin": "06ABCDE1234F1Z5",
            "pan": "ABCDE1234F",
            "currency": "INR",
            "payment_method": "UPI",
            "due_date": "28/02/2026",
            "discount": "10.00",
            "po_number": "PO-42",
            "place_of_supply": "Haryana",
            "phone": "9999999999",
        },
    )

    resp = auth_client.post("/api/receipts/retry-ocr")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["retried"] == 1
    assert any(e["id"] == rid_bad for e in data["errors"])

    updated = auth_client.get(f"/api/receipts/{rid_ok}").json()
    assert updated["status"] == "extracted"
    assert updated["remarks"] is None
    assert updated["normalized_vendor"] == "KIRAN TRADERS PVT LTD"
    assert updated["gstin"] == "06ABCDE1234F1Z5"
    assert updated["currency"] == "INR"
    assert updated["confidence"] == 0.91
    assert updated["phone"] == "9999999999"


def test_build_export_context_reads_ledger_total_and_tax():
    from services.query_engine import query_receipts
    from services.template_context import build_export_context

    with get_db() as conn:
        batch = conn.execute("INSERT INTO batches (name) VALUES (?)", ("Context Batch",)).lastrowid
        insert_receipt(conn, {
            "batch_id": batch,
            "vendor": "Context Vendor",
            "date": "2026-04-05",
            "amount": 1000.0,
            "tax": 180.0,
            "total": 1180.0,
            "status": "reviewed",
        })
        _, recs = query_receipts(conn, batch_id=batch)
        ctx = build_export_context(conn, recs, {"batch_id": batch})

    assert ctx["total_amount"] == 1180.0
    assert ctx["total_tax"] == 180.0
    assert "One Thousand One Hundred and Eighty Rupees Only" in ctx["total_amount_words"]
