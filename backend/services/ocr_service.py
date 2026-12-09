"""OCR service — extracts structured data from receipt images.

Uses the BillEngine from bill_extractor for fast, configurable field extraction.
The Baseline DocTR model is loaded once and reused for all subsequent calls.
"""

import re
import tempfile
import threading
from pathlib import Path

from services.bill_extractor import BillEngine, ALL_FIELD_NAMES, DEFAULT_FIELDS
from services import pdf_service

# Lazy-loaded engine singleton
_bill_engine: BillEngine | None = None

# OCR runs in worker threads (so it never blocks the API's event loop).
# One lock both guards the lazy model load and serialises inference, which
# keeps memory bounded and avoids sharing one model across threads at once.
_OCR_LOCK = threading.Lock()


def _get_bill_engine() -> BillEngine:
    """Load BillEngine once (lazy singleton). Call with _OCR_LOCK held."""
    global _bill_engine
    if _bill_engine is None:
        _bill_engine = BillEngine()
    return _bill_engine


# =====================================================
# CATEGORY / GROCERY GUESSING (kept for backward compat)
# =====================================================

_GROCERY_KEYWORDS = {
    "rice", "dal", "atta", "flour", "wheat", "sugar", "salt", "oil",
    "ghee", "milk", "butter", "curd", "paneer", "bread", "egg", "eggs",
    "tea", "coffee", "spice", "masala", "turmeric", "chilli", "pepper",
    "onion", "potato", "tomato", "vegetable", "fruit", "banana", "apple",
    "soap", "detergent", "shampoo", "toothpaste", "biscuit", "noodle",
    "pulse", "cereal", "grain", "lentil", "moong", "chana", "rajma",
    "besan", "maida", "suji", "poha", "dalia", "jaggery", "vinegar",
    "sauce", "ketchup", "pickle", "jam", "honey", "dry fruit",
    "almond", "cashew", "raisin", "peanut", "coconut",
    "grocery", "provision", "kirana", "general store", "supermarket",
    "ration", "food", "snack", "chips", "namkeen",
}

_STATIONERY_KEYWORDS = {
    "pen", "pencil", "notebook", "paper", "eraser", "stapler", "file",
    "folder", "register", "stationery", "copy", "marker", "highlighter",
    "glue", "tape", "scissor", "printing", "cartridge", "ink", "toner",
}

_HARDWARE_KEYWORDS = {
    "pipe", "wire", "cable", "switch", "bulb", "light", "cement",
    "paint", "brush", "bolt", "nut", "screw", "nail", "plumbing",
    "hardware", "fitting", "electrical", "sanitary", "tile",
}

_MEDICINE_KEYWORDS = {
    "tablet", "capsule", "syrup", "medicine", "pharmacy", "medical",
    "drug", "injection", "bandage", "ointment", "cream", "drops",
}


def _guess_category(flat: str) -> str | None:
    """Guess receipt category from OCR text based on keyword matching."""
    lower = flat.lower()
    scores = {
        "Grocery / Provisions": sum(1 for kw in _GROCERY_KEYWORDS if kw in lower),
        "Stationery / Office Supplies": sum(1 for kw in _STATIONERY_KEYWORDS if kw in lower),
        "Hardware / Electrical": sum(1 for kw in _HARDWARE_KEYWORDS if kw in lower),
        "Medicine / Pharmacy": sum(1 for kw in _MEDICINE_KEYWORDS if kw in lower),
    }
    best = max(scores, key=scores.get)
    if scores[best] >= 2:
        return best
    return None


# =====================================================
# PUBLIC API
# =====================================================

def process_receipt_image(image_path: str, fields: list[str] | None = None) -> dict:
    """Run OCR + field extraction on a single receipt image.

    Args:
        image_path: Path to the image file.
        fields: Optional list of field names to extract. If None, uses defaults.

    Returns a dict with extracted field values plus metadata.
    """
    abs_path = str(Path(image_path).resolve())

    # Always extract ALL fields — extraction is cheap (regex on already-scanned
    # text) and ensures every available data point is captured.  The 'fields'
    # parameter from user settings should only control UI display, not extraction.
    extract_fields = ALL_FIELD_NAMES

    with _OCR_LOCK:
        engine = _get_bill_engine()
        result = engine.process_image(abs_path, fields=extract_fields)
    return _finalize(result)


# OCR field name -> receipt column name, for the fields the review UI shows.
CONFIDENCE_FIELDS = {
    "vendor_name": "vendor",
    "invoice_number": "invoice_no",
    "date": "date",
    "sub_total": "amount",
    "total_tax": "tax",
    "grand_total": "total",
    "gstin": "gstin",
    "account_number": "account_no",
    "ifsc_code": "ifsc",
    "hostel_number": "hostel_no",
    "due_date": "due_date",
    "pan": "pan",
}

# A value OCR found no matching words for was inferred (e.g. a total worked
# out from other numbers): plausible, but worth a look.
INFERRED_CONFIDENCE = 0.5


def _norm_token(t: str) -> str:
    return re.sub(r"[^0-9a-z]", "", t.lower())


def field_confidence(result: dict, word_scores, exact: bool = False) -> dict:
    """How sure OCR was about each extracted value, 0..1, keyed by receipt column.

    For each value, find the OCR words that make it up and take the lowest of
    their confidences: one shaky character is enough to need a human look.
    """
    out: dict[str, float] = {}
    lookup: dict[str, float] = {}
    for word, conf in word_scores or []:
        key = _norm_token(word)
        if key:
            # Same word seen twice: trust the better reading.
            lookup[key] = max(conf, lookup.get(key, 0.0))

    for ocr_key, column in CONFIDENCE_FIELDS.items():
        value = result.get(ocr_key)
        if value is None or str(value).strip() == "":
            continue
        if exact:
            out[column] = 1.0
            continue
        # Whole value first ("INV-0042", "1,234.00" -> "inv0042", "123400"):
        # normalising drops separators, so amounts match however OCR wrote them.
        best = _match_word(_norm_token(str(value)), lookup, whole=True)
        if best is None:
            # Otherwise each part on its own (a vendor name split over words).
            parts = [_norm_token(t) for t in re.split(r"\s+", str(value))]
            confs = [_match_word(p, lookup) for p in parts if p]
            confs = [c if c is not None else INFERRED_CONFIDENCE for c in confs]
            best = min(confs) if confs else INFERRED_CONFIDENCE
        out[column] = round(best, 3)
    return out


def _match_word(tok: str, lookup: dict[str, float], whole: bool = False) -> float | None:
    """Confidence of the OCR word that best matches `tok`.

    whole=True: `tok` is an entire multi-word value, so only accept a single
    OCR word containing all of it (a word that is merely *part* of the value
    says nothing about the rest)."""
    if not tok:
        return None
    if tok in lookup:
        return lookup[tok]
    if len(tok) < 3:
        return None
    hits = [c for w, c in lookup.items() if tok in w or (not whole and len(w) >= 4 and w in tok)]
    return max(hits) if hits else None


def _finalize(result: dict) -> dict:
    """Shared post-processing for image and PDF results."""
    # Format amounts as strings for backward compatibility
    for key in ("grand_total", "sub_total", "total_tax", "discount",
                "shipping_amount", "amount_paid", "amount_remaining"):
        val = result.get(key)
        if isinstance(val, (int, float)):
            result[key] = f"{val:.2f}"

    # Use OCR text already produced by process_image (avoids redundant 2nd inference)
    sorted_lines = result.pop("_sorted_lines", [])
    full_text = result.pop("_full_text", "")
    word_scores = result.pop("_word_scores", None)
    exact = result.pop("_exact_text", False)
    result["category"] = _guess_category(full_text)
    result["ocr_line_count"] = result.get("_line_count", len(sorted_lines))
    # Kept for full-text search across receipts.
    result["ocr_text"] = "\n".join(sorted_lines)
    result["field_confidence"] = field_confidence(result, word_scores, exact=exact)

    # Clean up internal metadata keys
    for k in list(result.keys()):
        if k.startswith("_"):
            del result[k]

    return result


def process_receipt_pdf(data: bytes) -> tuple[dict, bytes, str]:
    """Extract fields from a PDF invoice and render it for preview/storage.

    Returns (fields, preview_png, source) where source is "pdf_text" when the
    PDF's own text layer was used (exact, no OCR) or "pdf_ocr" for scanned PDFs.
    Raises pdf_service.PdfError for unreadable files.
    """
    with pdf_service.PDFIUM_LOCK:
        pdf = pdf_service.open_pdf(data)
        try:
            preview_png = pdf_service.render_png(pdf)
            lines = pdf_service.extract_lines(pdf)
        finally:
            pdf.close()

    if pdf_service.has_text_layer(lines):
        full_text = " ".join(lines)
        result = BillEngine.extract(lines, full_text, fields=ALL_FIELD_NAMES)
        result.update({"_sorted_lines": lines, "_full_text": full_text,
                       "_line_count": len(lines), "confidence": 1.0, "_exact_text": True})
        return _finalize(result), preview_png, "pdf_text"

    # Scanned PDF: OCR the rendered pages like any photo.
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        tmp.write(preview_png)
        tmp_path = tmp.name
    try:
        return process_receipt_image(tmp_path), preview_png, "pdf_ocr"
    finally:
        Path(tmp_path).unlink(missing_ok=True)
