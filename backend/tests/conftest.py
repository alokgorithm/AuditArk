"""Test setup: isolated data folder and a known API token.

config.py reads its environment at import time, so these must be set
before anything imports the app.
"""

import os
import tempfile

import pytest

TEST_DATA_DIR = tempfile.mkdtemp(prefix="auditark-test-")
TEST_TOKEN = "test-token-0123456789abcdef"

os.environ["RPP_DATA_DIR"] = TEST_DATA_DIR
os.environ["RPP_API_TOKEN"] = TEST_TOKEN

from fastapi.testclient import TestClient  # noqa: E402

from main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    """Unauthenticated client (runs app startup, so the DB is initialized)."""
    with TestClient(app, base_url="http://127.0.0.1") as c:
        yield c


@pytest.fixture(scope="session")
def auth_client():
    """Client that sends the API token like the desktop app does."""
    with TestClient(app, base_url="http://127.0.0.1", headers={"X-API-Token": TEST_TOKEN}) as c:
        yield c
