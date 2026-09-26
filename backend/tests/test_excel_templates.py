"""The user's own Excel form as an export template."""

import io
import json

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from database.connection import get_db
from services import excel_template_service as xl
from services.receipt_service import insert_receipt

RECEIPTS = [
    {"id": 1, "vendor": "Parkash Brothers", "date": "2026-02-03", "invoice_no": "PB-2", "amount": 1200,
     "tax": 90, "total": 1290},
    {"id": 2, "vendor": "Gupta Electricals", "date": "2026-02-01", "invoice_no": "GE-7", "amount": 1400,
     "tax": 200, "total": 1600},
    {"id": 3, "vendor": "Parkash Brothers", "date": "2026-02-02", "invoice_no": "PB-1", "amount": 2000,
     "tax": 75, "total": 2075},
]
CONTEXT = {"institution_name": "Test College", "batch_name": "Feb", "total_amount": 4965}


def _form() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Register"
    ws["A1"] = "{{institution_name}} — {{batch_name}}"
    ws.merge_cells("A1:D1")
    ws.append(["Sr", "Date", "Vendor", "Total"])
    ws.append(["{{row.sr}}", "{{row.date}}", "{{row.vendor}}", "{{row.total}}"])
    ws["D3"].fill = PatternFill("solid", fgColor="FFFF00")
    ws["D3"].font = Font(bold=True)
    ws.append(["", "", "Total", "=SUM(D3:D3)"])
    ws.append(["Checked by", "", "", ""])
    ws.merge_cells("A5:B5")
    ws.append(["", "", "Grand", "{{sum.total}}"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.fixture
def form_file(tmp_path):
    f = tmp_path / "form.xlsx"
    f.write_bytes(_form())
    return f


def test_inspect_reports_markers():
    report = xl.inspect(_form())
    assert "institution_name" in report["placeholders"]
    assert {"sr", "date", "vendor", "total"} <= set(report["row_fields"])


def test_inspect_rejects_non_excel():
    with pytest.raises(xl.ExcelTemplateError):
        xl.inspect(b"not an excel file")


def test_inspect_warns_about_unknown_markers():
    wb = Workbook()
    wb.active["A1"] = "{{row.colour}}"
    buf = io.BytesIO()
    wb.save(buf)
    assert xl.inspect(buf.getvalue())["warnings"]


def test_fill_repeats_row_with_styles_and_extends_sum(form_file):
    ws = load_workbook(xl.fill(form_file, RECEIPTS, CONTEXT)).active
    assert ws["A1"].value == "Test College — Feb"
    # sorted by date: GE-7 (01), PB-1 (02), PB-2 (03)
    assert [ws.cell(r, 3).value for r in (3, 4, 5)] == ["Gupta Electricals", "Parkash Brothers", "Parkash Brothers"]
    assert [ws.cell(r, 4).value for r in (3, 4, 5)] == [1600, 2075, 1290]
    assert [ws.cell(r, 1).value for r in (3, 4, 5)] == [1, 2, 3]
    assert ws["D5"].fill.fgColor.rgb.endswith("FFFF00") and ws["D5"].font.bold
    assert ws["D6"].value == "=SUM(D3:D5)"
    assert "A7:B7" in {str(r) for r in ws.merged_cells.ranges}
    assert ws["D8"].value == 4965


def test_fill_one_sheet_per_vendor(form_file):
    wb = load_workbook(xl.fill(form_file, RECEIPTS, CONTEXT, group_by="vendor"))
    assert sorted(wb.sheetnames) == ["Gupta Electricals", "Parkash Brothers"]
    ws = wb["Parkash Brothers"]
    assert ws["D4"].value == 1290 and ws["D5"].value == "=SUM(D3:D4)"


def test_starter_workbook_is_a_valid_template():
    report = xl.inspect(xl.starter_workbook())
    assert report["row_fields"] and not report["warnings"]


def test_preview_png(form_file):
    png = xl.preview_png(xl.fill(form_file, RECEIPTS, CONTEXT), 300)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


# ── API ─────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def excel_setup(auth_client):
    batch = auth_client.post("/api/batches", json={"name": "Excel form batch"}).json()
    with get_db() as conn:
        for r in RECEIPTS:
            insert_receipt(conn, {**{k: v for k, v in r.items() if k != "id"}, "batch_id": batch["id"],
                                  "status": "reviewed"})
    up = auth_client.post("/api/templates/excel-file",
                          files={"file": ("Our Register.xlsx", _form(), "application/octet-stream")})
    assert up.status_code == 200, up.text
    info = up.json()
    tpl = auth_client.post("/api/templates", json={
        "template_name": "Our Excel Register", "template_type": "excel", "layout": "excel_file",
        "category": "registers", "source_file": info["path"], "table_columns_json": "[]",
        "voucher_json": json.dumps({"group_by": "none"}),
    })
    assert tpl.status_code == 200, tpl.text
    return batch["id"], tpl.json(), info


def test_upload_rejects_other_files(auth_client):
    resp = auth_client.post("/api/templates/excel-file", files={"file": ("x.csv", b"a,b", "text/csv")})
    assert resp.status_code == 400


def test_upload_returns_markers(excel_setup):
    _, _, info = excel_setup
    assert info["path"].startswith("/data/excel_templates/") and "total" in info["row_fields"]


def test_export_fills_user_form(auth_client, excel_setup):
    batch_id, tpl, _ = excel_setup
    resp = auth_client.get(f"/api/export/excel/v2?template_id={tpl['id']}&batch_id={batch_id}")
    assert resp.status_code == 200, resp.text
    ws = load_workbook(io.BytesIO(resp.content)).active
    assert [ws.cell(r, 4).value for r in (3, 4, 5)] == [1600, 2075, 1290]


def test_export_group_by_vendor(auth_client, excel_setup):
    batch_id, tpl, _ = excel_setup
    resp = auth_client.get(f"/api/export/excel/v2?template_id={tpl['id']}&batch_id={batch_id}&group_by=vendor")
    assert len(load_workbook(io.BytesIO(resp.content)).sheetnames) == 2


def test_pdf_export_is_refused(auth_client, excel_setup):
    batch_id, tpl, _ = excel_setup
    resp = auth_client.get(f"/api/export/pdf/v2?template_id={tpl['id']}&batch_id={batch_id}")
    assert resp.status_code == 400


def test_thumbnail_and_starter(auth_client, excel_setup):
    _, tpl, _ = excel_setup
    assert auth_client.get(f"/api/templates/{tpl['id']}/thumbnail").content[:4] == b"\x89PNG"
    starter = auth_client.get("/api/templates/excel-starter")
    assert starter.status_code == 200 and xl.inspect(starter.content)["row_fields"]


def test_template_file_round_trip_embeds_workbook(auth_client, excel_setup):
    batch_id, tpl, _ = excel_setup
    exported = auth_client.get(f"/api/templates/{tpl['id']}/export").content
    doc = json.loads(exported)
    assert doc["images"]["source_file"]["ext"] == ".xlsx"
    doc["template"]["source_file"] = "/data/receipts.db"  # must be ignored in favour of the embedded file
    imported = auth_client.post("/api/templates/import",
                                files={"file": ("t.auditark-template", json.dumps(doc).encode(), "application/json")})
    assert imported.status_code == 200, imported.text
    new = imported.json()
    assert new["source_file"] != tpl["source_file"] and new["source_file"].startswith("/data/excel_templates/")
    resp = auth_client.get(f"/api/export/excel/v2?template_id={new['id']}&batch_id={batch_id}")
    assert resp.status_code == 200
