"""License keys, the 30-day trial and the export watermark after it.

Keys here are signed with a throwaway test key (the real public key is swapped out),
so the developer's private key is never needed.
"""

import base64
import io
import json
import sqlite3
from datetime import date, timedelta

import pypdfium2 as pdfium
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from openpyxl import load_workbook

from database.connection import get_db
from services import license_service as ls

TODAY = date(2026, 9, 27)
_PRIVATE = Ed25519PrivateKey.generate()
_PUBLIC = base64.urlsafe_b64encode(_PRIVATE.public_key().public_bytes(
    serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode().rstrip("=")


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def make_key(private=_PRIVATE, **payload) -> str:
    body = json.dumps({"v": 1, "id": "AK-TEST", "name": "Test Hostel", "plan": "pilot", **payload}).encode()
    return f"AK1.{_b64(body)}.{_b64(private.sign(body))}"


@pytest.fixture(autouse=True)
def test_public_key(monkeypatch):
    monkeypatch.setattr(ls, "PUBLIC_KEY_B64", _PUBLIC)


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE user_settings (key TEXT PRIMARY KEY, value TEXT)")
    yield c
    c.close()


# ── keys ────────────────────────────────────────────────────────────────────

def test_valid_key_parses_even_when_wrapped():
    key = make_key(expires="2027-09-27")
    wrapped = key[:30] + "\n  " + key[30:]
    assert ls.parse_key(wrapped)["name"] == "Test Hostel"


@pytest.mark.parametrize("bad", ["", "hello", "AK1.abc", "XX1.a.b"])
def test_garbage_is_rejected(bad):
    with pytest.raises(ls.LicenseError):
        ls.parse_key(bad)


def test_edited_key_is_rejected():
    prefix, body, sig = make_key(expires="2027-01-01").split(".")
    forged = json.loads(base64.urlsafe_b64decode(body + "=="))
    forged["expires"] = "2099-01-01"
    with pytest.raises(ls.LicenseError):
        ls.parse_key(f"{prefix}.{_b64(json.dumps(forged).encode())}.{sig}")


def test_key_from_someone_elses_private_key_is_rejected():
    with pytest.raises(ls.LicenseError):
        ls.parse_key(make_key(private=Ed25519PrivateKey.generate()))


def test_machine_id_is_stable_and_formatted():
    mid = ls.machine_id()
    assert mid == ls.machine_id() and len(mid) == 19 and mid.count("-") == 3


# ── trial ───────────────────────────────────────────────────────────────────

def test_trial_counts_down_then_expires(conn):
    s = ls.status(conn, TODAY)
    assert (s["state"], s["days_left"], s["watermark"]) == ("trial", 30, False)
    assert ls.status(conn, TODAY + timedelta(days=29))["days_left"] == 1
    s = ls.status(conn, TODAY + timedelta(days=30))
    assert (s["state"], s["watermark"]) == ("trial_expired", True)


def test_turning_the_clock_back_does_not_extend_the_trial(conn):
    ls.status(conn, TODAY)
    ls.status(conn, TODAY + timedelta(days=40))  # trial over
    assert ls.status(conn, TODAY + timedelta(days=5))["state"] == "trial_expired"


# ── activation ──────────────────────────────────────────────────────────────

def test_activate_then_expire_then_remove(conn):
    s = ls.activate(conn, make_key(expires="2027-09-27"), TODAY)
    assert (s["state"], s["name"], s["plan"], s["days_left"], s["watermark"]) == \
        ("licensed", "Test Hostel", "Pilot (free)", 365, False)
    s = ls.status(conn, date(2027, 9, 28))
    assert (s["state"], s["watermark"]) == ("license_expired", True)
    assert ls.deactivate(conn, date(2027, 9, 28))["state"] in ("trial", "trial_expired")


def test_perpetual_key(conn):
    s = ls.activate(conn, make_key(), TODAY)
    assert s["state"] == "licensed" and s["expires"] is None


def test_expired_key_cannot_be_activated(conn):
    with pytest.raises(ls.LicenseError, match="expired"):
        ls.activate(conn, make_key(expires="2026-01-01"), TODAY)


def test_key_locked_to_another_pc_is_refused(conn):
    with pytest.raises(ls.LicenseError, match="different computer"):
        ls.activate(conn, make_key(machine="0000-0000-0000-0000"), TODAY)
    s = ls.activate(conn, make_key(machine=ls.machine_id()), TODAY)
    assert s["state"] == "licensed" and s["machine_locked"]


# ── watermark ───────────────────────────────────────────────────────────────

def _expire_trial(conn):
    ls.status(conn, TODAY - timedelta(days=60))
    ls._set(conn, "license_last_seen", (date.today() - timedelta(days=1)).isoformat())


def test_no_watermark_during_trial(conn):
    buf = io.BytesIO(b"%PDF-unchanged")
    assert ls.watermark_export(conn, buf, "pdf") is buf


def test_pdf_excel_csv_are_marked_after_trial(conn):
    from reportlab.pdfgen import canvas
    _expire_trial(conn)
    pdf = io.BytesIO()
    c = canvas.Canvas(pdf)
    c.drawString(100, 700, "Ledger")
    c.showPage()
    c.drawString(100, 700, "Page two")
    c.save()
    out = ls.watermark_export(conn, io.BytesIO(pdf.getvalue()), "pdf").getvalue()
    doc = pdfium.PdfDocument(out)
    assert len(doc) == 2
    for page in doc:
        text = page.get_textpage().get_text_range()
        assert "TRIAL COPY" in text and ("Ledger" in text or "Page two" in text)

    from openpyxl import Workbook
    wb = Workbook()
    wb.active["A1"] = "Data"
    x = io.BytesIO()
    wb.save(x)
    ws = load_workbook(io.BytesIO(ls.watermark_export(conn, x, "excel").getvalue())).active
    assert ws["A1"].value == "Data"
    assert any("trial copy" in str(c.value or "") for row in ws.iter_rows() for c in row)

    assert ls.watermark_export(conn, io.BytesIO(b"a,b\r\n"), "csv").getvalue().endswith(b"not licensed\r\n")


# ── API ─────────────────────────────────────────────────────────────────────

@pytest.fixture
def clean_license_settings():
    yield
    with get_db() as c:
        for k in ("license_key", "trial_started", "license_last_seen"):
            c.execute("DELETE FROM user_settings WHERE key = ?", (k,))
        c.commit()


def test_api_activate_and_remove(auth_client, clean_license_settings):
    assert auth_client.get("/api/license").json()["state"] == "trial"
    bad = auth_client.post("/api/license", json={"key": "nonsense"})
    assert bad.status_code == 400 and "AK1" in bad.json()["detail"]
    ok = auth_client.post("/api/license", json={"key": make_key(expires="2099-01-01")})
    assert ok.status_code == 200 and ok.json()["state"] == "licensed"
    assert auth_client.delete("/api/license").json()["state"] == "trial"


def test_api_exports_watermarked_after_trial(auth_client, clean_license_settings):
    with get_db() as c:
        ls._set(c, "trial_started", (date.today() - timedelta(days=45)).isoformat())
    resp = auth_client.get("/api/reports/yearly/export?format=pdf&year=2026")
    assert resp.status_code == 200
    assert "TRIAL COPY" in pdfium.PdfDocument(resp.content)[0].get_textpage().get_text_range()
    auth_client.post("/api/license", json={"key": make_key(expires="2099-01-01")})
    resp = auth_client.get("/api/reports/yearly/export?format=pdf&year=2026")
    assert "TRIAL COPY" not in pdfium.PdfDocument(resp.content)[0].get_textpage().get_text_range()
