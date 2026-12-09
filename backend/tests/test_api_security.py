"""Audit C1: the local API must only answer the AuditArk app itself."""

from tests.conftest import TEST_TOKEN


def test_health_needs_no_token(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_api_rejects_missing_token(client):
    assert client.get("/api/batches").status_code == 401


def test_api_rejects_wrong_token(client):
    resp = client.get("/api/batches", headers={"X-API-Token": "wrong"})
    assert resp.status_code == 401


def test_api_accepts_token_header(auth_client):
    assert auth_client.get("/api/batches").status_code == 200


def test_api_accepts_token_query_param(client):
    assert client.get(f"/api/batches?token={TEST_TOKEN}").status_code == 200


def test_static_data_requires_token(client):
    assert client.get("/data/receipts.db").status_code == 401


def test_destructive_endpoint_blocked_without_token(client):
    resp = client.post("/api/receipts/bulk-delete", json={"ids": [1, 2, 3]})
    assert resp.status_code == 401


def test_cors_rejects_foreign_origin(client):
    resp = client.options(
        "/api/receipts",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in resp.headers


def test_cors_allows_tauri_origin(client):
    for origin in ("http://tauri.localhost", "tauri://localhost", "http://localhost:5173"):
        resp = client.options(
            "/api/receipts",
            headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
        )
        assert resp.headers.get("access-control-allow-origin") == origin


def test_foreign_host_header_rejected(client):
    """Blocks DNS-rebinding: a page on evil.example resolving to 127.0.0.1."""
    resp = client.get("/api/health", headers={"Host": "evil.example:8741"})
    assert resp.status_code == 400
