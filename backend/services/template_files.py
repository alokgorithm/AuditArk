"""Template files (export / import / share) and gallery thumbnails.

An `.auditark-template` file is JSON:
    {"format": "auditark-template", "version": 1, "exported_at": "...",
     "template": {...settings...},
     "images": {"logo_path": {"ext": ".png", "data": "<base64>"}, ...}}

Uploaded images (logo, watermark) are embedded so the file works on another
PC. On import, templates may only point at their own embedded images or the
built-in /brand/ images — never at arbitrary files on the machine.
"""

import base64
import hashlib
import io
import json
import uuid
from datetime import datetime
from pathlib import Path

from config import DATA_DIR

FORMAT = "auditark-template"
VERSION = 1
IMAGE_FIELDS = ("logo_path", "watermark_image_path", "source_file")
ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
ALLOWED_EXTS = {"logo_path": ALLOWED_IMAGE_EXTS, "watermark_image_path": ALLOWED_IMAGE_EXTS,
                "source_file": {".xlsx"}}
EXCEL_DIR = Path(DATA_DIR) / "excel_templates"
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_FILE_BYTES = 20 * 1024 * 1024

# Fields that describe the design; identity and state are excluded.
_EXCLUDED = {"id", "created_at", "updated_at", "is_system", "is_default"}

LOGOS_DIR = Path(DATA_DIR) / "logos"
THUMBS_DIR = Path(DATA_DIR) / "cache" / "thumbnails"


class TemplateFileError(ValueError):
    """The file is not a usable AuditArk template."""


def _data_file(path: str | None) -> Path | None:
    if path and path.startswith("/data/"):
        f = Path(DATA_DIR) / path[len("/data/"):]
        if f.is_file() and f.resolve().is_relative_to(Path(DATA_DIR).resolve()):
            return f
    return None


def export_template(template: dict) -> dict:
    data = {k: v for k, v in template.items() if k not in _EXCLUDED}
    images = {}
    for field in IMAGE_FIELDS:
        f = _data_file(template.get(field))
        if f:
            images[field] = {"ext": f.suffix.lower(), "data": base64.b64encode(f.read_bytes()).decode("ascii")}
    # Voucher counters are local state, not part of the design.
    if data.get("voucher_json"):
        try:
            cfg = json.loads(data["voucher_json"])
            cfg.get("numbering", {}).pop("next", None)
            data["voucher_json"] = json.dumps(cfg)
        except ValueError:
            pass
    return {"format": FORMAT, "version": VERSION,
            "exported_at": datetime.now().isoformat(timespec="seconds"),
            "template": data, "images": images}


def parse_template_file(raw: bytes) -> dict:
    if len(raw) > MAX_FILE_BYTES:
        raise TemplateFileError("Template file is too large")
    try:
        doc = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as e:
        raise TemplateFileError("Not an AuditArk template file") from e
    if not isinstance(doc, dict) or doc.get("format") != FORMAT or not isinstance(doc.get("template"), dict):
        raise TemplateFileError("Not an AuditArk template file")
    if int(doc.get("version", 0)) > VERSION:
        raise TemplateFileError("This template was made with a newer version of AuditArk")
    return doc


def import_template(conn, raw: bytes) -> dict:
    from services.template_service import create_template

    doc = parse_template_file(raw)
    tpl = {k: v for k, v in doc["template"].items() if k not in _EXCLUDED}
    if not tpl.get("template_name"):
        raise TemplateFileError("Template has no name")
    tpl.setdefault("table_columns_json", "[]")

    # Images: embedded ones are saved into logos/; built-in /brand/ paths are kept; anything else is dropped.
    images = doc.get("images") or {}
    for field in IMAGE_FIELDS:
        path = tpl.get(field)
        embedded = images.get(field)
        if embedded:
            ext = str(embedded.get("ext", "")).lower()
            if ext not in ALLOWED_EXTS[field]:
                raise TemplateFileError(f"Unsupported file type in template: {ext}")
            data = base64.b64decode(embedded.get("data", ""), validate=True)
            if len(data) > MAX_IMAGE_BYTES * 2:
                raise TemplateFileError("File in template is too large")
            folder, url = (EXCEL_DIR, "excel_templates") if field == "source_file" else (LOGOS_DIR, "logos")
            folder.mkdir(parents=True, exist_ok=True)
            name = f"{uuid.uuid4().hex}{ext}"
            (folder / name).write_bytes(data)
            tpl[field] = f"/data/{url}/{name}"
        elif not (isinstance(path, str) and path.startswith("/brand/")):
            tpl[field] = None

    existing = {r[0] for r in conn.execute("SELECT template_name FROM export_templates")}
    name, n = tpl["template_name"], 2
    while name in existing:
        name, n = f"{tpl['template_name']} ({n})", n + 1
    tpl.update(template_name=name, is_system=0, is_default=0)
    return create_template(conn, tpl)


# ── Thumbnails ──────────────────────────────────────────────────────────────

SAMPLE_RECEIPTS = [
    {"id": 1, "vendor": "Parkash Brothers", "normalized_vendor": "PARKASH BROTHERS", "date": "2026-02-02",
     "invoice_no": "PB-B-11476", "amount": 2021.44, "tax": 53.56, "total": 2075.00, "category": "Groceries",
     "remarks": "Atta, macaroni, chilli sauce", "gstin": "06AAWFP0117B1ZJ", "place_of_supply": "Haryana",
     "status": "reviewed", "hostel_no": 2},
    {"id": 2, "vendor": "Sharma Milk Agency", "normalized_vendor": "SHARMA MILK AGENCY", "date": "2026-02-05",
     "invoice_no": "SMA/2291", "amount": 8250.00, "tax": 0.00, "total": 8250.00, "category": "Dairy",
     "remarks": "Milk, curd — Feb week 1", "gstin": "", "place_of_supply": "Haryana",
     "status": "reviewed", "hostel_no": 2},
    {"id": 3, "vendor": "Gupta Electricals", "normalized_vendor": "GUPTA ELECTRICALS", "date": "2026-02-09",
     "invoice_no": "GE-1044", "amount": 1355.93, "tax": 244.07, "total": 1600.00, "category": "Maintenance",
     "remarks": "Wall fan for mess supervisor room", "gstin": "06BXYPG4410K1Z3", "place_of_supply": "Haryana",
     "status": "locked", "hostel_no": 2},
    {"id": 4, "vendor": "Parkash Brothers", "normalized_vendor": "PARKASH BROTHERS", "date": "2026-02-12",
     "invoice_no": "PB-B-11920", "amount": 1428.58, "tax": 71.42, "total": 1500.00, "category": "Groceries",
     "remarks": "Nutri chunks, corn flour", "gstin": "06AAWFP0117B1ZJ", "place_of_supply": "Haryana",
     "status": "reviewed", "hostel_no": 2},
]

SAMPLE_CONTEXT = {
    "batch_name": "February 2026",
    "total_receipts": str(len(SAMPLE_RECEIPTS)),
    "total_amount": sum(r["total"] for r in SAMPLE_RECEIPTS),
    "total_tax": sum(r["tax"] for r in SAMPLE_RECEIPTS),
    "current_date": "28-Feb-2026",
    "institution_name": "Your Institution",
    "hostel_number": "2",
    "batch_date_range": "02-Feb-2026 to 12-Feb-2026",
}


def render_pdf_sample(template: dict) -> bytes:
    """First pages of a template rendered with the sample bills (PDF bytes)."""
    if template.get("layout") == "voucher":
        from services import voucher_service
        cfg = voucher_service.load_config(template)
        cfg["numbering"]["next"] = cfg["numbering"].get("next") or 1
        vouchers = voucher_service.build_vouchers(SAMPLE_RECEIPTS, cfg)[-1:]
        return voucher_service.render_pdf(template, vouchers).getvalue()
    from services.template_context import num_to_words_indian
    from services.template_pdf_renderer import TemplatePDFRenderer
    ctx = dict(SAMPLE_CONTEXT, total_amount_words=num_to_words_indian(SAMPLE_CONTEXT["total_amount"]))
    return TemplatePDFRenderer(template, SAMPLE_RECEIPTS, ctx).render().getvalue()


def render_png(template: dict, width: int = 360) -> bytes:
    """Preview image of a template (saved or unsaved) filled with the sample bills."""
    if template.get("layout") == "excel_file":
        from services import excel_template_service as xl
        source = _data_file(template.get("source_file"))
        if not source:
            raise TemplateFileError("Upload an Excel file for this template first")
        from services.template_context import num_to_words_indian
        ctx = dict(SAMPLE_CONTEXT, total_amount_words=num_to_words_indian(SAMPLE_CONTEXT["total_amount"]))
        return xl.preview_png(xl.fill(source, SAMPLE_RECEIPTS, ctx), width)
    import pypdfium2 as pdfium
    from services.pdf_service import PDFIUM_LOCK
    data = render_pdf_sample(template)
    with PDFIUM_LOCK:
        pdf = pdfium.PdfDocument(data)
        try:
            page = pdf[0]
            try:
                bitmap = page.render(scale=width / page.get_width())
                try:
                    img = bitmap.to_pil().convert("RGB")
                finally:
                    bitmap.close()
            finally:
                page.close()
        finally:
            pdf.close()
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def thumbnail_png(template: dict, width: int = 360) -> bytes:
    """PNG of the first page, cached until the template changes."""
    key = hashlib.sha1(json.dumps(template, sort_keys=True, default=str).encode()).hexdigest()[:16]
    cached = THUMBS_DIR / f"{template.get('id', 'x')}_{key}_{width}.png"
    if cached.is_file():
        return cached.read_bytes()
    png = render_png(template, width)
    THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    for old in THUMBS_DIR.glob(f"{template.get('id', 'x')}_*_{width}.png"):
        old.unlink(missing_ok=True)
    cached.write_bytes(png)
    return png
