"""2.3: money dashboard (per-currency totals, GST credit, payables), mark paid,
month close, two-person approval, and draft export through templates."""

from datetime import date, timedelta

import pytest

from database.connection import get_db
from services import auth_service, finance_service

pytestmark = pytest.mark.usefixtures("auth_client")

MONTH = "2037-01"          # far from other tests data
DAY = f"{MONTH}-15"


def _insert(**fields) -> int:
    from services.receipt_service import insert_receipt
    with get_db() as conn:
        b = conn.execute("INSERT INTO batches (name) VALUES ('finance')").lastrowid
        return insert_receipt(conn, {"batch_id": b, "status": "extracted", **fields})


def _summary(client, month=MONTH):
    r = client.get("/api/finance/summary", params={"month": month})
    assert r.status_code == 200, r.text
    return r.json()


def test_totals_never_mix_currencies(auth_client):
    auth_client.put("/api/finance/settings", json={"rates": {"USD": 80, "EUR": 90}})
    _insert(vendor="Rupee Mart", total=1000, date=DAY, currency="INR")
    _insert(vendor="Dollar Inc", total=10, date=DAY, currency="USD")
    _insert(vendor="Euro GmbH", total=2, date=DAY, currency="EUR")
    _insert(vendor="Mystery Co", total=5, date=DAY, currency="XYZ")
    s = _summary(auth_client)
    # 1000 + 10*80 + 2*90; the unknown currency is left out, and reported.
    assert s["spent_inr"] == 1980
    cur = {b["currency"]: b for b in s["by_currency"]}
    assert cur["USD"]["total"] == 10 and cur["USD"]["inr"] == 800
    assert cur["XYZ"]["inr"] is None and s["unconverted"] == ["XYZ"]
    assert s["top_vendors"][0]["vendor"].upper().startswith("RUPEE")


def test_gst_credit_needs_a_valid_gstin(auth_client):
    month = "2037-02"
    with get_db() as conn:
        conn.execute("INSERT OR REPLACE INTO user_settings (key, value) VALUES ('accounting', ?)",
                     ('{"company_state_code": "27"}',))
    _insert(vendor="Same State", total=118, tax=18, amount=100, gstin="27AAPFU0939F1ZV", date=f"{month}-02")
    _insert(vendor="Other State", total=112, tax=12, amount=100, gstin="29AAPFU0939F1ZV", date=f"{month}-03")
    _insert(vendor="No GSTIN", total=105, tax=5, amount=100, date=f"{month}-04")
    g = _summary(auth_client, month)["gst_credit"]
    assert (g["cgst"], g["sgst"], g["igst"]) == (9, 9, 12)
    assert g["total"] == 30 and g["bills"] == 2 and g["no_gstin"] == 1


def test_payables_ageing_and_mark_paid(auth_client):
    today = date.today()
    before = _summary(auth_client)["payables"]
    overdue = _insert(vendor="Late Co", total=500, date=DAY, due_date=(today - timedelta(days=3)).isoformat())
    _insert(vendor="Soon Co", total=200, date=DAY, due_date=(today + timedelta(days=2)).isoformat())
    after = _summary(auth_client)["payables"]
    assert after["overdue"]["count"] == before["overdue"]["count"] + 1
    assert after["overdue"]["inr"] == before["overdue"]["inr"] + 500
    assert after["this_week"]["count"] == before["this_week"]["count"] + 1
    r = auth_client.post(f"/api/finance/receipts/{overdue}/paid", json={"paid": True})
    assert r.status_code == 200 and r.json()["paid_at"] == today.isoformat()
    assert _summary(auth_client)["payables"]["overdue"]["count"] == before["overdue"]["count"]
    assert auth_client.get(f"/api/receipts/{overdue}").json()["paid_at"] == today.isoformat()


def test_close_month_locks_reviewed_and_blocks_unlock(auth_client):
    month = "2037-03"
    a = _insert(vendor="Close A", total=10, date=f"{month}-01")
    b = _insert(vendor="Close B", total=20, date=f"{month}-02")
    auth_client.patch(f"/api/receipts/{a}/status", json={"status": "reviewed"})
    # One bill is still unreviewed: refuse, and say which.
    r = auth_client.post(f"/api/finance/months/{month}/close", json={}).json()
    assert r["closed"] is False and r["unreviewed"] == [b]
    auth_client.patch(f"/api/receipts/{b}/status", json={"status": "reviewed"})
    r = auth_client.post(f"/api/finance/months/{month}/close", json={}).json()
    assert r["closed"] is True and r["locked"] == 2
    assert auth_client.get(f"/api/receipts/{a}").json()["status"] == "locked"
    assert _summary(auth_client, month)["closed"] is True
    # A closed month's bills can't be unlocked until the month is reopened.
    assert auth_client.patch(f"/api/receipts/{a}/status", json={"status": "reviewed"}).status_code == 403
    # A new bill dated in the closed month is flagged.
    from services import validation_service as vs
    with get_db() as conn:
        codes = {i["code"] for i in vs.validate({"vendor": "Late", "date": f"{month}-20", "total": 1},
                                                vs.build_context(conn))}
    assert "closed_month" in codes
    auth_client.post(f"/api/finance/months/{month}/reopen")
    assert auth_client.patch(f"/api/receipts/{a}/status", json={"status": "reviewed"}).status_code == 200


def test_draft_export_through_a_template(auth_client):
    rows = [{"vendor": "Draft Vendor", "date": DAY, "invoice_no": "D-1", "amount": "100", "tax": "18",
             "total": "118", "hostel_no": "4"}]
    before = auth_client.get("/api/receipts").json()["count"]
    r = auth_client.post("/api/export/drafts/template/csv", json={"batch_id": 1, "rows": rows})
    assert r.status_code == 200, r.text
    assert b"Draft Vendor" in r.content
    r = auth_client.post("/api/export/drafts/template/pdf", json={"batch_id": 1, "rows": rows})
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    assert auth_client.get("/api/receipts").json()["count"] == before


# ── two-person rule (turns logins on, then off again) ─────────────────────

@pytest.fixture
def logins(auth_client):
    yield
    with get_db() as conn:
        conn.execute("DELETE FROM users")
    auth_service.invalidate_cache()


def test_large_bill_needs_a_second_person_to_lock(auth_client, logins):
    token = auth_client.headers["X-API-Token"]
    first = auth_client.post("/api/users", json={"username": "chief", "password": "chief-pass", "role": "admin"})
    assert first.status_code == 201, first.text
    admin = {"X-API-Token": token, "X-Session": first.json()["session"]}
    auth_client.post("/api/users", headers=admin, json={"username": "aud2", "password": "password1",
                                                        "role": "auditor"})
    auditor = {"X-API-Token": token, "X-Session": auth_client.post(
        "/api/auth/login", json={"username": "aud2", "password": "password1"}).json()["session"]}
    auth_client.put("/api/finance/settings", headers=admin, json={"approval_limit": 1000})

    big = _insert(vendor="Big Bill", total=5000, date=DAY)
    small = _insert(vendor="Small Bill", total=50, date=DAY)
    for rid in (big, small):
        assert auth_client.patch(f"/api/receipts/{rid}/status", headers=admin,
                                 json={"status": "reviewed"}).status_code == 200
    # The reviewer can lock a small bill but not their own big one.
    assert auth_client.patch(f"/api/receipts/{small}/status", headers=admin,
                             json={"status": "locked"}).status_code == 200
    r = auth_client.patch(f"/api/receipts/{big}/status", headers=admin, json={"status": "locked"})
    assert r.status_code == 403 and "second person" in r.json()["detail"]
    # Someone else can.
    assert auth_client.patch(f"/api/receipts/{big}/status", headers=auditor,
                             json={"status": "locked"}).status_code == 200
    with get_db() as conn:
        assert finance_service.settings(conn)["approval_limit"] == 1000
    auth_client.put("/api/finance/settings", headers=admin, json={"approval_limit": 50000})
