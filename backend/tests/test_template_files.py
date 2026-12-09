"""Template catalog, .auditark-template export/import, and gallery thumbnails."""

import base64
import io
import json

from PIL import Image


def _templates(client):
    return client.get("/api/templates").json()


def _by_name(client, name):
    return next(t for t in _templates(client) if t["template_name"] == name)


def test_catalog_has_categories_and_new_templates(auth_client):
    builtin = [t for t in _templates(auth_client) if t["is_system"] == 1]
    cats = {t["category"] for t in builtin}
    assert {"vouchers", "registers", "gst", "statements", "claims", "hostel"} <= cats
    names = {t["template_name"] for t in builtin}
    assert {"Petty Cash Book", "Petty Cash Voucher", "Expense Reimbursement Claim",
            "Mess Purchase Register", "Purchase Register"} <= names


def test_generic_voucher_certificate_is_neutral(auth_client):
    tpl = _by_name(auth_client, "AuditArk Purchase Voucher")
    text = json.dumps(json.loads(tpl["voucher_json"])["certificate"])
    assert "Warden" not in text and "MHMC" not in text and "Received By" in text


def test_export_import_round_trip_with_embedded_logo(auth_client):
    png = io.BytesIO()
    Image.new("RGB", (40, 20), "navy").save(png, format="PNG")
    logo = auth_client.post("/api/templates/upload-logo",
                            files={"file": ("logo.png", png.getvalue(), "image/png")}).json()
    source = auth_client.post(f"/api/templates/{_by_name(auth_client, 'Purchase Register')['id']}/duplicate").json()
    auth_client.put(f"/api/templates/{source['id']}", json={"logo_path": logo["logo_url"], "template_name": "My Register"})

    exported = auth_client.get(f"/api/templates/{source['id']}/export")
    assert exported.status_code == 200
    assert exported.headers["content-disposition"].endswith('.auditark-template"')
    doc = exported.json()
    assert doc["format"] == "auditark-template" and "logo_path" in doc["images"]

    imported = auth_client.post("/api/templates/import",
                                files={"file": ("My_Register.auditark-template", exported.content, "application/json")})
    assert imported.status_code == 200, imported.text
    new = imported.json()
    assert new["template_name"] == "My Register (2)"
    assert new["logo_path"].startswith("/data/logos/") and new["logo_path"] != logo["logo_url"]
    assert new["is_system"] == 0 and new["category"] == "registers"
    assert auth_client.get(new["logo_path"]).status_code == 200


def test_import_drops_references_to_local_files(auth_client):
    doc = {"format": "auditark-template", "version": 1, "images": {},
           "template": {"template_name": "Sneaky", "table_columns_json": "[]",
                        "logo_path": "C:/Windows/System32/secret.png",
                        "watermark_image_path": "/brand/auditark_watermark.png"}}
    resp = auth_client.post("/api/templates/import",
                            files={"file": ("x.auditark-template", json.dumps(doc).encode(), "application/json")})
    assert resp.status_code == 200
    assert resp.json()["logo_path"] is None
    assert resp.json()["watermark_image_path"] == "/brand/auditark_watermark.png"


def test_import_rejects_bad_files(auth_client):
    for payload in (b"not json", json.dumps({"format": "other"}).encode(),
                    json.dumps({"format": "auditark-template", "version": 99, "template": {}}).encode()):
        resp = auth_client.post("/api/templates/import",
                                files={"file": ("x.auditark-template", payload, "application/json")})
        assert resp.status_code == 400


def test_thumbnails_for_table_and_voucher_templates(auth_client):
    for name in ("AuditArk Standard Ledger", "AuditArk Purchase Voucher", "Petty Cash Voucher"):
        tpl = _by_name(auth_client, name)
        resp = auth_client.get(f"/api/templates/{tpl['id']}/thumbnail?width=200")
        assert resp.status_code == 200, (name, resp.text)
        img = Image.open(io.BytesIO(resp.content))
        assert img.format == "PNG" and img.width == 200
