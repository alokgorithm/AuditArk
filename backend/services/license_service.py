"""Offline license keys and the free trial.

A license key is  AK1.<payload>.<signature>  (both base64url). The payload is
JSON — who it is for, the plan, when it expires and optionally which PC — and
the signature is Ed25519 over the payload bytes. Keys are made with
tools/license_tool.py using the developer's private key, which never ships;
the app only holds the matching public key below, so it can check keys with
no internet, and nobody can make a valid key without the private key.

Without a valid license the app runs a 30-day trial with everything enabled.
After it ends the app keeps working, but exported files carry a
"trial copy" watermark (see watermark_export).
"""

import base64
import hashlib
import io
import json
import sqlite3
from datetime import date, datetime, timedelta

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

# Public half of the developer's signing key (tools/license_tool.py init).
PUBLIC_KEY_B64 = "y5olOir44palwDRm1Ile6DQbYd_Ek1Sp4pMFgg903MM"

PREFIX = "AK1"
TRIAL_DAYS = 30
TRIAL_MARK = "AuditArk trial copy - not licensed"
PLANS = {
    "trial": "Trial", "personal": "Personal", "professional": "Professional", "firm": "Firm",
    "institution": "Institution", "pilot": "Pilot (free)",
}

_SETTING_KEY = "license_key"
_SETTING_TRIAL = "trial_started"
_SETTING_SEEN = "license_last_seen"


class LicenseError(ValueError):
    """The key is not a valid AuditArk license (message is shown to the user)."""


def _b64decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def machine_id() -> str:
    """Short, stable ID of this Windows installation (shown to the user; used to lock a key to a PC)."""
    raw = ""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            raw = winreg.QueryValueEx(k, "MachineGuid")[0]
    except OSError:
        import platform
        import uuid
        raw = f"{platform.node()}-{uuid.getnode()}"
    digest = hashlib.sha256(f"auditark:{raw}".encode()).hexdigest().upper()
    return "-".join(digest[i:i + 4] for i in range(0, 16, 4))


def parse_key(key: str, public_key_b64: str | None = None) -> dict:
    """Check a key's signature and shape; returns its payload. Does not check expiry or PC."""
    key = "".join((key or "").split())  # keys pasted from email/WhatsApp may wrap
    parts = key.split(".")
    if len(parts) != 3 or parts[0] != PREFIX:
        raise LicenseError("This is not an AuditArk license key. Paste the whole key, starting with AK1.")
    try:
        payload_bytes, signature = _b64decode(parts[1]), _b64decode(parts[2])
    except (ValueError, TypeError) as e:
        raise LicenseError("The license key is damaged — paste it again exactly as you received it.") from e
    try:
        public = Ed25519PublicKey.from_public_bytes(_b64decode(public_key_b64 or PUBLIC_KEY_B64))
        public.verify(signature, payload_bytes)
    except (InvalidSignature, ValueError) as e:
        raise LicenseError("This license key is not valid.") from e
    try:
        payload = json.loads(payload_bytes)
    except ValueError as e:
        raise LicenseError("This license key is not valid.") from e
    if not isinstance(payload, dict) or not payload.get("name"):
        raise LicenseError("This license key is not valid.")
    return payload


def _setting(conn, key):
    row = conn.execute("SELECT value FROM user_settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row else None


def _set(conn, key, value):
    if value is None:
        conn.execute("DELETE FROM user_settings WHERE key = ?", (key,))
    else:
        conn.execute("INSERT INTO user_settings (key, value) VALUES (?, ?) "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
    conn.commit()


def _today(conn, today: date | None) -> tuple[date, bool]:
    """Today's date, and whether the clock was turned back (a common way to stretch a trial)."""
    now = today or date.today()
    seen = _setting(conn, _SETTING_SEEN)
    turned_back = False
    if seen:
        try:
            last = date.fromisoformat(seen)
            turned_back = now < last - timedelta(days=2)
            if now > last:
                _set(conn, _SETTING_SEEN, now.isoformat())
        except ValueError:
            _set(conn, _SETTING_SEEN, now.isoformat())
    else:
        _set(conn, _SETTING_SEEN, now.isoformat())
    return now, turned_back


def status(conn: sqlite3.Connection, today: date | None = None) -> dict:
    """What the app is allowed to do right now, for the Settings screen and the export watermark."""
    now, turned_back = _today(conn, today)
    info = {"machine_id": machine_id(), "trial_days": TRIAL_DAYS}

    key = _setting(conn, _SETTING_KEY)
    problem = None
    if key:
        try:
            lic = parse_key(key)
            expires = lic.get("expires")
            lock = lic.get("machine")
            if lock and lock != info["machine_id"]:
                problem = "This license is for a different computer."
            elif expires and now > date.fromisoformat(expires):
                info.update(state="license_expired", name=lic["name"], plan=PLANS.get(lic.get("plan"), lic.get("plan")),
                            expires=expires, license_id=lic.get("id"), watermark=True,
                            message=f"Your license expired on {expires}. Renew it to remove the watermark on exports.")
                return info
            else:
                days_left = (date.fromisoformat(expires) - now).days if expires else None
                info.update(state="licensed", name=lic["name"], plan=PLANS.get(lic.get("plan"), lic.get("plan")),
                            email=lic.get("email"), expires=expires, days_left=days_left,
                            license_id=lic.get("id"), machine_locked=bool(lock), watermark=False)
                return info
        except LicenseError as e:
            problem = str(e)

    started = _setting(conn, _SETTING_TRIAL)
    if not started:
        started = now.isoformat()
        _set(conn, _SETTING_TRIAL, started)
    ends = date.fromisoformat(started) + timedelta(days=TRIAL_DAYS)
    days_left = max(0, (ends - now).days)
    if turned_back or days_left == 0:
        info.update(state="trial_expired", trial_ends=ends.isoformat(), days_left=0, watermark=True,
                    message=problem or "Your free trial has ended. Exports now carry a trial watermark "
                                       "until you enter a license key.")
    else:
        info.update(state="trial", trial_ends=ends.isoformat(), days_left=days_left, watermark=False,
                    message=problem)
    return info


def activate(conn: sqlite3.Connection, key: str, today: date | None = None) -> dict:
    lic = parse_key(key)
    lock = lic.get("machine")
    if lock and lock != machine_id():
        raise LicenseError("This license key was issued for a different computer. "
                           f"Send your Machine ID ({machine_id()}) to get a key for this PC.")
    now = today or date.today()
    if lic.get("expires") and now > date.fromisoformat(lic["expires"]):
        raise LicenseError(f"This license key expired on {lic['expires']}.")
    _set(conn, _SETTING_KEY, "".join(key.split()))
    return status(conn, today)


def deactivate(conn: sqlite3.Connection, today: date | None = None) -> dict:
    _set(conn, _SETTING_KEY, None)
    return status(conn, today)


# ── Export watermark after the trial ────────────────────────────────────────

def needs_watermark(conn: sqlite3.Connection) -> bool:
    try:
        return bool(status(conn).get("watermark"))
    except Exception:
        return False  # never block someone's export because of a licensing glitch


def _stamp_pdf(data: bytes) -> bytes:
    from pypdf import PdfReader, PdfWriter
    from reportlab.lib.colors import Color
    from reportlab.pdfgen import canvas

    reader, writer = PdfReader(io.BytesIO(data)), PdfWriter()
    overlays = {}
    for page in reader.pages:
        w, h = float(page.mediabox.width), float(page.mediabox.height)
        if (w, h) not in overlays:
            buf = io.BytesIO()
            c = canvas.Canvas(buf, pagesize=(w, h))
            c.setFillColor(Color(0.85, 0.1, 0.1, alpha=0.18))
            c.setFont("Helvetica-Bold", min(w, h) / 13)
            c.translate(w / 2, h / 2)
            c.rotate(35)
            c.drawCentredString(0, 0, "TRIAL COPY - NOT LICENSED")
            c.rotate(-35)
            c.setFont("Helvetica", 9)
            c.setFillColor(Color(0.6, 0.1, 0.1, alpha=0.9))
            c.drawCentredString(0, -h / 2 + 14, "Created with an unlicensed copy of AuditArk")
            c.save()
            overlays[(w, h)] = PdfReader(io.BytesIO(buf.getvalue())).pages[0]
        page.merge_page(overlays[(w, h)])
        writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _stamp_excel(data: bytes) -> bytes:
    from openpyxl import load_workbook
    from openpyxl.styles import Font
    wb = load_workbook(io.BytesIO(data))
    for ws in wb.worksheets:
        for hf in (ws.oddHeader, ws.evenHeader, ws.firstHeader):
            hf.center.text = TRIAL_MARK.upper()
            hf.center.color = "C00000"
        note = ws.cell(ws.max_row + 2, 1, f"{TRIAL_MARK} — enter a license key in AuditArk Settings "
                                         "to remove this note.")
        note.font = Font(bold=True, color="C00000")
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def watermark_export(conn: sqlite3.Connection, buf, fmt: str):
    """Return the export unchanged while licensed or in trial; otherwise with a trial watermark."""
    if not needs_watermark(conn):
        return buf
    data = buf.getvalue() if hasattr(buf, "getvalue") else bytes(buf)
    if fmt == "pdf":
        data = _stamp_pdf(data)
    elif fmt == "excel":
        data = _stamp_excel(data)
    elif fmt == "csv":
        data = data + f"\r\n{TRIAL_MARK}\r\n".encode("utf-8")
    return io.BytesIO(data)
