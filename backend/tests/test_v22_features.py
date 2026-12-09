"""2.2 features: OCR queue, duplicates, confidence + review, validation, vendor
defaults, budgets, encrypted backups, watch folder, search, users/roles +
signed audit log, Tally/GST exports."""

import io
import os
import struct
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path

import pytest

from database.connection import get_db
from services import (audit_service, auth_service, ocr_queue, ocr_service, secure_backup,
                      validation_service as vs, watch_service)

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00"
       b"\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x9a\xa0\xa3"
       b"\x00\x00\x00\x00IEND\xaeB`\x82")
TODAY = date.today().isoformat()

# Every test needs the app started (DB initialised, queue worker running).
pytestmark = pytest.mark.usefixtures("auth_client")


def _png(tag: str) -> bytes:
    """A distinct 'image' per test (duplicate detection hashes the bytes)."""
    return PNG + tag.encode()


@pytest.fixture
def fake_ocr(monkeypatch):
    calls = []

    def fake(path, fields=None):
        calls.append(path)
        return {
            "vendor_name": "Queue Test Traders", "invoice_number": f"Q-{len(calls)}",
            "date": TODAY, "sub_total": "100.00", "total_tax": "18.00", "grand_total": "118.00",
            "field_confidence": {"vendor": 0.55, "total": 0.97}, "ocr_text": "QUEUE TEST TRADERS zebrafish",
            "confidence": 0.8,
        }

    monkeypatch.setattr(ocr_service, "process_receipt_image", fake)
    return calls


def _batch(client, name="v22") -> int:
    r = client.post("/api/batches", json={"name": name, "source_folder": "t"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _insert(**fields) -> int:
    from services.receipt_service import insert_receipt
    with get_db() as conn:
        b = conn.execute("INSERT INTO batches (name) VALUES ('direct')").lastrowid
        return insert_receipt(conn, {"batch_id": b, "status": "extracted", **fields})


# ── validation ─────────────────────────────────────────────────────────────

def test_gstin_checksum():
    assert vs.gstin_checksum_ok("27AAPFU0939F1ZV")
    assert not vs.gstin_checksum_ok("27AAPFU0939F1ZX")


def _codes(r):
    with get_db() as conn:
        ctx = vs.build_context(conn)
    return {i["code"] for i in vs.validate(r, ctx)}


def test_validation_rules():
    future = (date.today() + timedelta(days=10)).isoformat()
    codes = _codes({"vendor": "A", "date": future, "amount": 100, "tax": 18, "total": 200,
                    "ifsc": "SBIN1001234", "gstin": "27AAPFU0939F1ZX"})
    assert {"future_date", "total_mismatch", "ifsc_format", "gstin_checksum"} <= codes
    ok = _codes({"vendor": "A", "date": TODAY, "amount": 100, "tax": 18, "total": 118,
                 "ifsc": "SBIN0001234", "gstin": "27AAPFU0939F1ZV"})
    assert not ok & {"future_date", "total_mismatch", "ifsc_format", "gstin_checksum", "gstin_format"}
    assert "large_amount" in _codes({"vendor": "A", "date": TODAY, "total": 5_000_000})


def test_duplicate_by_content(auth_client):
    first = _insert(vendor="Dup Check Stores", invoice_no="INV-0099", date=TODAY, total=500)
    second = _insert(vendor="DUP CHECK STORES", invoice_no="inv 0099", date=TODAY, total=500)
    r = auth_client.get(f"/api/receipts/{second}").json()
    dup = [i for i in r["issues"] if i["code"] == "duplicate_invoice"]
    assert dup and dup[0]["related_id"] == first
    groups = auth_client.get("/api/duplicates").json()["groups"]
    assert any({first, second} <= set(g["ids"]) for g in groups)
    # Drafts are checked too, before they are saved.
    res = auth_client.post("/api/validate", json={"receipts": [
        {"vendor": "Dup Check Stores", "invoice_no": "INV0099", "date": TODAY, "total": 1}]}).json()
    assert any(i["code"] == "duplicate_invoice" for i in res["results"][0])


# ── vendor defaults ────────────────────────────────────────────────────────

def test_vendor_defaults_fill_blanks(auth_client):
    v = auth_client.post("/api/vendors", json={"name": "Default Milk Dairy",
                                               "default_category": "Dairy", "default_hostel_no": 7})
    assert v.status_code == 200, v.text
    rid = _insert(vendor="Default Milk Dairy", total=40, date=TODAY)
    r = auth_client.get(f"/api/receipts/{rid}").json()
    assert r["category"] == "Dairy" and r["hostel_no"] == 7
    # An explicit value wins over the default.
    rid2 = _insert(vendor="Default Milk Dairy", total=41, date=TODAY, category="Snacks")
    assert auth_client.get(f"/api/receipts/{rid2}").json()["category"] == "Snacks"


# ── OCR queue ──────────────────────────────────────────────────────────────

def test_queue_processes_files_and_detects_duplicates(auth_client, fake_ocr):
    bid = _batch(auth_client, "queue")
    files = [("files", ("a.png", _png("qa"), "image/png")), ("files", ("b.png", _png("qb"), "image/png"))]
    r = auth_client.post(f"/api/queue/batches/{bid}", files=files)
    assert r.status_code == 200, r.text
    assert r.json()["queued"] == 2
    assert ocr_queue.wait_idle(20)
    st = auth_client.get("/api/queue", params={"batch_id": bid}).json()
    assert st["counts"]["done"] == 2
    # Queued files become drafts of the batch, not database receipts.
    assert all(j["receipt_id"] is None and j["draft_id"] for j in st["jobs"] if j["status"] == "done")
    drafts = auth_client.get(f"/api/staging/{bid}/drafts").json()["drafts"]
    assert len(drafts) == 2 and {d["status"] for d in drafts} == {"new"}
    assert drafts[0]["field_confidence"]["vendor"] == 0.55
    assert auth_client.get("/api/receipts", params={"batch_id": bid}).json()["count"] == 0
    # Same image again -> duplicate, no second receipt.
    auth_client.post(f"/api/queue/batches/{bid}", files=[("files", ("again.png", _png("qa"), "image/png"))])
    assert ocr_queue.wait_idle(20)
    st = auth_client.get("/api/queue", params={"batch_id": bid}).json()
    assert st["counts"]["duplicate"] == 1


def test_queue_pause_fail_and_retry(auth_client, fake_ocr, monkeypatch):
    bid = _batch(auth_client, "queue-retry")
    auth_client.post("/api/queue/pause")
    try:
        auth_client.post(f"/api/queue/batches/{bid}", files=[("files", ("p.png", _png("qp"), "image/png"))])
        time.sleep(0.5)
        assert auth_client.get("/api/queue", params={"batch_id": bid}).json()["counts"]["queued"] == 1
    finally:
        broken = monkeypatch.setattr  # make the next OCR fail
        broken(ocr_service, "process_receipt_image", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("blurry")))
        auth_client.post("/api/queue/resume")
    assert ocr_queue.wait_idle(20)
    st = auth_client.get("/api/queue", params={"batch_id": bid}).json()
    assert st["counts"]["failed"] == 1
    assert "blurry" in next(j for j in st["jobs"] if j["status"] == "failed")["error"]
    monkeypatch.setattr(ocr_service, "process_receipt_image",
                        lambda *a, **k: {"vendor_name": "Retry Co", "grand_total": "9.00", "date": TODAY})
    assert auth_client.post("/api/queue/retry", json={}).json()["requeued"] >= 1
    assert ocr_queue.wait_idle(20)
    assert auth_client.get("/api/queue", params={"batch_id": bid}).json()["counts"]["done"] == 1


# ── review queue ───────────────────────────────────────────────────────────

def test_review_queue_orders_problems_first(auth_client):
    clean = _insert(vendor="Clean Co", total=118, amount=100, tax=18, date=TODAY,
                    field_confidence={"vendor": 0.99, "total": 0.99})
    shaky = _insert(vendor="Shaky Co", total=118, amount=100, tax=18, date=TODAY,
                    field_confidence={"vendor": 0.4, "total": 0.99})
    broken = _insert(vendor="Broken Co", total=999, amount=100, tax=18, date=TODAY)
    q = auth_client.get("/api/review-queue").json()["receipts"]
    order = [r["id"] for r in q]
    assert order.index(broken) < order.index(shaky) < order.index(clean)
    assert next(r for r in q if r["id"] == shaky)["low_confidence_fields"] == ["vendor"]
    # Reviewed receipts leave the queue.
    auth_client.patch(f"/api/receipts/{shaky}/status", json={"status": "reviewed"})
    assert shaky not in [r["id"] for r in auth_client.get("/api/review-queue").json()["receipts"]]


# ── search ─────────────────────────────────────────────────────────────────

def test_full_text_search_over_ocr_text(auth_client):
    rid = _insert(vendor="Searchable Mart", total=10, date=TODAY, ocr_text="Paneer 2kg\nMango lassi 6")
    hits = auth_client.get("/api/search", params={"q": "lass"}).json()["results"]
    assert rid in [h["id"] for h in hits]
    assert "[[" in next(h for h in hits if h["id"] == rid)["snippet"]
    # Edits are indexed (trigger), deletes drop out.
    auth_client.put(f"/api/receipts/{rid}", json={"remarks": "quokka"})
    assert rid in [h["id"] for h in auth_client.get("/api/search", params={"q": "quokka"}).json()["results"]]
    auth_client.delete(f"/api/receipts/{rid}")
    assert rid not in [h["id"] for h in auth_client.get("/api/search", params={"q": "quokka"}).json()["results"]]
    # FTS syntax in the input is treated as text.
    assert auth_client.get("/api/search", params={"q": 'NEAR( "x -y:*'}).status_code == 200


# ── budgets ────────────────────────────────────────────────────────────────

def test_budgets_and_trend(auth_client):
    r = auth_client.post("/api/budgets", json={"scope": "hostel", "scope_value": "42",
                                               "monthly_limit": 1000, "warn_pct": 80})
    assert r.status_code == 201, r.text
    _insert(vendor="Budget Co", total=900, date=TODAY, hostel_no=42)
    st = auth_client.get("/api/budgets/status").json()
    b = next(x for x in st["budgets"] if x["scope_value"] == "42")
    assert b["level"] == "warn" and b["pct"] == 90.0
    _insert(vendor="Budget Co", total=200, date=TODAY, hostel_no=42)
    st = auth_client.get("/api/budgets/status").json()
    assert next(x for x in st["alerts"] if x["scope_value"] == "42")["level"] == "over"
    assert auth_client.post("/api/budgets", json={"scope": "hostel", "scope_value": "42",
                                                  "monthly_limit": 5}).status_code == 400
    tr = auth_client.get("/api/budgets/trend", params={"months": 3, "group": "hostel"}).json()
    assert len(tr["months"]) == 3 and tr["months"][-1] == TODAY[:7]
    h42 = next(s for s in tr["series"] if s["name"] == "Hostel 42")
    assert h42["values"][-1] >= 1100


# ── Tally / GST ────────────────────────────────────────────────────────────

def test_tally_xml_balances_and_splits_tax(auth_client):
    auth_client.put("/api/settings/accounting", json={"company_state_code": "06"})
    local = _insert(vendor="Local Supplier", invoice_no="L-1", date=TODAY, amount=1000, tax=180,
                    total=1180, gstin="06AAPFU0939F1ZB")
    other = _insert(vendor="Mumbai Supplier", invoice_no="M-1", date=TODAY, amount=1000, tax=180,
                    total=1180.4, gstin="27AAPFU0939F1ZV")
    r = auth_client.get("/api/exports/tally", params={"date_from": TODAY, "date_to": TODAY})
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    root = ET.fromstring(r.content)
    vouchers = {v.findtext("REFERENCE"): v for v in root.iter("VOUCHER")}
    for ref in ("L-1", "M-1"):
        amounts = [float(e.findtext("AMOUNT")) for e in vouchers[ref].iter("ALLLEDGERENTRIES.LIST")]
        assert abs(sum(amounts)) < 0.005, (ref, amounts)
    ledgers = lambda v: {e.findtext("LEDGERNAME") for e in v.iter("ALLLEDGERENTRIES.LIST")}  # noqa: E731
    assert {"Input CGST", "Input SGST"} <= ledgers(vouchers["L-1"])
    assert "Input IGST" in ledgers(vouchers["M-1"]) and "Round Off" in ledgers(vouchers["M-1"])
    assert any(l.get("NAME") == "Local Supplier" for l in root.iter("LEDGER"))

    csv_text = auth_client.get("/api/exports/gst-register", params={"date_from": TODAY}).content.decode("utf-8-sig")
    line = next(l for l in csv_text.splitlines() if "M-1" in l)
    assert "27AAPFU0939F1ZV" in line and "180.00" in line and "Maharashtra" in line
    assert local and other


# ── encrypted backups ──────────────────────────────────────────────────────

def test_encryption_roundtrip_and_tamper(tmp_path):
    src = tmp_path / "plain.bin"
    src.write_bytes(os.urandom(secure_backup.CHUNK * 2 + 123))
    salt = os.urandom(16)
    key = secure_backup._derive("correct horse", salt, **secure_backup.KDF)
    header = {"kdf": "scrypt", **secure_backup.KDF, "salt": salt.hex(), "chunk": secure_backup.CHUNK}
    enc = tmp_path / "x.aabak"
    secure_backup.encrypt_file(src, enc, key, header)
    out = tmp_path / "out.bin"
    secure_backup.decrypt_file(enc, out, "correct horse")
    assert out.read_bytes() == src.read_bytes()
    with pytest.raises(secure_backup.SecureBackupError, match="Wrong password"):
        secure_backup.decrypt_file(enc, out, "wrong")
    data = bytearray(enc.read_bytes())
    data[-5] ^= 1
    (tmp_path / "t.aabak").write_bytes(bytes(data))
    with pytest.raises(secure_backup.SecureBackupError):
        secure_backup.decrypt_file(tmp_path / "t.aabak", out, "correct horse")
    # Dropping the last chunk is detected too.
    first_len = struct.unpack(">I", enc.read_bytes()[7:11])[0]
    body_start = 7 + 4 + first_len
    (n,) = struct.unpack(">I", enc.read_bytes()[body_start:body_start + 4])
    (tmp_path / "cut.aabak").write_bytes(enc.read_bytes()[:body_start + 4 + 12 + n])
    with pytest.raises(secure_backup.SecureBackupError, match="cut short"):
        secure_backup.decrypt_file(tmp_path / "cut.aabak", out, "correct horse")


def test_scheduled_encrypted_backup_and_restore(auth_client, tmp_path):
    folder = tmp_path / "usb"
    folder.mkdir()
    assert auth_client.put("/api/secure-backups", json={"enabled": True, "folder": str(folder)}).status_code == 400
    assert auth_client.post("/api/secure-backups/password", json={"password": "s3cret-pass"}).status_code == 200
    assert auth_client.put("/api/secure-backups", json={"enabled": True, "folder": str(folder),
                                                        "keep": 2}).status_code == 200
    marker = _insert(vendor="Before Backup Ltd", total=77, date=TODAY)
    r = auth_client.post("/api/secure-backups/run")
    assert r.status_code == 200, r.text
    path = r.json()["path"]
    assert Path(path).read_bytes()[:7] == secure_backup.MAGIC
    assert b"Before Backup" not in Path(path).read_bytes()  # really encrypted
    for _ in range(2):
        auth_client.post("/api/secure-backups/run")
    assert len(auth_client.get("/api/secure-backups").json()["files"]) == 2  # pruned to keep=2
    newest = auth_client.get("/api/secure-backups").json()["files"][0]["path"]
    auth_client.delete(f"/api/receipts/{marker}")
    bad = auth_client.post("/api/secure-backups/restore", json={"path": newest, "password": "nope"})
    assert bad.status_code == 400
    ok = auth_client.post("/api/secure-backups/restore", json={"path": newest, "password": "s3cret-pass"})
    assert ok.status_code == 200, ok.text
    assert auth_client.get(f"/api/receipts/{marker}").status_code == 200
    auth_client.put("/api/secure-backups", json={"enabled": False})


# ── watch folder ───────────────────────────────────────────────────────────

@pytest.fixture
def no_background_watcher():
    """Scan by hand in this test, without the app's watcher racing us."""
    watch_service.stop()
    if watch_service._thread:
        watch_service._thread.join(timeout=5)
    yield
    watch_service.start()


def test_watch_folder_imports_stable_files_once(auth_client, fake_ocr, tmp_path, no_background_watcher):
    inbox = tmp_path / "scans"
    inbox.mkdir()
    r = auth_client.put("/api/watch", json={"enabled": True, "path": str(inbox), "move_imported": True})
    assert r.status_code == 200, r.text
    f = inbox / "scan001.png"
    f.write_bytes(_png("watch"))
    old = time.time() - 60
    os.utime(f, (old, old))
    assert watch_service.scan_once() == 0          # first sighting: wait for it to settle
    assert watch_service.scan_once() == 1          # unchanged since: import
    assert not f.exists() and list((inbox / "Imported").rglob("scan001.png"))
    assert ocr_queue.wait_idle(20)
    assert watch_service.scan_once() == 0
    # A file still being written (modified just now) is left alone.
    fresh = inbox / "scan002.png"
    fresh.write_bytes(_png("watch2"))
    assert watch_service.scan_once() == 0 and watch_service.scan_once() == 0
    assert fresh.exists()
    batch = auth_client.get("/api/batches").json()
    assert any(b["name"] == f"Watch folder {TODAY}" for b in batch)
    auth_client.put("/api/watch", json={"enabled": False})


# ── audit log ──────────────────────────────────────────────────────────────

def test_audit_chain_detects_tampering(auth_client):
    rid = _insert(vendor="Audited Co", total=10, date=TODAY)
    auth_client.put(f"/api/receipts/{rid}", json={"total": 11})
    audit_service.seal_pending()
    assert auth_client.post("/api/audit/verify").json()["ok"] is True
    events = auth_client.get("/api/audit", params={"entity": "receipt", "entity_id": rid}).json()
    assert [e["action"] for e in events][:2] == ["edit", "create"]
    assert events[0]["details"]["changes"]["total"] == ["10.0", "11.0"]
    with get_db() as conn:
        row = conn.execute("SELECT id, details FROM audit_log WHERE entity='receipt' AND entity_id=? "
                           "AND action='edit'", (str(rid),)).fetchone()
        conn.execute("UPDATE audit_log SET details = ? WHERE id = ?",
                     (row["details"].replace("11.0", "99.0"), row["id"]))
    v = auth_client.post("/api/audit/verify").json()
    assert v["ok"] is False and v["first_bad_id"] == row["id"]
    with get_db() as conn:
        conn.execute("UPDATE audit_log SET details = ? WHERE id = ?", (row["details"], row["id"]))
    assert auth_client.post("/api/audit/verify").json()["ok"] is True


# ── users and roles (last: turns logins on, then off again) ───────────────

@pytest.fixture
def logins(auth_client):
    yield
    with get_db() as conn:
        conn.execute("DELETE FROM users")
    auth_service.invalidate_cache()


def test_roles_and_locking(auth_client, logins):
    TEST_TOKEN = auth_client.headers["X-API-Token"]
    first = auth_client.post("/api/users", json={"username": "boss", "password": "boss-pass",
                                                 "role": "admin"})
    assert first.status_code == 201, first.text
    assert first.json()["recovery_code"] and first.json()["session"]
    assert auth_client.get("/api/batches").status_code == 401        # logins now required
    admin = {"X-API-Token": TEST_TOKEN, "X-Session": first.json()["session"]}
    assert auth_client.get("/api/batches", headers=admin).status_code == 200
    for name, role in (("ena", "entry"), ("aud", "auditor"), ("rev", "reviewer")):
        assert auth_client.post("/api/users", headers=admin, json={
            "username": name, "password": "password1", "role": role}).status_code == 201

    def login(u):
        r = auth_client.post("/api/auth/login", json={"username": u, "password": "password1"})
        assert r.status_code == 200, r.text
        return {"X-API-Token": TEST_TOKEN, "X-Session": r.json()["session"]}

    entry, auditor, reviewer = login("ena"), login("aud"), login("rev")
    assert auth_client.post("/api/auth/login", json={"username": "ena", "password": "x"}).status_code == 401
    rid = _insert(vendor="Role Test", total=5, date=TODAY)
    assert auth_client.put(f"/api/receipts/{rid}", headers=auditor, json={"total": 6}).status_code == 403
    assert auth_client.put(f"/api/receipts/{rid}", headers=entry, json={"total": 6}).status_code == 200
    assert auth_client.patch(f"/api/receipts/{rid}/status", headers=entry,
                             json={"status": "reviewed"}).status_code == 403
    assert auth_client.patch(f"/api/receipts/{rid}/status", headers=reviewer,
                             json={"status": "reviewed"}).status_code == 200
    assert auth_client.patch(f"/api/receipts/{rid}/status", headers=reviewer,
                             json={"status": "locked"}).status_code == 403
    assert auth_client.patch(f"/api/receipts/{rid}/status", headers=auditor,
                             json={"status": "locked"}).status_code == 200
    assert auth_client.put(f"/api/receipts/{rid}", headers=admin, json={"total": 7}).status_code == 423
    assert auth_client.delete(f"/api/receipts/{rid}", headers=admin).status_code == 423
    assert auth_client.get("/api/users", headers=entry).status_code == 403
    assert auth_client.post("/api/audit/verify", headers=auditor).json()["ok"] is True
    # Who did it is recorded.
    events = auth_client.get("/api/audit", headers=auditor,
                             params={"entity": "receipt", "entity_id": rid}).json()
    assert {"ena", "rev", "aud"} <= {e["username"] for e in events}
    # The only admin can't be demoted; recovery code resets a forgotten password.
    boss_id = next(u["id"] for u in auth_client.get("/api/users", headers=admin).json() if u["username"] == "boss")
    assert auth_client.patch(f"/api/users/{boss_id}", headers=admin, json={"role": "entry"}).status_code == 400
    rec = auth_client.post("/api/auth/recover", json={"code": first.json()["recovery_code"],
                                                      "username": "boss", "new_password": "new-boss-pass"})
    assert rec.status_code == 200 and rec.json()["new_recovery_code"]
    assert auth_client.post("/api/auth/recover", json={"code": first.json()["recovery_code"],
                                                       "username": "boss", "new_password": "x" * 8}).status_code == 400


# ── drafts: edit, export, then push or discard ─────────────────────────────

def _drafts(auth_client, bid):
    return auth_client.get(f"/api/staging/{bid}/drafts").json()["drafts"]


def test_draft_session_export_push_some_discard_rest(auth_client, fake_ocr):
    bid = _batch(auth_client, "draft-session")
    files = [("files", (f"d{i}.png", _png(f"draft{i}"), "image/png")) for i in range(3)]
    auth_client.post(f"/api/queue/batches/{bid}", files=files)
    assert ocr_queue.wait_idle(20)
    drafts = _drafts(auth_client, bid)
    assert len(drafts) == 3

    # The screen loads them, edits one and saves; a fourth arrives meanwhile.
    rows = [{**d, "filename": d["image_path"].split("/")[-1]} for d in drafts]
    rows[0]["vendor"] = "Edited Vendor"
    auth_client.post(f"/api/queue/batches/{bid}", files=[("files", ("late.png", _png("late"), "image/png"))])
    assert ocr_queue.wait_idle(20)
    import json as _json
    r = auth_client.post(f"/api/staging/{bid}/save", data={
        "metadata": _json.dumps(rows), "adopted_ids": _json.dumps([d["id"] for d in drafts])})
    assert r.status_code == 200, r.text
    after = _drafts(auth_client, bid)
    assert len(after) == 4, "a save must not drop a draft the screen hasn't loaded yet"
    assert any(d["vendor"] == "Edited Vendor" for d in after)

    # Export the drafts without touching the database.
    before = auth_client.get("/api/receipts").json()["count"]
    vendors_before = len(auth_client.get("/api/vendors").json())
    x = auth_client.post("/api/export/drafts/excel", json={"batch_id": bid, "rows": rows})
    assert x.status_code == 200 and x.content[:2] == b"PK"
    import io
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(x.content))["Raw_Data"]
    assert any("Edited Vendor" in [c.value for c in row] for row in ws.iter_rows())
    assert auth_client.get("/api/receipts").json()["count"] == before
    assert len(auth_client.get("/api/vendors").json()) == vendors_before

    # Push only the first; the rest stay as drafts.
    p = auth_client.post(f"/api/batches/{bid}/push", data={"receipts_json": _json.dumps([rows[0]])})
    assert p.status_code == 200 and p.json()["inserted"] == 1, p.text
    left = _drafts(auth_client, bid)
    assert len(left) == 3 and all(d["vendor"] != "Edited Vendor" for d in left)
    assert auth_client.get("/api/receipts", params={"batch_id": bid}).json()["count"] == 1

    # Discard the rest: nothing more reaches the database.
    assert auth_client.delete(f"/api/staging/{bid}/drafts").json()["deleted"] == 3
    assert _drafts(auth_client, bid) == []
    assert auth_client.get("/api/receipts", params={"batch_id": bid}).json()["count"] == 1


def test_same_image_queued_twice_is_a_duplicate_draft(auth_client, fake_ocr):
    bid = _batch(auth_client, "draft-dup")
    auth_client.post(f"/api/queue/batches/{bid}", files=[("files", ("x.png", _png("dupdraft"), "image/png"))])
    assert ocr_queue.wait_idle(20)
    auth_client.post(f"/api/queue/batches/{bid}", files=[("files", ("y.png", _png("dupdraft"), "image/png"))])
    assert ocr_queue.wait_idle(20)
    st = auth_client.get("/api/queue", params={"batch_id": bid}).json()
    assert st["counts"]["duplicate"] == 1 and len(_drafts(auth_client, bid)) == 1
