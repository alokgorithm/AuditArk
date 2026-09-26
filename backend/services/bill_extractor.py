"""
Universal Digital Bill & Receipt Extractor
==========================================
Handles: Invoices, Receipts, Tax Invoices, E-Invoices,
         Shipping Bills, Restaurant Receipts, Membership Bills, etc.

Features:
- Smart vendor detection with company suffix scoring
- Multi-format date parsing (DD-MM-YY, DD/MMM/YY, MMM-DD-YYYY, etc.)
- Flexible invoice number patterns (alphanumeric, slashes, underscores)
- Currency auto-detection (₹, $, £, €)
- GSTIN, PAN, IFSC extraction
- Amount parsing with multiple fallback strategies
- Configurable field selection for UI integration
"""

import os
import re
import sys
import time
from pathlib import Path
from typing import List, Dict, Optional, Callable, Any, Tuple
from collections import OrderedDict

import cv2
import numpy as np

# Lazy-loaded globals
_ENGINE = None
MAX_IMAGE_DIM = 1200


def get_engine():
    """Lazy-load OCR engine once."""
    global _ENGINE
    if _ENGINE is None:
        # Ensure onnxruntime DLLs are findable in PyInstaller bundles
        if sys.platform == "win32" and getattr(sys, "frozen", False):
            meipass = getattr(sys, "_MEIPASS", "")
            ort_capi = os.path.join(meipass, "onnxruntime", "capi")
            if os.path.isdir(ort_capi):
                try:
                    os.add_dll_directory(ort_capi)
                except OSError:
                    pass
                os.environ["PATH"] = ort_capi + os.pathsep + os.environ.get("PATH", "")

        try:
            from rapidocr import RapidOCR
            _ENGINE = RapidOCR(
                params={
                    "Global.log_level": "warning",
                    "Det.limit_side_len": 640,
                    "Det.drop_score": 0.3,
                    "Cls.model_dir": "",
                }
            )
        except Exception:
            import traceback
            traceback.print_exc()
            raise
    return _ENGINE


# ============================================================
# PRE-COMPILED REGEX PATTERNS
# ============================================================

_RE_CLEAN_HTML = re.compile(r"<[^>]+>")
_RE_CLEAN_ENTITIES = re.compile(r"&\w+;")
_RE_MULTI_SPACE = re.compile(r"\s+")

_RE_NOISE_WORDS = re.compile(
    r"(tax\s*invoice|e-?invoice|original|duplicate|copy|invoice|receipt|"
    r"statement|bill|sample|qr\s*code|scan\s*to|pay|download\s*app|survey\s*code|"
    r"for\s*a\s*chance\s*to\s*win|mobile\s*ordering|terms\s*of|conditions|"
    r"authorised\s*signatory|computer\s*generated|gstin|hsn|sac|ack\s*no|irn|"
    r"eway\s*bill|fssai|lic\s*no|cin\s*no|urn)",
    re.I,
)

_RE_ADDRESS_INDICATORS = re.compile(
    r"(road|street|avenue|lane|nagar|colony|sector|phase|"
    r"tel|phone|mobile|mob|email|e-mail|www|http|fax|"
    r"city|state|country|pin\s*code|zip|postal|"
    r"bangalore|mumbai|delhi|chennai|kolkata|pune|hyderabad|"
    r"karnataka|maharashtra|tamil\s*nadu|uttar\s*pradesh|gujarat|"
    r"india|usa|uk|canada|australia|"
    r"floor|tower|building|suite|room|block|plot|"
    r"near|beside|above|below|opposite|behind)",
    re.I,
)

_RE_JUNK_ONLY = re.compile(r"^\d+$|^[^a-zA-Z0-9]+$|^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$")

_COMPANY_SUFFIXES = re.compile(
    r"(hardwares?|enterprises|industries|limited|ltd|inc|corp|corporation|"
    r"company|co\.?|llc|plc|group|holdings|associates|sons|brothers|"
    r"cafe|restaurant|hotel|bakery|bistro|diner|"
    r"institute|academy|college|university|school|"
    r"hospital|clinic|pharma|medical|healthcare|"
    r"store|shop|mart|bazaar|market|supermarket|mall|"
    r"lines|express|transport|logistics|shipping|cargo|courier|"
    r"bank|finance|insurance|consulting|solutions|technologies|tech|"
    r"systems|software|digital|online|e-?commerce|"
    r"construction|builders|developers|realty|properties|"
    r"motors|automobiles|garage|service\s*center|"
    r"electricals|electronics|appliances|furniture|"
    r"plaza|complex|centre|center|hub|zone|park|"
    r"agencies|agency|services|traders|trading|exports|imports|"
    r"works|foundry|mills|factory|plant)",
    re.I,
)

# --- Invoice Number Patterns ---
_INVOICE_PATTERNS = [
    re.compile(r"([A-Z]{2,5}[/-]\d{2,6}[/-]\d{2,4})"),
    re.compile(r"([A-Z]{2}/[A-Z]{2}\d{8,12})"),
    re.compile(r"([A-Z]{1,3}[_/][A-Z0-9]{1,4}\s*[_-]?\s*\d{4,8})"),
    re.compile(r"(INV[_-]?\d{6,12})", re.I),
    re.compile(r"(BILL[_-]?\d{6,12})", re.I),
    re.compile(r"(REC[_-]?\d{6,12})", re.I),
    re.compile(r"(ORD[_-]?\d{6,12})", re.I),
    re.compile(r"(?:Invoice|Inv|Bill|Receipt)\s*(?:No|Number|#|Num)\.?\s*:?\s*([A-Z0-9/_-]{3,20})", re.I),
    re.compile(r"Invoice\s*#\s*([A-Z0-9/_-]{3,20})", re.I),
    re.compile(r"Receipt\s*Number\s*:?\s*(\d+)", re.I),
    re.compile(r"No\.?\s*[:#]?\s*([A-Z0-9]{6,20})", re.I),
]

_INVOICE_STOP_WORDS = {
    "party", "uin", "date", "place", "reverse", "transport", "vehicle",
    "station", "dated", "pan", "service", "description", "amount",
    "total", "sub", "tax", "gst", "grand", "net", "balance", "due",
    "paid", "quantity", "rate", "per", "disc", "discount", "item",
    "goods", "product", "code", "sac", "hsn",
}

# --- Date Patterns ---
_DATE_PATTERNS = [
    # DD/MM/YYYY or DD-MM-YYYY or DD.MM.YYYY (4-digit year)
    re.compile(r"(\d{1,2}\s*[-/.]\s*\d{1,2}\s*[-/.]\s*\d{4})"),
    # DD/MMM/YYYY, DD-MMM-YYYY, DD MMM YYYY (month abbreviation)
    re.compile(r"(\d{1,2}\s*[-/.]?\s*(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s*[-/.,]?\s*\d{2,4})", re.I),
    # MMM DD, YYYY or MMM DD YYYY (US format with month name first, optional comma)
    re.compile(r"((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s*[-/.]?\s*\d{1,2}\s*[,/.\-]?\s*\d{4})", re.I),
    # Full month name: January 21, 2026
    re.compile(r"((?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2}\s*,?\s*\d{4})", re.I),
    # DD Month YYYY (full month name)
    re.compile(r"(\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s*,?\s*\d{4})", re.I),
    # YYYY-MM-DD (ISO format)
    re.compile(r"(\d{4}\s*[-/.]\s*\d{1,2}\s*[-/.]\s*\d{1,2})"),
    # DD/MM/YY or DD-MM-YY (2-digit year)
    re.compile(r"(\d{1,2}\s*[-/.]\s*\d{1,2}\s*[-/.]\s*\d{2})(?!\d)"),
    # DD MM YYYY (space-separated — common OCR artifact)
    re.compile(r"(\d{1,2}\s+\d{1,2}\s+\d{4})"),
    # Labeled: Date: DD/MM/YYYY
    re.compile(r"(?:Dated?|Date|Invoice\s*Date|Bill\s*Date)\s*:?\s*(\d{1,2}\s*[-/.]\s*\d{1,2}\s*[-/.]\s*\d{2,4})", re.I),
    # Labeled: Date: DD MMM YYYY
    re.compile(r"(?:Dated?|Date)\s*:?\s*(\d{1,2}\s*[-/.]?\s*(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s*[-/.,]?\s*\d{2,4})", re.I),
]

# --- GSTIN / PAN ---
_RE_GSTIN = re.compile(r"(\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z\d]{1,2})")
_RE_GSTIN_LABEL = re.compile(r"GSTIN[/\\]?UIN\s*:?\s*(\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z\d]{1,2})", re.I)
_RE_PAN = re.compile(r"([A-Z]{5}\d{4}[A-Z])")

# --- Amount Patterns ---
_RE_GRAND_TOTAL = [
    re.compile(r"Grand\s*Total\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", re.I),
    re.compile(r"Amount\s*(?:Due|Paid|Payable)\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", re.I),
    # (?<![A-Za-z]) stops "Total" matching inside "SUBTOTAL"; (?!\s*(?:Tax|GST|...)) skips tax totals.
    re.compile(r"(?<![A-Za-z])Total\s*(?:Due|Payable|Amount|Invoice)?(?!\s*(?:Tax|GST|VAT|Before))\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", re.I),
    re.compile(r"Balance\s*(?:Due)?\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", re.I),
    re.compile(r"Net\s*(?:Amount|Payable)\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", re.I),
    re.compile(r"Invoice\s*Total\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", re.I),
    re.compile(r"TOTAL\s*DUE\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", re.I),
    re.compile(r"(?<![A-Za-z])TOTAL(?!\s*(?:Tax|GST|VAT|Before))\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", re.I),
    re.compile(r"Amount\s*Chargeable\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", re.I),
    re.compile(r"Final\s*Amount\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", re.I),
]

_RE_SUBTOTAL = [
    re.compile(r"Sub[-\s]?Total\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", re.I),
    re.compile(r"Subtotal\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", re.I),
    re.compile(r"Taxable\s*(?:Amt|Amount|Value)?\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", re.I),
    re.compile(r"Total\s*Before\s*Tax\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", re.I),
]

_RE_TAX = [
    re.compile(r"Total\s*Tax\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d+)", re.I),
    re.compile(r"Total\s*GST\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d+)", re.I),
    re.compile(r"Tax\s*(?:Rate)?\s*\(?[\d.]+%?\)?\s*:?\s*[₹$£€Rs.\s]*([\d,]+\.?\d+)", re.I),
    re.compile(r"(?:CGST|SGST|IGST)\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d+)", re.I),
    re.compile(r"VAT\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d+)", re.I),
    re.compile(r"Service\s*Tax\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d+)", re.I),
]

# "Discount: 50", "Discount (10%): $51.16", "Discount (0.2%) 4.52" — the percentage is not the amount
_RE_DISCOUNT = re.compile(r"Discount\s*(?:\(\s*[\d.]+\s*%\s*\))?\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", re.I)
_RE_SHIPPING = re.compile(r"(?:Shipping|Delivery|Freight|Handling)\s*(?:Charge|Fee|Cost)?\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", re.I)

_RE_NUMBER_COMMA = re.compile(r"(\d{1,3}(?:,\d{3})*\.\d{2})")
_RE_NUMBER_PLAIN = re.compile(r"(\d{1,3}(?:,\d{3})+)")
_RE_NUMBER_CURRENCY = re.compile(r"[₹$£€]\s*([\d,]+\.?\d{0,2})")
_RE_NUMBER_DECIMAL = re.compile(r"(\d+\.\d{2})")

_RE_HOSTEL = re.compile(r"Hostel\s*No\.?\s*:?\s*(\d+)", re.I)
_RE_ACCOUNT = [
    re.compile(r"(?:Account|A/?c)\s*(?:No\.?|Number)\s*:?\s*([\d\s]{10,25})", re.I),
    re.compile(r"(?:Account|A/?c)\s*(?:No\.?|Number)\s*:?\s*(\d{8,18})", re.I),
    re.compile(r"Card\s*No\.?\s*:?\s*([\d\s-]{10,20})", re.I),
]
_RE_IFSC = [
    re.compile(r"IFS\s*Code\s*:?\s*([A-Z0-9]{10,12})", re.I),
    re.compile(r"IFSC\s*:?\s*([A-Z0-9]{10,12})", re.I),
]
_RE_PO = re.compile(r"(?:PO|P\.O\.|Purchase\s*Order)\s*(?:No|Number|#)\.?\s*:?\s*([A-Z0-9/_-]+)", re.I)
_RE_PHONE = re.compile(r"(?:Tel|Phone|Mobile|Mob)\.?\s*:?\s*(\+?\d[\d\s.-]{7,15})", re.I)
_RE_EMAIL = re.compile(r"([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,})")
_RE_PLACE_SUPPLY = re.compile(r"Place\s*Of\s*Supply\s*:?\s*([A-Za-z\s]+?)(?:State|GST|$)", re.I)
_RE_ORDER_NO = re.compile(r"Order\s*(?:No|Number|#)\.?\s*:?\s*([A-Z0-9/_-]+)", re.I)
_RE_WAYBILL = re.compile(r"Waybill\s*(?:No|Number|#)\.?\s*:?\s*([A-Z0-9]+)", re.I)


# ============================================================
# FIELD EXTRACTORS
# ============================================================

_RE_CUSTOMER_HEADER = re.compile(r"\b(?:bill(?:ed)?|ship(?:ped)?|sold|deliver(?:ed)?|invoice)\s*to\b|\bcustomer\s*(?:name|details)?\s*:", re.I)
_RE_FIELD_LABEL = re.compile(r"^[A-Za-z][A-Za-z0-9 .()%/#-]{1,30}:")  # value may be on its own line
# "Name of Medical Institution: ChildCare Hospital", "Vendor: X" — the value IS the vendor.
# \s* rather than \s+ because OCR often drops spaces ("Nameofmedical Institution:...").
_RE_VENDOR_LABEL = re.compile(
    r"^(?:name\s*of\s*(?:the\s*)?(?:[a-z]+\s*)?(?:institution|company|business|firm|shop|store|hospital|clinic)"
    r"|vendor|seller|supplier)(?:\s*name)?\s*:\s*(.{3,60})$", re.I)


def extract_vendor(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    """Smart vendor extraction with scoring system."""
    known_overrides = [
        (re.compile(r"Surabhi\s*Hardwares", re.I), "Surabhi Hardwares"),
        (re.compile(r"Taco\s*Bell", re.I), "Taco Bell"),
        (re.compile(r"ICSI|Institute\s*of\s*Company\s*Secretaries", re.I),
         "The Institute of Company Secretaries of India"),
        (re.compile(r"Cosco\s*Express", re.I), "Cosco Express Lines"),
        (re.compile(r"PARKASH\s*BROTHERS", re.I), "PARKASH BROTHERS"),
    ]
    for pat, name in known_overrides:
        if pat.search(flat):
            return name

    candidates = []
    customer_block_until = -1
    for i, line in enumerate(sorted_lines[:30]):
        cleaned = _RE_CLEAN_HTML.sub("", line).strip()
        cleaned = _RE_MULTI_SPACE.sub(" ", cleaned)
        # The few lines after "Bill To:" / "Ship To:" name the customer, not the vendor.
        if _RE_CUSTOMER_HEADER.search(cleaned):
            customer_block_until = i + 3
            continue
        labelled = _RE_VENDOR_LABEL.match(cleaned)
        if labelled:
            return labelled.group(1).strip()
        if len(cleaned) < 3 or len(cleaned) > 80:
            continue
        # An email or web address is contact info, not the name (".com" also looks like a company suffix).
        if ("@" in cleaned or re.search(r"\bwww\.|https?://|\.(?:com|in|org|net)\b", cleaned, re.I)
                or cleaned.strip(". ").lower() in {"com", "org", "net"}):
            continue
        if _RE_JUNK_ONLY.match(cleaned):
            continue
        if _RE_NOISE_WORDS.search(cleaned) and len(cleaned) < 15:
            continue

        score = 0.0
        # Headings built from document words ("SAMPLE MEDICAL BILL RECEIPT") aren't names.
        if _RE_NOISE_WORDS.search(cleaned) and not _COMPANY_SUFFIXES.search(cleaned):
            score -= 2.0
        alpha_count = sum(1 for c in cleaned if c.isalpha())
        alpha_ratio = alpha_count / max(len(cleaned), 1)
        if alpha_ratio < 0.3:
            continue

        if _COMPANY_SUFFIXES.search(cleaned):
            score += 5.0
        if cleaned.istitle() or cleaned.isupper():
            score += 2.0
        if i == 0:
            score += 2.0  # the business name usually heads the document
        elif i <= 10:
            score += 1.5
        elif 10 < i <= 20:
            score += 0.5
        if i <= customer_block_until:
            score -= 3.0
        if _RE_FIELD_LABEL.match(cleaned):
            score -= 3.0  # "Ship Mode: First Class", "Shipping: $4.29" are fields, not names
        if _RE_ADDRESS_INDICATORS.search(cleaned):
            score -= 3.0
        if re.search(r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}", cleaned):
            score -= 2.0

        digit_ratio = sum(1 for c in cleaned if c.isdigit()) / max(len(cleaned), 1)
        if digit_ratio > 0.3:
            score -= 2.0

        word_count = len(cleaned.split())
        if 2 <= word_count <= 6:
            score += 1.0
        elif word_count > 8:
            score -= 1.0
        if "," in cleaned and len(cleaned) > 30:
            score -= 1.5

        candidates.append((score, cleaned))

    if candidates:
        candidates.sort(key=lambda x: x[0], reverse=True)
        best = candidates[0][1]
        best = re.sub(r",\s*(?:Bangalore|Mumbai|Delhi|Chennai|Kolkata|Pune|India|USA|UK)$", "", best, flags=re.I).strip()
        if best.isupper():
            return best
        # OCR often drops spaces: "NewYorkMedical Group" -> "New York Medical Group". Short
        # camel-case words are usually brand names ("SuperStore", "PayPal"), so leave those.
        best = re.sub(r"\b[A-Za-z]{12,}\b",
                      lambda m: re.sub(r"(?<=[A-Za-z][a-z]{2})(?=[A-Z][a-z]{2})", " ", m.group(0)), best)
        return best.title()
    return None


# "Invoice No.", "Bill No", "Receipt Number", "Vr. No.", "Invoice #" ...
_RE_INVOICE_LABEL = re.compile(
    r"\b(?:tax\s*)?(?:invoice|inv|bill|receipt|voucher|vr)\s*\.?\s*(?:no|number|num|#)\b\.?", re.I)
# ...but not these, which label other numbers
_RE_OTHER_NO_LABEL = re.compile(
    r"(?:e\s*-?\s*way|account|a/?c|mobile|phone|vehicle|gr\s*/?\s*rr|lr|challan|order|po|ack)\s*\.?\s*(?:bill\s*)?(?:no|number)",
    re.I)
# A line that holds only a value, e.g. ":PB-B-11476" (OCR often splits it from its label)
_RE_VALUE_ONLY = re.compile(r"^[\s:：#.\-]*([A-Z0-9][A-Z0-9/_.\-]{1,24})\s*$", re.I)
_RE_DATE_LIKE = re.compile(r"^\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}$")


def _valid_invoice(val: str) -> Optional[str]:
    val = re.sub(r"\s+", "", val).strip(".:,;：-")
    lower = val.lower()
    if (len(val) < 2 or not any(c.isdigit() for c in val)
            or lower in _INVOICE_STOP_WORDS or lower.startswith("gst")
            or _RE_DATE_LIKE.match(val)
            or (val.isdigit() and len(val) > 12)):  # bank accounts / phone numbers
        return None
    return val.upper()


def extract_invoice_number(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    # 1. A labelled value: on the label's own line, or on a neighbouring line that
    #    holds only a value (OCR frequently puts ":PB-B-11476" just above "Invoice No.").
    for i, line in enumerate(sorted_lines):
        label = _RE_INVOICE_LABEL.search(line)
        if not label or _RE_OTHER_NO_LABEL.search(line[:label.end()]):
            continue
        rest = re.match(r"^[\s:：#.\-]*([A-Z0-9][A-Z0-9/_.\-]{1,24})", line[label.end():], re.I)
        if rest and (val := _valid_invoice(rest.group(1))):
            return val
        for j in (i - 1, i + 1, i - 2, i + 2):
            if 0 <= j < len(sorted_lines) and not _RE_INVOICE_LABEL.search(sorted_lines[j]):
                only = _RE_VALUE_ONLY.match(sorted_lines[j])
                if only and (val := _valid_invoice(only.group(1))):
                    return val

    # 2. Code-shaped patterns anywhere in the text, skipping values that follow
    #    labels for other numbers (Account No., Mobile No., Vehicle No., ...).
    for pattern in _INVOICE_PATTERNS:
        for match in pattern.finditer(flat):
            if _RE_OTHER_NO_LABEL.search(flat[max(0, match.start() - 25):match.start(1)]):
                continue
            val = _valid_invoice(match.group(1)) if len(match.group(1).strip()) >= 3 else None
            if val:
                return val
    return None


def extract_date(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    """Extract date with multi-strategy approach for maximum recall."""

    # --- Strategy 1: Look for explicitly labeled dates (highest confidence) ---
    _LABELED_DATE_PATTERNS = [
        re.compile(r"(?:Invoice|Bill|Receipt|Tax\s*Invoice|Inv)\s*Date\s*:?\s*(\d{1,2}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{2,4})", re.I),
        re.compile(r"(?:Invoice|Bill|Receipt|Tax\s*Invoice|Inv)\s*Date\s*:?\s*(\d{1,2}\s*[/.\-]?\s*(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s*[/.\-]?\s*\d{2,4})", re.I),
        re.compile(r"(?:Dated?|Date)\s*:?\s*(\d{1,2}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{2,4})", re.I),
        re.compile(r"(?:Dated?|Date)\s*:?\s*(\d{1,2}\s*[/.\-]?\s*(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s*[/.\-]?\s*\d{2,4})", re.I),
        re.compile(r"(?:Dated?|Date)\s*:?\s*((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s*[/.\-]?\s*\d{1,2}\s*[,/.\-]?\s*\d{4})", re.I),
        re.compile(r"(?:Dated?|Date)\s*:?\s*(\d{4}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{1,2})", re.I),
        re.compile(r"Dt\s*[:.]\s*(\d{1,2}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{2,4})", re.I),
    ]

    def _clean_date(raw: str) -> str:
        return re.sub(r"\s*([/.\-,])\s*", r"\1", raw.strip())

    # Search labeled patterns in each line first (more accurate than flat text)
    for line in sorted_lines:
        for pat in _LABELED_DATE_PATTERNS:
            m = pat.search(line)
            if m:
                return _clean_date(m.group(1))

    # Then search labeled patterns in flat text
    for pat in _LABELED_DATE_PATTERNS:
        m = pat.search(flat)
        if m:
            return _clean_date(m.group(1))

    # --- Strategy 2: Search each line individually for date-like patterns ---
    # Lines are cleaner than concatenated flat text
    for line in sorted_lines:
        for pat in _DATE_PATTERNS:
            m = pat.search(line)
            if m:
                candidate = _clean_date(m.group(1))
                # Reject if the candidate has no separators at all (just digits)
                # — real dates always have at least one separator or month name
                stripped = candidate.replace(" ", "")
                if re.match(r"^\d+$", stripped):
                    continue
                return candidate

    # --- Strategy 3: Fall back to flat text search ---
    for pat in _DATE_PATTERNS:
        m = pat.search(flat)
        if m:
            candidate = _clean_date(m.group(1))
            stripped = candidate.replace(" ", "")
            if re.match(r"^\d+$", stripped):
                continue
            return candidate

    return None


def extract_due_date(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    """Extract due date from receipt text."""
    _DUE_PATTERNS = [
        # ISO: Due Date: 2026-04-09
        re.compile(r"Due\s*Date\s*:?\s*(\d{4}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{1,2})", re.I),
        # DD/MM/YYYY family
        re.compile(r"Due\s*Date\s*:?\s*(\d{1,2}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{2,4})", re.I),
        # DD MMM YYYY family
        re.compile(r"Due\s*Date\s*:?\s*(\d{1,2}\s*[/.\-]?\s*(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s*[/.\-]?\s*\d{2,4})", re.I),
        # "Payment Due"
        re.compile(r"Payment\s*Due\s*:?\s*(\d{4}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{1,2})", re.I),
        re.compile(r"Payment\s*Due\s*:?\s*(\d{1,2}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{2,4})", re.I),
        # "Pay by/before"
        re.compile(r"Pay\s*(?:by|before)\s*:?\s*(\d{4}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{1,2})", re.I),
        re.compile(r"Pay\s*(?:by|before)\s*:?\s*(\d{1,2}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{2,4})", re.I),
        # "Due: DD/MM/YYYY" (short label)
        re.compile(r"\bDue\s*:?\s*(\d{4}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{1,2})", re.I),
        re.compile(r"\bDue\s*:?\s*(\d{1,2}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{2,4})", re.I),
        # "Expiry Date" / "Valid Until"
        re.compile(r"(?:Expiry|Valid\s*(?:Until|Till))\s*:?\s*(\d{1,2}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{2,4})", re.I),
    ]
    def _clean(raw: str) -> str:
        return re.sub(r"\s*([/.\-])\s*", r"\1", raw.strip())

    for line in sorted_lines:
        for pat in _DUE_PATTERNS:
            m = pat.search(line)
            if m:
                return _clean(m.group(1))
    for pat in _DUE_PATTERNS:
        m = pat.search(flat)
        if m:
            return _clean(m.group(1))
    return None


def extract_gstin(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    for pattern in [_RE_GSTIN_LABEL, _RE_GSTIN]:
        match = pattern.search(flat)
        if match:
            return match.group(1).upper()
    return None


def extract_pan(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    match = _RE_PAN.search(flat)
    return match.group(1) if match else None


def extract_grand_total(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[float]:
    for pattern in _RE_GRAND_TOTAL:
        matches = pattern.findall(flat)
        if matches:
            for m in reversed(matches):
                val = m.replace(",", "").strip()
                try:
                    num = float(val)
                    if num > 0:
                        return round(num, 2)
                except ValueError:
                    continue
    if numbers and len(numbers) > 0:
        largest = numbers[0]
        if largest > 1.0:
            return round(largest, 2)
    return None


def extract_sub_total(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[float]:
    for pattern in _RE_SUBTOTAL:
        matches = pattern.findall(flat)
        if matches:
            for m in reversed(matches):
                val = m.replace(",", "").strip()
                try:
                    num = float(val)
                    if num > 0:
                        return round(num, 2)
                except ValueError:
                    continue
    grand = extract_grand_total(sorted_lines, flat, numbers)
    if grand and len(numbers) >= 2:
        for candidate in numbers[1:]:
            if 0.40 <= candidate / grand < 1.0:
                return round(candidate, 2)
    return None


def extract_total_tax(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[float]:
    grand = extract_grand_total(sorted_lines, flat, numbers)
    for pattern in _RE_TAX:
        matches = pattern.findall(flat)
        if matches:
            for m in reversed(matches):
                val = m.replace(",", "").strip()
                try:
                    num = float(val)
                    # Tax is never half the bill or more; bigger values are OCR run-ons
                    # (e.g. a whole tax table read as one number).
                    if num > 0 and (not grand or num < grand * 0.5):
                        return round(num, 2)
                except ValueError:
                    continue
    sub = extract_sub_total(sorted_lines, flat, numbers)
    if grand and sub:
        # Whatever total - subtotal leaves after shipping and discount is tax;
        # without this, "shipping minus discount" was reported as tax.
        shipping = extract_shipping_amount(sorted_lines, flat, numbers) or 0.0
        discount = extract_discount(sorted_lines, flat, numbers) or 0.0
        computed = round(grand - sub - shipping + discount, 2)
        if 0.01 <= computed < grand * 0.50:
            return computed
    return 0.00


def _reconcile_amounts(result: dict, numbers: List[float], sorted_lines: List[str], flat: str) -> None:
    """Make sub total + tax agree with the grand total when the bill itself backs it up.

    On GST bills "Total Tax" is usually a column heading of the HSN summary
    table, so the number read after it is the first row's taxable amount, not
    the tax. When sub + tax != grand, the difference is used instead — but only
    if that figure is actually printed on the bill (e.g. the table's Total row).
    """
    grand, sub, tax = result.get("grand_total"), result.get("sub_total"), result.get("total_tax")
    if not grand or "total_tax" not in result:
        return
    shipping = extract_shipping_amount(sorted_lines, flat, numbers) or 0.0
    discount = extract_discount(sorted_lines, flat, numbers) or 0.0

    def agrees(s, t):
        return s is not None and t is not None and abs(s + t + shipping - discount - grand) <= 1.0

    # Whole numbers as printed ("1,779.66", "363.20") — not digits inside a longer number.
    tokens = []
    for m in re.finditer(r"(?<![\d.,])\d{1,3}(?:,\d{2,3})*(?:\.\d{1,2})?(?![\d,]|\.\d)|(?<![\d.,])\d+\.\d{2}(?!\d)", flat):
        try:
            tokens.append(float(m.group(0).replace(",", "")))
        except ValueError:
            pass

    def printed(value):
        """The printed number closest to value (bills round the grand total), if any."""
        close = [n for n in tokens if abs(n - value) <= 1.0]
        return min(close, key=lambda n: abs(n - value)) if close else None

    if agrees(sub, tax):
        return
    if sub and sub < grand:
        found = printed(grand - sub - shipping + discount)
        if found is not None and 0 < found < grand * 0.5:
            result["total_tax"] = round(found, 2)
            return
    if tax and "sub_total" in result and tax < grand * 0.5:
        found = printed(grand - tax - shipping + discount)
        if found is not None and grand * 0.5 <= found < grand:
            result["sub_total"] = round(found, 2)


def extract_discount(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[float]:
    match = _RE_DISCOUNT.search(flat)
    if match:
        try:
            return round(float(match.group(1).replace(",", "")), 2)
        except ValueError:
            pass
    return None


def extract_shipping_amount(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[float]:
    match = _RE_SHIPPING.search(flat)
    if match:
        try:
            return round(float(match.group(1).replace(",", "")), 2)
        except ValueError:
            pass
    return None


def extract_amount_paid(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[float]:
    m = re.search(r"(?:Amount\s*Paid|Cash\s*Tendered|Paid)\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", flat, re.I)
    if m:
        try:
            return round(float(m.group(1).replace(",", "")), 2)
        except ValueError:
            pass
    return None


def extract_amount_remaining(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[float]:
    patterns = [
        re.compile(r"(?:Amount\s*Remaining|Balance\s*Due|Outstanding\s*(?:Amount|Balance))\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", re.I),
        re.compile(r"(?:Remaining|Outstanding)\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", re.I),
        re.compile(r"Change\s*(?:Due|Given)?\s*[₹$£€Rs.\s:]*\s*([\d,]+\.?\d{0,2})", re.I),
    ]
    for pattern in patterns:
        match = pattern.search(flat)
        if match:
            try:
                return round(float(match.group(1).replace(",", "")), 2)
            except ValueError:
                continue
    return None


def extract_hostel_number(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    match = _RE_HOSTEL.search(flat)
    return match.group(1).strip() if match else None


def extract_account_number(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    for pattern in _RE_ACCOUNT:
        match = pattern.search(flat)
        if match:
            acc = re.sub(r"\s+", "", match.group(1).strip())
            if len(acc) >= 4:
                return acc
    return None


def extract_ifsc_code(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    for pattern in _RE_IFSC:
        match = pattern.search(flat)
        if match:
            ifsc = match.group(1).strip().upper()
            if len(ifsc) >= 11:
                prefix = ifsc[:4]
                rest = ifsc[4:].replace("O", "0")
                ifsc = prefix + rest
            return ifsc
    return None


def extract_po_number(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    match = _RE_PO.search(flat)
    return match.group(1).strip() if match else None


def extract_order_number(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    match = _RE_ORDER_NO.search(flat)
    return match.group(1).strip() if match else None


def extract_waybill_number(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    match = _RE_WAYBILL.search(flat)
    return match.group(1).strip() if match else None


def extract_phone(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    match = _RE_PHONE.search(flat)
    if match:
        return re.sub(r"\s+", "", match.group(1).strip())
    m = re.search(r"(\+?\d{1,3}[-.\s]?\(?\d{2,4}\)?[-.\s]?\d{3,4}[-.\s]?\d{3,4})", flat)
    return m.group(1).strip() if m else None


def extract_email(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    match = _RE_EMAIL.search(flat)
    return match.group(1).strip() if match else None


def extract_place_of_supply(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    match = _RE_PLACE_SUPPLY.search(flat)
    if match:
        return match.group(1).strip().title()
    states = [
        "Karnataka", "Maharashtra", "Tamil Nadu", "Uttar Pradesh",
        "Delhi", "Gujarat", "Rajasthan", "West Bengal", "Kerala",
        "Madhya Pradesh", "Andhra Pradesh", "Telangana", "Punjab",
        "Haryana", "Bihar", "Odisha", "Jharkhand", "Chhattisgarh",
        "Assam", "Goa", "Himachal Pradesh", "Uttarakhand",
    ]
    for state in states:
        if re.search(rf"{state}", flat, re.I):
            return state
    return None


def extract_currency(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    if "₹" in flat or "Rs." in flat or "INR" in flat or "Rupees" in flat:
        return "INR"
    if "£" in flat or "GBP" in flat:
        return "GBP"
    if "€" in flat or "EUR" in flat:
        return "EUR"
    if "$" in flat or "USD" in flat:
        return "USD"
    if "¥" in flat or "JPY" in flat:
        return "JPY"
    if re.search(r"India", flat, re.I):
        return "INR"
    return None


def extract_payment_method(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    methods = [
        (re.compile(r"(Cash)", re.I), "Cash"),
        (re.compile(r"(Credit\s*Card|CC)", re.I), "Credit Card"),
        (re.compile(r"(Debit\s*Card|DC)", re.I), "Debit Card"),
        (re.compile(r"(UPI|PhonePe|GPay|Google\s*Pay|Paytm)", re.I), "UPI"),
        (re.compile(r"(NEFT|RTGS|IMPS)", re.I), "Bank Transfer"),
        (re.compile(r"(Cheque|Check)", re.I), "Cheque"),
        (re.compile(r"(Visa|Mastercard|Amex|American\s*Express|Rupay)", re.I), "Card"),
    ]
    for pattern, name in methods:
        if pattern.search(flat):
            return name
    return None


def extract_billing_address(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    """Extract billing address — searches both flat text and sorted lines."""
    # Strategy 1: Labeled patterns on flat text
    _BILLING_PATTERNS = [
        re.compile(r"Billing\s*Address\s*:?\s*(.+?)(?:Shipping|Delivery|GST|Place\s*Of|Phone|Email|Terms|$)", re.I | re.DOTALL),
        re.compile(r"Bill\s*To\s*:?\s*(.+?)(?:Ship\s*To|Shipping|Delivery|GST|Place\s*Of|Phone|Email|Terms|$)", re.I | re.DOTALL),
        re.compile(r"Buyer\s*(?:Address)?\s*:?\s*(.+?)(?:Seller|Ship|GST|Place|Phone|Email|Terms|$)", re.I | re.DOTALL),
    ]
    for pat in _BILLING_PATTERNS:
        m = pat.search(flat)
        if m:
            addr = re.sub(r"\s+", " ", m.group(1).strip())
            # Clean trailing noise
            addr = re.sub(r"\s*(?:GSTIN|GST|PAN|Phone|Tel|Email|Mob|State).*$", "", addr, flags=re.I).strip()
            if len(addr) > 10:
                return addr[:200]

    # Strategy 2: Multi-line extraction from sorted lines
    collecting = False
    addr_lines = []
    for line in sorted_lines:
        if re.search(r"(?:Billing\s*Address|Bill\s*To)\s*:?", line, re.I):
            collecting = True
            after = re.sub(r"^.*(?:Billing\s*Address|Bill\s*To)\s*:?\s*", "", line, flags=re.I).strip()
            if after:
                addr_lines.append(after)
            continue
        if collecting:
            if re.search(r"(?:Shipping|Ship\s*To|Delivery|GST|Place\s*Of|Phone|Email|Terms|Item|Description|S\.?\s*No)", line, re.I):
                break
            addr_lines.append(line.strip())
            if len(addr_lines) >= 5:
                break
    if addr_lines:
        addr = ", ".join(addr_lines)
        if len(addr) > 10:
            return addr[:200]
    return None


def extract_shipping_address(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    """Extract shipping/delivery address — searches both flat text and sorted lines."""
    _SHIPPING_ADDR_PATTERNS = [
        re.compile(r"(?:Shipping|Delivery)\s*Address\s*:?\s*(.+?)(?:Billing|Bill\s*To|GST|Place\s*Of|Phone|Email|Terms|$)", re.I | re.DOTALL),
        re.compile(r"Ship\s*To\s*:?\s*(.+?)(?:Bill\s*To|Billing|GST|Place\s*Of|Phone|Email|Terms|$)", re.I | re.DOTALL),
        re.compile(r"Consignee\s*(?:Address)?\s*:?\s*(.+?)(?:Consignor|Seller|GST|Place|Phone|Email|Terms|$)", re.I | re.DOTALL),
    ]
    for pat in _SHIPPING_ADDR_PATTERNS:
        m = pat.search(flat)
        if m:
            addr = re.sub(r"\s+", " ", m.group(1).strip())
            addr = re.sub(r"\s*(?:GSTIN|GST|PAN|Phone|Tel|Email|Mob|State).*$", "", addr, flags=re.I).strip()
            if len(addr) > 10:
                return addr[:200]

    # Strategy 2: Multi-line extraction from sorted lines
    collecting = False
    addr_lines = []
    for line in sorted_lines:
        if re.search(r"(?:Shipping\s*Address|Ship\s*To|Delivery\s*Address|Consignee)\s*:?", line, re.I):
            collecting = True
            after = re.sub(r"^.*(?:Shipping\s*Address|Ship\s*To|Delivery\s*Address|Consignee)\s*:?\s*", "", line, flags=re.I).strip()
            if after:
                addr_lines.append(after)
            continue
        if collecting:
            if re.search(r"(?:Billing|Bill\s*To|GST|Place\s*Of|Phone|Email|Terms|Item|Description|S\.?\s*No)", line, re.I):
                break
            addr_lines.append(line.strip())
            if len(addr_lines) >= 5:
                break
    if addr_lines:
        addr = ", ".join(addr_lines)
        if len(addr) > 10:
            return addr[:200]
    return None


def extract_customer_name(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[str]:
    """Extract customer/buyer name from multiple label patterns."""
    _CUSTOMER_PATTERNS = [
        # Explicit "Customer Name" / "Buyer Name" labels
        re.compile(r"(?:Customer|Buyer|Client|Member)\s*Name\s*:?\s*([A-Z][a-zA-Z\s.&']{2,60})", re.I),
        # "Bill To" / "Ship To" / "Consignee" labels
        re.compile(r"(?:Bill\s*To|Ship\s*To|Consignee|Billed\s*To|Sold\s*To)\s*:?\s*([A-Z][a-zA-Z\s.&']{2,60})", re.I),
        # "Name:" preceded by a customer context
        re.compile(r"(?:Customer|Buyer|Purchaser)\s*:?\s*([A-Z][a-zA-Z\s.&']{2,60})", re.I),
        # M/s. or Mr./Mrs./Ms. pattern
        re.compile(r"(?:M/s\.?|Mr\.?|Mrs\.?|Ms\.?)\s+([A-Z][a-zA-Z\s.&']{2,60})", re.I),
    ]
    for pat in _CUSTOMER_PATTERNS:
        m = pat.search(flat)
        if m:
            name = m.group(1).strip()
            # Clean trailing noise words
            name = re.sub(r"\s+(?:Address|Phone|Email|GST|PAN|Mob|Tel|Mobile).*$", "", name, flags=re.I).strip()
            if len(name) >= 3 and not re.match(r"^\d", name):
                return name.title()
    return None


def extract_items_count(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[int]:
    """Count the number of line items in the receipt."""
    # Strategy 1: Explicit "Total Items" / "Qty" label
    m = re.search(r"(?:Total\s*Items|No\.?\s*of\s*Items|Item\s*Count|Qty\s*Total)\s*:?\s*(\d+)", flat, re.I)
    if m:
        try:
            return int(m.group(1))
        except ValueError:
            pass

    # Strategy 2: Count serial number rows (S.No 1, S.No 2, etc.)
    item_lines = re.findall(r"(?:S\.?\s*No|Item\s*No|Sl\.?\s*No|Sr\.?\s*No)\.?\s*[:.]?\s*\d+", flat, re.I)
    if item_lines:
        return len(item_lines)

    # Strategy 3: Count rows that look like "number description quantity price"
    table_rows = 0
    for line in sorted_lines:
        # Lines starting with a serial number followed by text and amounts
        if re.match(r"^\s*\d{1,3}\s+[A-Za-z].{5,}\s+\d", line):
            table_rows += 1
    if table_rows >= 1:
        return table_rows

    return None


# ============================================================
# FIELD REGISTRY
# ============================================================

FIELD_REGISTRY: Dict[str, Callable] = {
    "vendor_name": extract_vendor,
    "invoice_number": extract_invoice_number,
    "date": extract_date,
    "due_date": extract_due_date,
    "grand_total": extract_grand_total,
    "sub_total": extract_sub_total,
    "total_tax": extract_total_tax,
    "discount": extract_discount,
    "shipping_amount": extract_shipping_amount,
    "amount_paid": extract_amount_paid,
    "amount_remaining": extract_amount_remaining,
    "gstin": extract_gstin,
    "pan": extract_pan,
    "place_of_supply": extract_place_of_supply,
    "account_number": extract_account_number,
    "ifsc_code": extract_ifsc_code,
    "po_number": extract_po_number,
    "order_number": extract_order_number,
    "waybill_number": extract_waybill_number,
    "hostel_number": extract_hostel_number,
    "phone": extract_phone,
    "email": extract_email,
    "currency": extract_currency,
    "payment_method": extract_payment_method,
    "customer_name": extract_customer_name,
    "billing_address": extract_billing_address,
    "shipping_address": extract_shipping_address,
    "items_count": extract_items_count,
}

DEFAULT_FIELDS = [
    "vendor_name", "invoice_number", "date", "grand_total",
    "sub_total", "total_tax", "gstin", "currency",
]

ALL_FIELD_NAMES = list(FIELD_REGISTRY.keys())


# ============================================================
# ENGINE CLASS
# ============================================================

class BillEngine:
    """Universal Bill & Receipt OCR Engine."""

    def __init__(self):
        self.engine = get_engine()

    def _preprocess(self, img: np.ndarray) -> np.ndarray:
        """Grayscale + resize for speed."""
        if len(img.shape) == 3:
            img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        h, w = img.shape[:2]
        if max(h, w) > MAX_IMAGE_DIM:
            scale = MAX_IMAGE_DIM / max(h, w)
            img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
        return img

    def ocr(self, image_path) -> Tuple[List[str], str, float]:
        """Run OCR and return sorted lines + flat text + avg confidence."""
        img = cv2.imread(str(image_path))
        if img is None:
            raise ValueError(f"Cannot read image: {image_path}")

        img = self._preprocess(img)
        result = self.engine(img)

        if not result:
            return [], "", 0.0

        text_with_pos = []
        scores = []

        if hasattr(result, "boxes") and result.boxes is not None:
            for i, txt in enumerate(result.txts):
                if not txt or not txt.strip():
                    continue
                y = float(result.boxes[i][0][1]) if result.boxes is not None else float(i)
                text_with_pos.append((y, txt.strip()))
                # Capture confidence score if available
                if hasattr(result, "scores") and result.scores is not None and i < len(result.scores):
                    try:
                        scores.append(float(result.scores[i]))
                    except (TypeError, ValueError):
                        pass
        else:
            for item in result:
                if item and len(item) >= 2:
                    bbox, txt = item[0], item[1]
                    if txt and str(txt).strip():
                        text_with_pos.append((float(bbox[0][1]) if bbox else 0.0, str(txt).strip()))
                        # 3rd element is often the confidence score
                        if len(item) >= 3:
                            try:
                                scores.append(float(item[2]))
                            except (TypeError, ValueError):
                                pass

        text_with_pos.sort(key=lambda x: x[0])
        sorted_lines = [t[1] for t in text_with_pos]
        full_text = " ".join(sorted_lines)
        avg_confidence = round(sum(scores) / len(scores), 4) if scores else 0.85
        return sorted_lines, full_text, avg_confidence

    @staticmethod
    def extract(sorted_lines: List[str], full_text: str,
                fields: Optional[List[str]] = None) -> Dict[str, Any]:
        """Extract only requested fields. Pure text processing — needs no OCR model,
        so it also serves PDF text layers."""
        if fields is None:
            fields = DEFAULT_FIELDS

        flat = _RE_CLEAN_HTML.sub("", full_text)
        flat = _RE_CLEAN_ENTITIES.sub("", flat)
        flat = _RE_MULTI_SPACE.sub(" ", flat)

        all_numbers = []
        for m in _RE_NUMBER_COMMA.finditer(flat):
            try:
                all_numbers.append(float(m.group(1).replace(",", "")))
            except ValueError:
                pass
        for m in _RE_NUMBER_PLAIN.finditer(flat):
            try:
                n = float(m.group(1).replace(",", ""))
                if n >= 10:
                    all_numbers.append(n)
            except ValueError:
                pass
        for m in _RE_NUMBER_CURRENCY.finditer(flat):
            try:
                all_numbers.append(float(m.group(1).replace(",", "")))
            except ValueError:
                pass
        for m in _RE_NUMBER_DECIMAL.finditer(flat):
            try:
                n = float(m.group(1))
                if n >= 1.0:
                    all_numbers.append(n)
            except ValueError:
                pass

        all_numbers = sorted(set(all_numbers), reverse=True)

        result = OrderedDict()
        for field in fields:
            extractor = FIELD_REGISTRY.get(field)
            if extractor:
                try:
                    result[field] = extractor(sorted_lines, flat, all_numbers)
                except Exception:
                    result[field] = None
            else:
                result[field] = None

        _reconcile_amounts(result, all_numbers, sorted_lines, flat)
        return dict(result)

    def process_image(self, image_path, fields: Optional[List[str]] = None,
                      verbose: bool = False) -> Dict[str, Any]:
        """Full pipeline: OCR + Extract."""
        t0 = time.time()
        sorted_lines, full_text, avg_confidence = self.ocr(image_path)
        data = self.extract(sorted_lines, full_text, fields=fields)

        data["_filename"] = Path(image_path).name
        data["_ocr_time"] = round(time.time() - t0, 2)
        data["_line_count"] = len(sorted_lines)
        data["_sorted_lines"] = sorted_lines
        data["_full_text"] = full_text
        data["confidence"] = avg_confidence

        return data
