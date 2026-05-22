"""OCR service — extracts structured data from receipt images.

Uses the BillEngine from bill_extractor for fast, configurable field extraction.
The RapidOCR model is loaded once and reused for all subsequent calls.
"""

import re
from pathlib import Path

from services.bill_extractor import BillEngine, ALL_FIELD_NAMES, DEFAULT_FIELDS

# Lazy-loaded engine singleton
_bill_engine: BillEngine | None = None


def _get_bill_engine() -> BillEngine:
    """Load BillEngine once (lazy singleton)."""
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
    engine = _get_bill_engine()
    abs_path = str(Path(image_path).resolve())

    # Always extract ALL fields — extraction is cheap (regex on already-scanned
    # text) and ensures every available data point is captured.  The 'fields'
    # parameter from user settings should only control UI display, not extraction.
    extract_fields = ALL_FIELD_NAMES

    try:
        result = engine.process_image(abs_path, fields=extract_fields)
    except Exception:
        # Return empty result on failure
        return {
            "vendor_name": None, "invoice_number": None, "date": None,
            "hostel_number": None, "grand_total": None, "sub_total": None,
            "total_tax": None, "account_number": None, "ifsc_code": None,
            "category": None, "ocr_line_count": 0,
            "gstin": None, "pan": None, "currency": None,
            "payment_method": None, "due_date": None, "discount": None,
            "po_number": None, "place_of_supply": None,
        }

    # Format amounts as strings for backward compatibility
    for key in ("grand_total", "sub_total", "total_tax", "discount",
                "shipping_amount", "amount_paid", "amount_remaining"):
        val = result.get(key)
        if isinstance(val, (int, float)):
            result[key] = f"{val:.2f}"

    # Use OCR text already produced by process_image (avoids redundant 2nd inference)
    sorted_lines = result.pop("_sorted_lines", [])
    full_text = result.pop("_full_text", "")
    result["category"] = _guess_category(full_text)
    result["ocr_line_count"] = result.get("_line_count", len(sorted_lines))

    # Clean up internal metadata keys
    for k in list(result.keys()):
        if k.startswith("_"):
            del result[k]

    return result
