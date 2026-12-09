"""Upload handling — images, ZIPs, CSVs. Runs OCR, detects duplicates."""

import io
import sqlite3
import zipfile
from pathlib import Path, PurePosixPath

from fastapi import HTTPException, UploadFile

from config import IMAGES_DIR, IMAGE_EXTENSIONS
from services.receipt_service import (
    insert_receipt,
    bulk_import_csv,
    compute_image_hash,
    check_duplicate,
    receipt_data_from_ocr,
)
from services.ocr_service import process_receipt_image, process_receipt_pdf

MAX_UPLOAD_IMAGE_BYTES = 25 * 1024 * 1024
MAX_UPLOAD_PDF_BYTES = 25 * 1024 * 1024
MAX_UPLOAD_CSV_BYTES = 10 * 1024 * 1024
MAX_UPLOAD_ZIP_BYTES = 100 * 1024 * 1024
MAX_ZIP_FILES = 500
MAX_ZIP_ENTRY_BYTES = 25 * 1024 * 1024
MAX_ZIP_TOTAL_BYTES = 250 * 1024 * 1024


async def read_upload_limited(upload: UploadFile, max_bytes: int, label: str = "file") -> bytes:
    """Read an uploaded file in bounded chunks, failing fast with 413 if oversized."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            limit_mb = max_bytes // (1024 * 1024)
            raise HTTPException(status_code=413, detail=f"{label} exceeds maximum size of {limit_mb} MB")
        chunks.append(chunk)
    return b"".join(chunks)


def _ensure_batch_dir(batch_id: int) -> Path:
    batch_dir = IMAGES_DIR / str(batch_id)
    batch_dir.mkdir(parents=True, exist_ok=True)
    return batch_dir


def safe_filename(filename: str | None) -> str:
    """Reduce a client-supplied filename to a bare name that stays inside its folder.

    Strips any directory part (either slash style), so "../../x.exe" -> "x.exe".
    Raises ValueError for names that are empty or only dots.
    """
    name = (filename or "").replace("\\", "/").split("/")[-1].strip()
    if not name or set(name) == {"."} or ":" in name:
        raise ValueError(f"Invalid filename: {filename!r}")
    return name


def _save_image(batch_id: int, filename: str, content: bytes) -> Path:
    batch_dir = _ensure_batch_dir(batch_id)
    filename = safe_filename(filename)
    dest = batch_dir / filename
    counter = 1
    while dest.exists():
        stem = Path(filename).stem
        suffix = Path(filename).suffix
        dest = batch_dir / f"{stem}_{counter}{suffix}"
        counter += 1
    dest.write_bytes(content)
    return dest


# Public alias for use by push endpoint
save_image = _save_image


def _process_image_with_ocr(
    conn: sqlite3.Connection, batch_id: int, abs_path: Path, original_name: str,
    image_hash: str, fields: dict | None = None,
) -> dict:
    """Run OCR on a saved image (unless `fields` were already extracted, e.g. from
    a PDF's text layer) and create a receipt with the extracted data."""
    rel_path = f"images/{batch_id}/{abs_path.name}"

    try:
        if fields is None:
            fields = process_receipt_image(str(abs_path))
    except Exception as e:
        insert_receipt(conn, {
            "batch_id": batch_id,
            "image_path": rel_path,
            "image_hash": image_hash,
            "remarks": f"OCR failed: {e}",
            "status": "pending",
        })
        return {"status": "ocr_failed", "error": str(e), "file": original_name}

    payload = receipt_data_from_ocr(fields)
    payload.update({
        "batch_id": batch_id,
        "image_path": rel_path,
        "image_hash": image_hash,
        "status": "extracted",
    })
    insert_receipt(conn, payload)

    return {"status": "ok", "file": original_name, "vendor": fields.get("vendor_name")}


def process_uploaded_files(
    conn: sqlite3.Connection,
    batch_id: int,
    files: list[tuple[str, bytes]],
) -> dict:
    result = {
        "images": 0,
        "csv_receipts": 0,
        "zip_images": 0,
        "duplicates": [],
        "errors": [],
        "ocr_details": [],
    }

    for filename, content in files:
        ext = Path(filename).suffix.lower()
        try:
            if ext == ".csv":
                csv_text = content.decode("utf-8-sig")
                count = bulk_import_csv(conn, batch_id, csv_text)
                result["csv_receipts"] += count

            elif ext == ".zip":
                # _process_zip counts into result itself, so images committed
                # before a later bad entry are still reported.
                _process_zip(conn, batch_id, content, result)

            elif ext == ".pdf":
                # Store the rendered pages as the receipt image; fields come from
                # the PDF's text layer (or OCR of the render for scanned PDFs).
                fields, png, _source = process_receipt_pdf(content)
                img_hash = compute_image_hash(png)
                existing = check_duplicate(conn, img_hash)
                if existing:
                    result["duplicates"].append({
                        "file": filename,
                        "existing_receipt_id": existing["id"],
                        "existing_batch_id": existing["batch_id"],
                    })
                    continue

                abs_path = _save_image(batch_id, f"{Path(safe_filename(filename)).stem}.png", png)
                ocr_result = _process_image_with_ocr(conn, batch_id, abs_path, filename, img_hash,
                                                     fields=fields)
                result["images"] += 1
                result["ocr_details"].append(ocr_result)

            elif ext in IMAGE_EXTENSIONS:
                img_hash = compute_image_hash(content)
                existing = check_duplicate(conn, img_hash)
                if existing:
                    result["duplicates"].append({
                        "file": filename,
                        "existing_receipt_id": existing["id"],
                        "existing_batch_id": existing["batch_id"],
                    })
                    continue

                abs_path = _save_image(batch_id, filename, content)
                ocr_result = _process_image_with_ocr(conn, batch_id, abs_path, filename, img_hash)
                result["images"] += 1
                result["ocr_details"].append(ocr_result)

            else:
                result["errors"].append(f"Unsupported file type: {filename}")

        except Exception as e:
            # Undo only this file's uncommitted rows; earlier files stay saved.
            conn.rollback()
            result["errors"].append(f"{filename}: {str(e)}")
        else:
            # Commit after every file so a crash or app close part-way through a
            # large batch keeps everything already processed.
            conn.commit()

    return result


def _validate_zip_member(info: zipfile.ZipInfo) -> str | None:
    """Validate a ZIP member path against Zip Slip and symlinks. Returns normalized POSIX path or None for dirs."""
    if (info.external_attr >> 16) & 0o170000 == 0o120000:
        raise ValueError(f"Unsafe symlink entry in ZIP: {info.filename}")
    raw = info.filename
    if "\x00" in raw or raw.startswith(("/", "\\")) or ":" in raw:
        raise ValueError(f"Unsafe path in ZIP: {info.filename}")
    posix = raw.replace("\\", "/")
    parts = PurePosixPath(posix).parts
    if any(p in ("", ".", "..") for p in parts):
        if not (info.is_dir() and posix.endswith("/") and ".." not in parts):
            raise ValueError(f"Unsafe path traversal in ZIP: {info.filename}")
    if info.is_dir():
        return None
    return posix


def _read_zip_member_bounded(zf: zipfile.ZipFile, info: zipfile.ZipInfo, remaining_budget: int) -> bytes:
    """Stream-read a ZIP entry up to MAX_ZIP_ENTRY_BYTES and remaining archive budget."""
    cap = min(MAX_ZIP_ENTRY_BYTES, remaining_budget)
    if info.file_size > cap:
        raise ValueError(f"ZIP entry '{info.filename}' exceeds uncompressed safety limit")
    chunks: list[bytes] = []
    read_total = 0
    with zf.open(info, "r") as src:
        while True:
            chunk = src.read(64 * 1024)
            if not chunk:
                break
            read_total += len(chunk)
            if read_total > cap:
                raise ValueError(f"ZIP entry '{info.filename}' exceeds uncompressed safety limit")
            chunks.append(chunk)
    return b"".join(chunks)


def _process_zip(
    conn: sqlite3.Connection, batch_id: int, zip_bytes: bytes, result: dict
) -> int:
    if len(zip_bytes) > MAX_UPLOAD_ZIP_BYTES:
        raise ValueError("ZIP file exceeds maximum allowed size")

    count = 0
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_FILES:
            raise ValueError(f"ZIP contains too many entries (max {MAX_ZIP_FILES})")

        valid_entries: list[tuple[str, zipfile.ZipInfo]] = []
        for info in infos:
            norm = _validate_zip_member(info)
            if norm is not None:
                valid_entries.append((norm, info))

        valid_entries.sort(key=lambda item: item[0])
        total_uncompressed = 0
        for norm, info in valid_entries:
            suffix = Path(norm).suffix.lower()
            if suffix not in IMAGE_EXTENSIONS:
                continue

            img_bytes = _read_zip_member_bounded(
                zf, info, MAX_ZIP_TOTAL_BYTES - total_uncompressed
            )
            total_uncompressed += len(img_bytes)

            fname = safe_filename(Path(norm).name)
            img_hash = compute_image_hash(img_bytes)
            existing = check_duplicate(conn, img_hash)
            if existing:
                result["duplicates"].append({
                    "file": fname,
                    "existing_receipt_id": existing["id"],
                    "existing_batch_id": existing["batch_id"],
                })
                continue

            abs_path = _save_image(batch_id, fname, img_bytes)
            ocr_result = _process_image_with_ocr(conn, batch_id, abs_path, fname, img_hash)
            conn.commit()  # keep each OCR'd image even if a later entry fails
            count += 1
            result["zip_images"] += 1
            result["ocr_details"].append(ocr_result)

    return count
