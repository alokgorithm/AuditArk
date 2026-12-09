"""Gallery thumbnails are requested all at once; PDFium must not be used concurrently."""

from concurrent.futures import ThreadPoolExecutor

from services import template_files


def test_parallel_thumbnails_do_not_crash(auth_client, monkeypatch, tmp_path):
    monkeypatch.setattr(template_files, "THUMBS_DIR", tmp_path)  # force real renders, no cache
    ids = [t["id"] for t in auth_client.get("/api/templates").json()]
    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(
            lambda i: auth_client.get(f"/api/templates/{i}/thumbnail?width=200").status_code, ids * 2))
    assert codes and all(c == 200 for c in codes)
