"""Audit C3: uploaded filenames must not escape the data folder."""

import json
from pathlib import Path

import pytest

from services.upload_service import safe_filename
from tests.conftest import TEST_DATA_DIR


@pytest.mark.parametrize("raw, expected", [
    ("bill.jpg", "bill.jpg"),
    ("../../evil.png", "evil.png"),
    (r"..\..\evil.png", "evil.png"),
    ("C:/Windows/System32/x.jpg", "x.jpg"),
    ("folder/sub/receipt 01.png", "receipt 01.png"),
])
def test_safe_filename_strips_directories(raw, expected):
    assert safe_filename(raw) == expected


@pytest.mark.parametrize("raw", ["", None, ".", "..", "../", "a/..", "C:evil.png"])
def test_safe_filename_rejects_bad_names(raw):
    with pytest.raises(ValueError):
        safe_filename(raw)


def test_staging_save_cannot_write_outside_batch_folder(auth_client):
    name = "../../evil.png"
    resp = auth_client.post(
        "/api/staging/991/save",
        data={"metadata": json.dumps([{"filename": name, "vendor": "Test"}])},
        files=[("files", (name, b"fake-image-bytes", "image/png"))],
    )
    assert resp.status_code == 200, resp.text

    data_dir = Path(TEST_DATA_DIR)
    assert not (data_dir / "evil.png").exists()
    assert (data_dir / "staging" / "991" / "evil.png").read_bytes() == b"fake-image-bytes"


def test_staging_save_rejects_dot_only_name(auth_client):
    resp = auth_client.post(
        "/api/staging/992/save",
        data={"metadata": json.dumps([{"filename": "..", "vendor": "Test"}])},
    )
    assert resp.status_code == 400
