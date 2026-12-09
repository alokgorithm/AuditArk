"""Reports page exports: every report type as PDF and Excel, same figures as on screen."""

import io

import pypdfium2 as pdfium
import pytest
from openpyxl import load_workbook

from database.connection import get_db
from services.receipt_service import insert_receipt

BILLS = [
    {"vendor": "Report Test Traders", "date": "2031-03-02", "invoice_no": "RT-1", "amount": 1000, "tax": 50,
     "total": 1050, "hostel_no": 7, "category": "Groceries", "account_no": "1234567890", "ifsc": "PUNB0000100"},
    {"vendor": "Report Test Traders", "date": "2031-03-20", "invoice_no": "RT-2", "amount": 200000, "tax": 0,
     "total": 200000, "hostel_no": 7, "category": "Groceries"},
    {"vendor": "Other Supplier", "date": "2031-04-05", "invoice_no": "OS-9", "amount": 300, "tax": 0,
     "total": 300, "hostel_no": 7, "category": "Maintenance"},
]


@pytest.fixture(scope="module", autouse=True)
def bills(auth_client):
    batch = auth_client.post("/api/batches", json={"name": "Report export batch"}).json()
    with get_db() as conn:
        for b in BILLS:
            insert_receipt(conn, {**b, "batch_id": batch["id"], "status": "reviewed"})


CASES = {
    "vendor": "vendor=REPORT TEST TRADERS",
    "monthly": "month=3&year=2031",
    "hostel": "hostel_no=7&month=3&year=2031",
    "yearly": "year=2031",
}


@pytest.mark.parametrize("kind", CASES)
def test_pdf(auth_client, kind):
    resp = auth_client.get(f"/api/reports/{kind}/export?format=pdf&{CASES[kind]}")
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "application/pdf"
    text = pdfium.PdfDocument(resp.content)[0].get_textpage().get_text_range()
    expected = "2,01,350" if kind == "yearly" else "2,01,050"   # Indian digit grouping
    assert expected in text


@pytest.mark.parametrize("kind", CASES)
def test_excel_has_totals_formula(auth_client, kind):
    resp = auth_client.get(f"/api/reports/{kind}/export?format=excel&{CASES[kind]}")
    assert resp.status_code == 200, resp.text
    ws = load_workbook(io.BytesIO(resp.content)).active
    values = [c.value for row in ws.iter_rows() for c in row]
    assert "TOTAL" in values
    assert any(isinstance(v, str) and v.startswith("=SUM(") for v in values)


def test_yearly_has_three_sections(auth_client):
    resp = auth_client.get(f"/api/reports/yearly/export?format=excel&{CASES['yearly']}")
    values = [c.value for row in load_workbook(io.BytesIO(resp.content)).active.iter_rows() for c in row]
    assert {"Month-wise trend", "Vendor-wise totals", "Category-wise totals"} <= set(values)


@pytest.mark.parametrize("kind, query", [("monthly", "year=2031"), ("hostel", "month=3&year=2031"),
                                          ("vendor", ""), ("yearly", "")])
def test_missing_filters_give_clear_error(auth_client, kind, query):
    resp = auth_client.get(f"/api/reports/{kind}/export?format=pdf&{query}")
    assert resp.status_code == 400 and "Please choose" in resp.json()["detail"]


def test_unknown_report(auth_client):
    assert auth_client.get("/api/reports/weekly/export?year=2031").status_code == 400
