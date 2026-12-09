"""Backup & restore: round-trip, safety backup, and rejection of bad files."""

import json
import zipfile
from datetime import timedelta
from pathlib import Path

import pytest

from services import backup_service
from tests.conftest import TEST_DATA_DIR

DATA = Path(TEST_DATA_DIR)


def _batch_names(client) -> set[str]:
    return {b["name"] for b in client.get("/api/batches").json()}


def test_backup_contains_db_manifest_and_images(auth_client):
    img = DATA / "images" / "501" / "bill.jpg"
    img.parent.mkdir(parents=True, exist_ok=True)
    img.write_bytes(b"jpeg-bytes")

    info = auth_client.post("/api/backups").json()
    assert info["kind"] == "manual"

    with zipfile.ZipFile(DATA / "backups" / info["name"]) as zf:
        names = set(zf.namelist())
        assert {"receipts.db", "manifest.json", "images/501/bill.jpg"} <= names
        manifest = json.loads(zf.read("manifest.json"))
        assert manifest["app"] == "AuditArk"

    listed = {b["name"] for b in auth_client.get("/api/backups").json()["backups"]}
    assert info["name"] in listed


def test_restore_round_trip(auth_client):
    auth_client.post("/api/batches", json={"name": "Before backup"})
    backup = auth_client.post("/api/backups").json()["name"]

    auth_client.post("/api/batches", json={"name": "After backup"})
    assert "After backup" in _batch_names(auth_client)

    result = auth_client.post(f"/api/backups/{backup}/restore")
    assert result.status_code == 200, result.text

    names = _batch_names(auth_client)
    assert "Before backup" in names
    assert "After backup" not in names

    # The state just before the restore was saved, so the restore can be undone.
    safety = result.json()["safety_backup"]
    assert safety.startswith("auditark-backup-pre-restore-")
    assert auth_client.post(f"/api/backups/{safety}/restore").status_code == 200
    assert "After backup" in _batch_names(auth_client)


def test_restore_from_file_and_copy(auth_client, tmp_path):
    name = auth_client.post("/api/backups").json()["name"]
    dest = tmp_path / "usb" / "my-backup.zip"
    dest.parent.mkdir()

    resp = auth_client.post(f"/api/backups/{name}/copy", json={"dest": str(dest)})
    assert resp.status_code == 200
    assert zipfile.is_zipfile(dest)

    resp = auth_client.post("/api/backups/restore-file", json={"path": str(dest)})
    assert resp.status_code == 200, resp.text


def test_copy_requires_zip_extension(auth_client, tmp_path):
    name = auth_client.post("/api/backups").json()["name"]
    resp = auth_client.post(f"/api/backups/{name}/copy", json={"dest": str(tmp_path / "x.exe")})
    assert resp.status_code == 400


def _write_zip(path: Path, entries: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return path


def _valid_db_bytes(auth_client) -> bytes:
    name = auth_client.post("/api/backups").json()["name"]
    with zipfile.ZipFile(DATA / "backups" / name) as zf:
        return zf.read("receipts.db")


@pytest.mark.parametrize("evil", ["../evil.txt", "images/../../evil.txt", "C:/evil.txt", "other/x.txt"])
def test_restore_rejects_entries_outside_data_dir(auth_client, tmp_path, evil):
    zip_path = _write_zip(tmp_path / "evil.zip", {"receipts.db": _valid_db_bytes(auth_client), evil: b"x"})
    resp = auth_client.post("/api/backups/restore-file", json={"path": str(zip_path)})
    assert resp.status_code == 400
    assert not (DATA.parent / "evil.txt").exists()


def test_restore_rejects_zip_without_db(auth_client, tmp_path):
    zip_path = _write_zip(tmp_path / "nodb.zip", {"images/a.jpg": b"x"})
    assert auth_client.post("/api/backups/restore-file", json={"path": str(zip_path)}).status_code == 400


def test_restore_rejects_corrupt_db(auth_client, tmp_path):
    zip_path = _write_zip(tmp_path / "bad.zip", {"receipts.db": b"not a database"})
    assert auth_client.post("/api/backups/restore-file", json={"path": str(zip_path)}).status_code == 400


def test_restore_rejects_non_zip(auth_client, tmp_path):
    path = tmp_path / "not.zip"
    path.write_bytes(b"hello")
    assert auth_client.post("/api/backups/restore-file", json={"path": str(path)}).status_code == 400


@pytest.mark.parametrize("name", ["..%2F..%2Freceipts.db", "receipts.db", "auditark-backup-manual-x.zip"])
def test_invalid_backup_names_rejected(auth_client, name):
    assert auth_client.post(f"/api/backups/{name}/restore").status_code in (400, 404)
    assert auth_client.delete(f"/api/backups/{name}").status_code in (400, 404)


def test_auto_backup_skipped_when_recent_and_pruned(auth_client):
    auth_client.post("/api/backups")
    assert backup_service.auto_backup_if_due() is None

    for _ in range(3):
        assert backup_service.auto_backup_if_due(max_age=timedelta(0), keep=2) is not None
    autos = [b for b in backup_service.list_backups() if b["kind"] == "auto"]
    assert len(autos) == 2


def test_backups_require_token(client):
    assert client.get("/api/backups").status_code == 401
    assert client.post("/api/backups").status_code == 401
