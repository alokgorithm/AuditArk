"""Purchase-voucher format: patterns, grouping, numbering, and PDF/Excel/CSV exports."""

import csv
import io
import json
from datetime import date

import pypdfium2 as pdfium
import pytest
from openpyxl import load_workbook

from database.connection import get_db
from services import voucher_service as vs
from services.receipt_service import insert_receipt


@pytest.mark.parametrize("pattern, values, expected", [
    ("[Bill No. {invoice_no}][ — {remarks}]", {"invoice_no": "PB-1", "remarks": "Atta"}, "Bill No. PB-1 — Atta"),
    ("[Bill No. {invoice_no}][ — {remarks}]", {"invoice_no": "PB-1"}, "Bill No. PB-1"),
    ("[Bill No. {invoice_no}][ — {remarks}]", {"remarks": "Wall Fan"}, "Wall Fan"),
    ("[Bill No. {invoice_no}][ — {remarks}]", {}, ""),
    ("For Rs. {amount}/-", {"amount": "1,600"}, "For Rs. 1,600/-"),
])
def test_fill_pattern(pattern, values, expected):
    assert vs.fill_pattern(pattern, values) == expected


@pytest.mark.parametrize("value, expected", [
    (1600, "1,600"), (125430.5, "1,25,430.50"), (10000000, "1,00,00,000"), (999, "999"), (0, "0"),
])
def test_format_inr(value, expected):
    assert vs.format_inr(value) == expected


RECEIPTS = [
    {"id": 1, "vendor": "PARKASH BROTHERS", "date": "2026-02-03", "invoice_no": "PB-2", "total": 1290},
    {"id": 2, "vendor": "Gupta Electricals", "date": "2026-02-01", "invoice_no": "", "total": 1600,
     "remarks": "Wall Fan"},
    {"id": 3, "vendor": "Parkash Brothers", "date": "2026-02-02", "invoice_no": "PB-1", "total": 2075},
]


def test_group_by_vendor_merges_case_variants_and_numbers_in_date_order():
    cfg = vs.load_config({"voucher_json": json.dumps({"numbering": {"prefix": "BB2/", "next": 7}})})
    vouchers = vs.build_vouchers(RECEIPTS, cfg, today=date(2026, 9, 26))
    assert [v["voucher_no"] for v in vouchers] == ["BB2/007", "BB2/008"]
    gupta, parkash = vouchers
    assert gupta["rows"][0]["particulars"] == "Wall Fan"
    assert [r["particulars"] for r in parkash["rows"]] == ["Bill No. PB-1", "Bill No. PB-2"]
    assert parkash["total"] == 3365
    assert parkash["dated"] == "26-09-2026"
    assert vs.next_number_after(vouchers, cfg) == 9


def test_group_by_bill_and_dated_options():
    cfg = vs.load_config({"voucher_json": json.dumps({"group_by": "bill", "dated": "last_bill_date",
                                                      "numbering": {"enabled": False}})})
    vouchers = vs.build_vouchers(RECEIPTS, cfg)
    assert len(vouchers) == 3
    assert all(v["voucher_no"] == "" for v in vouchers)
    assert vouchers[0]["dated"] == "01-02-2026"


def test_pdf_has_bill_page_and_certificate_per_voucher():
    tpl = {"header_text": "HOSTEL\nINSTITUTE"}
    vouchers = vs.build_vouchers(RECEIPTS, vs.load_config(tpl))
    pdf = pdfium.PdfDocument(vs.render_pdf(tpl, vouchers).getvalue())
    assert len(pdf) == 4
    cert = pdf[1].get_textpage().get_text_range()
    assert "One Thousand Six Hundred Rupees Only" in cert
    assert "For Rs. 1,600/-" in cert


def test_long_voucher_continues_on_next_page():
    many = [{"id": i, "vendor": "Big Vendor", "date": "2026-03-01", "invoice_no": f"B-{i}", "total": 10}
            for i in range(60)]
    tpl = {"header_text": "H"}
    vouchers = vs.build_vouchers(many, vs.load_config(tpl))
    pdf = pdfium.PdfDocument(vs.render_pdf(tpl, vouchers).getvalue())
    assert len(pdf) == 3  # two bill pages + certificate
    assert "(continued)" in pdf[1].get_textpage().get_text_range()


# ── API ─────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def voucher_setup(auth_client):
    batch = auth_client.post("/api/batches", json={"name": "Voucher batch"}).json()
    with get_db() as conn:
        for r in RECEIPTS:
            insert_receipt(conn, {**{k: v for k, v in r.items() if k != "id"}, "batch_id": batch["id"],
                                  "status": "reviewed"})
    templates = auth_client.get("/api/templates").json()
    tpl = next(t for t in templates if t["template_name"] == "Hostel Purchase Voucher")
    return batch["id"], tpl


def _next_no(client, tpl_id):
    tpl = client.get(f"/api/templates/{tpl_id}").json()
    return json.loads(tpl["voucher_json"])["numbering"]["next"]


def test_seeded_voucher_template(voucher_setup):
    _, tpl = voucher_setup
    assert tpl["template_name"] == "Hostel Purchase Voucher"
    assert "KURUKSHETRA" in tpl["header_text"]


def test_pdf_export_advances_voucher_number(auth_client, voucher_setup):
    batch_id, tpl = voucher_setup
    before = _next_no(auth_client, tpl["id"])
    resp = auth_client.get(f"/api/export/pdf/v2?template_id={tpl['id']}&batch_id={batch_id}")
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "application/pdf"
    assert len(pdfium.PdfDocument(resp.content)) == 4
    assert _next_no(auth_client, tpl["id"]) == before + 2


def test_reprint_without_using_numbers(auth_client, voucher_setup):
    batch_id, tpl = voucher_setup
    before = _next_no(auth_client, tpl["id"])
    resp = auth_client.get(f"/api/export/csv/v2?template_id={tpl['id']}&batch_id={batch_id}"
                           f"&start_no=41&commit_numbers=false")
    assert resp.status_code == 200
    rows = list(csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig"))))
    assert {r["Vr. No."] for r in rows} == {"041", "042"}
    assert _next_no(auth_client, tpl["id"]) == before


def test_excel_export_one_sheet_per_voucher_and_bill_grouping(auth_client, voucher_setup):
    batch_id, tpl = voucher_setup
    resp = auth_client.get(f"/api/export/excel/v2?template_id={tpl['id']}&batch_id={batch_id}"
                           f"&group_by=bill&commit_numbers=false")
    assert resp.status_code == 200
    wb = load_workbook(io.BytesIO(resp.content))
    assert len(wb.sheetnames) == 3


def test_table_layout_csv_still_works(auth_client, voucher_setup):
    batch_id, _ = voucher_setup
    templates = auth_client.get("/api/templates").json()
    table_tpl = next(t for t in templates if t["layout"] == "table")
    resp = auth_client.get(f"/api/export/csv/v2?template_id={table_tpl['id']}&batch_id={batch_id}")
    assert resp.status_code == 200
    assert len(resp.content.decode("utf-8-sig").strip().splitlines()) == 1 + len(RECEIPTS)


def test_custom_voucher_template_round_trip_and_duplicate(auth_client, voucher_setup):
    _, tpl = voucher_setup
    dup = auth_client.post(f"/api/templates/{tpl['id']}/duplicate").json()
    assert dup["layout"] == "voucher"
    settings = json.loads(dup["voucher_json"])
    settings["particulars"] = "{remarks}"
    updated = auth_client.put(f"/api/templates/{dup['id']}",
                              json={"voucher_json": json.dumps(settings), "header_text": "MY HOSTEL"}).json()
    assert json.loads(updated["voucher_json"])["particulars"] == "{remarks}"
    assert updated["header_text"] == "MY HOSTEL"


def test_voucher_meta_and_preview(auth_client, voucher_setup):
    meta = auth_client.get("/api/templates/meta/voucher").json()
    assert meta["particulars_suggestions"] and "invoice_no" in meta["placeholders"]
    _, tpl = voucher_setup
    payload = {k: v for k, v in tpl.items() if k not in ("id", "created_at", "updated_at")}
    resp = auth_client.post("/api/templates/preview", json=payload)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"


def test_builtin_templates_are_auditark_branded(auth_client):
    templates = auth_client.get("/api/templates").json()
    builtin = [t for t in templates if t["is_system"] == 1]
    names = {t["template_name"] for t in builtin}
    assert "AuditArk Standard Ledger" in names and "AuditArk Purchase Voucher" in names
    assert not any("KURUKSHETRA" in (t["header_text"] or "") for t in builtin)
    assert all(t["primary_color"].upper() not in ("#C62828", "#E65100") for t in builtin)  # no red/orange


def test_brand_images_served_and_used_in_pdf(auth_client, voucher_setup):
    assert auth_client.get("/brand/auditark_watermark.png").status_code == 200
    batch_id, _ = voucher_setup
    templates = auth_client.get("/api/templates").json()
    ledger = next(t for t in templates if t["template_name"] == "AuditArk Standard Ledger")
    resp = auth_client.get(f"/api/export/pdf/v2?template_id={ledger['id']}&batch_id={batch_id}")
    assert resp.status_code == 200
    assert b"/Image" in resp.content  # logo and watermark embedded
