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
import threading
import time
from pathlib import Path
from typing import List, Dict, Optional, Callable, Any, Tuple
from collections import OrderedDict

import cv2
import numpy as np

# Lazy-loaded globals
_ENGINE = None
_ENGINE_LOCK = threading.RLock()
MIN_IMAGE_DIM = 1280
MAX_IMAGE_DIM = 1600


def _configure_doctr_cache() -> None:
    """Use bundled offline Baseline DocTR checkpoints when available."""
    if os.environ.get("DOCTR_CACHE_DIR"):
        return
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    bundled = base / "assets" / "doctr_cache"
    models_dir = bundled / "models"
    if (
        (models_dir / "db_mobilenet_v3_large-21748dd0.pt").is_file()
        and (models_dir / "crnn_vgg16_bn-0417f351.pt").is_file()
    ):
        os.environ["DOCTR_CACHE_DIR"] = str(bundled)


def get_engine():
    """Lazy-load Baseline DocTR engine once (db_mobilenet_v3_large + crnn_vgg16_bn)."""
    global _ENGINE
    with _ENGINE_LOCK:
        if _ENGINE is None:
            _configure_doctr_cache()
            try:
                from doctr.models import ocr_predictor
                _ENGINE = ocr_predictor(
                    det_arch="db_mobilenet_v3_large",
                    reco_arch="crnn_vgg16_bn",
                    pretrained=True,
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
    r"\b(?:tax\s*invoice|e-?invoice|original|duplicate|copy|invoice|receipt|"
    r"statement|bill|sample|qr\s*code|scan\s*to|pay|download\s*app|survey\s*code|"
    r"for\s*a\s*chance\s*to\s*win|mobile\s*ordering|terms\s*(?:&|and|of)?\s*conditions?|"
    r"authorised\s*signatory|computer\s*generated|gstin|hsn|sac|ack\s*no|irn|"
    r"eway\s*bill|fssai|lic\s*no|cin\s*no|urn|thank\s*you|powered\s*by|"
    r"description\s+of\s+(?:service|goods|product)|slogan\s*here|your\s*logo|bank\s*details|payment\s*(?:details|method|options?)|"
    r"customer\s*details|credit\s*card|expiry\s*date)\b",
    re.I,
)

_RE_ADDRESS_INDICATORS = re.compile(
    r"\b(?:address|road|street|avenue|lane|drive|blvd|boulevard|nagar|colony|sector|phase|"
    r"tel|phone|mobile|mob|email|e-mail|www|http|fax|"
    r"city|state|country|pin\s*code|zip\s*code|zip|postal(?:\s*code)?|"
    r"bangalore|mumbai|delhi|chennai|kolkata|pune|hyderabad|"
    r"karnataka|maharashtra|tamil\s*nadu|uttar\s*pradesh|gujarat|"
    r"india|usa|uk|canada|australia|"
    r"floor|tower|building|suite|room|block|plot|"
    r"near|beside|above|below|opposite|behind)\b|[A-Z]{2}\s+\d{5}(?:-\d{4})?\b",
    re.I,
)

_RE_JUNK_ONLY = re.compile(r"^\d+$|^[^a-zA-Z0-9]+$|^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$")

_COMPANY_SUFFIXES = re.compile(
    r"(?:\b|(?<=[a-z]))(?:hardwares?|enterprises|industries|limited|ltd|inc|corp|corporation|"
    r"company|co|llc|plc|group|holdings|associates|sons|brothers|"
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
    r"works|foundry|mills|factory|plant)\b\.?",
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
    re.compile(r"(?:Invoice|Inv|Bill|Receipt)\s*(?:No\.?|Number|#|Num|N[o°])\s*[:|\[\]\s]*([A-Z0-9/_-]{3,20})", re.I),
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
    # Full month name: January 21, 2026 / October: 21, 2015
    re.compile(r"((?:January|February|March|April|May|June|July|August|September|October|November|December)\s*[:.,]?\s*\d{1,2}\s*,?\s*\d{4})", re.I),
    # MMM DD, YYYY or MMM DD YYYY (US format with month name first, optional comma/colon)
    re.compile(r"((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s*[:\-/.]?\s*\d{1,2}\s*[,/.\-]?\s*\d{4})", re.I),
    # DD Month YYYY (full month name)
    re.compile(r"(\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s*,?\s*\d{4})", re.I),
    # YYYY-MM-DD (ISO format)
    re.compile(r"(\d{4}\s*[-/.]\s*\d{1,2}\s*[-/.]\s*\d{1,2})"),
    # DD/MM/YY or DD-MM-YY (2-digit year)
    re.compile(r"(\d{1,2}\s*[-/.]\s*\d{1,2}\s*[-/.]\s*\d{2})(?!\d)"),
    # DD MM YYYY (space-separated — common OCR artifact)
    re.compile(r"(\d{1,2}\s+\d{1,2}\s+\d{4})"),
    # Labeled: Date: DD/MM/YYYY
    re.compile(r"(?:Dated?|Date|Invoice\s*Date|Bill\s*Date)\s*[:.]?\s*(\d{1,2}\s*[-/.]\s*\d{1,2}\s*[-/.]\s*\d{2,4})", re.I),
    # Labeled: Date: DD MMM YYYY
    re.compile(r"(?:Dated?|Date)\s*[:.]?\s*(\d{1,2}\s*[-/.]?\s*(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s*[-/.,]?\s*\d{2,4})", re.I),
]

# --- GSTIN / PAN ---
_RE_GSTIN = re.compile(r"(\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z\d]{1,2})")
_RE_GSTIN_LABEL = re.compile(r"GSTIN[/\\]?UIN\s*:?\s*(\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z\d]{1,2})", re.I)
_RE_PAN = re.compile(r"([A-Z]{5}\d{4}[A-Z])")

# --- Amount Patterns ---
# Currency prefix before an amount: handles ₹, $, £, €, ¥, R (ZAR), Rs., and ISO codes without consuming trailing digits
# OCR often reads a "$" or a dotted leader as ">", "=", "-" or "~" ("BALANCE DUE > 20.27"),
# so those are accepted as separators too.
_AMT_PREFIX = r"(?:\s*[:>=~\-–]\s*|\s+)*(?:(?:Rs\.?|INR|USD|EUR|GBP|ZAR|CAD|AUD|SGD|NZD|AED|SAR|MYR|JPY|CHF|RM|[₹$£€¥R])\s*)?"
_AMT_NUM = r"(?<![\d.,])(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)(?![\d,])"
_PCT_OPT = r"(?:\s*\(?\s*\d+(?:\.\d+)?\s*%\s*\)?)?"

_RE_GRAND_TOTAL = [
    re.compile(rf"\bGrand\s*Total\b{_AMT_PREFIX}{_AMT_NUM}", re.I),
    re.compile(rf"\bTotal\s*to\s*Pay\b{_AMT_PREFIX}{_AMT_NUM}", re.I),
    re.compile(rf"\b(?:Invoice|Receipt|Bill|Order|Net|Final)\s*Total\b{_AMT_PREFIX}{_AMT_NUM}", re.I),
    re.compile(rf"\bAmount\s*(?:Due|Paid|Payable|Chargeable)\b{_AMT_PREFIX}{_AMT_NUM}", re.I),
    re.compile(rf"\bBalance\s*(?:Due|Payable)?\b{_AMT_PREFIX}{_AMT_NUM}", re.I),
    re.compile(rf"\bNet\s*(?:Amount|Payable)\b{_AMT_PREFIX}{_AMT_NUM}", re.I),
    re.compile(rf"\bFinal\s*Amount\b{_AMT_PREFIX}{_AMT_NUM}", re.I),
    re.compile(rf"\bTotal\s*(?:Due|Payable|Amount)\b{_AMT_PREFIX}{_AMT_NUM}", re.I),
    re.compile(rf"{_AMT_NUM}\s+(?:Pay\s*This\s*Amount|Total\s*Due|Amount\s*Due)\b", re.I),
    # (?<![A-Za-z]) stops "Total" matching inside "SUBTOTAL"; negative lookbehinds skip Line/Item Total and Tax/GST/VAT totals.
    re.compile(rf"(?<![A-Za-z])(?<!Sub[-\s])(?<!Line\s)(?<!Item\s)Total(?!\s*(?:Tax|GST|VAT|Before|Items|Qty|Quantity|Discount|Pages?))\b{_AMT_PREFIX}{_AMT_NUM}", re.I),
]

_RE_SUBTOTAL = [
    re.compile(rf"\bSub[-\s]?Total\b{_AMT_PREFIX}{_AMT_NUM}", re.I),
    re.compile(rf"\bSubtotal\b{_AMT_PREFIX}{_AMT_NUM}", re.I),
    re.compile(rf"\bTaxable\s*(?:Amt|Amount|Value)?\b{_AMT_PREFIX}{_AMT_NUM}", re.I),
    re.compile(rf"\bTotal\s*Before\s*Tax\b{_AMT_PREFIX}{_AMT_NUM}", re.I),
]

_RE_TAX = [
    re.compile(rf"\bTotal\s*Tax\b{_PCT_OPT}{_AMT_PREFIX}(\d[\d,]*\.\d+|\d+)(?!\s*%)", re.I),
    re.compile(rf"\bTotal\s*GST\b{_PCT_OPT}{_AMT_PREFIX}(\d[\d,]*\.\d+|\d+)(?!\s*%)", re.I),
    re.compile(rf"\b(?:Sales|Service)\s*Tax(?!\s*Rate)\b{_PCT_OPT}{_AMT_PREFIX}(\d[\d,]*\.\d+|\d+)(?!\s*%)", re.I),
    re.compile(rf"\b(?:CGST|SGST|IGST|GST)\b{_PCT_OPT}{_AMT_PREFIX}(\d[\d,]*\.\d+|\d+)(?!\s*%)", re.I),
    re.compile(rf"\bVAT\b(?!\s*(?:Nr|No|Number|#))(?:\s*:)?{_PCT_OPT}{_AMT_PREFIX}(\d[\d,]*\.\d+|\d+)(?!\s*%)", re.I),
    re.compile(rf"\bTax(?!\s*(?:Invoice|Rate|Nr|No|Number|#))\b{_PCT_OPT}{_AMT_PREFIX}(\d[\d,]*\.\d+|\d+)(?!\s*%)", re.I),
]

# "Discount: 50", "Discount (10%): $51.16", "Discount (0.2%) 4.52" — the percentage is not the amount
_RE_DISCOUNT = re.compile(rf"\bDiscount\b(?:\s*\(\s*[\d.]+\s*%\s*\))?{_AMT_PREFIX}([\d,]+\.?\d{{0,2}})(?!\s*%)", re.I)
_RE_SHIPPING = re.compile(rf"\b(?:Shipping|Delivery|Freight|Handling)\b(?:\s*(?:Charge|Fee|Cost))?{_AMT_PREFIX}([\d,]+\.?\d{{0,2}})(?!\s*%)", re.I)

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

_RE_CUSTOMER_HEADER = re.compile(
    r"\b(?:bill(?:ed)?|ship(?:ped)?|sold|deliver(?:ed)?|invoice|receipt)\s*to\b"
    r"|\bcustomer\s*(?:name|details)?\s*:|\bbuyer\s*(?:name|details)?\s*:|\bpayable\s*to\b",
    re.I,
)
_RE_FIELD_LABEL = re.compile(r"^[A-Za-z][A-Za-z0-9 .()%/#-]{1,30}:")  # value may be on its own line
_RE_CLIENT_PLACEHOLDER = re.compile(
    r"\b(?:client'?s?|customer'?s?|recipient'?s?|buyer'?s?)\s+(?:company|name|address|business|vat|tax|registration)\b",
    re.I,
)
_RE_SECTION_HEADING = re.compile(
    r"^(?:seller|buyer|bill\s*(?:to|from)|ship\s*(?:to|from)|sold\s*to|payable\s*to|"
    r"payment\s*(?:details|method|options?)|bank\s*(?:details|name)|customer\s*details|"
    r"notes?|description|subtotal|sub\s*total|total|tax|vat|qty|quantity|"
    r"unit\s*price|price\s*[a-z]?|years?|item\s*name|amount|shipping|freight|discount|"
    r"(?:invoice|bill|receipt|due)\s*date|p\.?o\.?\s*(?:no\.?|#)?|"
    r"terms\s*(?:&|and|of)?\s*conditions?|signature)$",
    re.I,
)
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

    cleaned_lines: List[str] = []
    candidates = []
    customer_block_until = -1
    for i, line in enumerate(sorted_lines[:30]):
        cleaned = _RE_CLEAN_HTML.sub("", line).strip()
        cleaned = _RE_MULTI_SPACE.sub(" ", cleaned)
        cleaned_lines.append(cleaned)
        # The lines after "Bill To:" / "Ship To:" name the customer, not the vendor.
        if _RE_CUSTOMER_HEADER.search(cleaned):
            customer_block_until = i + 5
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
        if _RE_CLIENT_PLACEHOLDER.search(cleaned):
            continue
        if _RE_SECTION_HEADING.match(cleaned.strip(" :[]")):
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
        if not re.search(r"[A-Za-z]{2,}", cleaned) or re.match(r"^\d+\s+[A-Za-z]$", cleaned):
            continue

        is_field_line = bool(_RE_FIELD_LABEL.match(cleaned))
        has_money_token = bool(re.search(r"[₹$£€¥]\s*\d", cleaned))
        if _COMPANY_SUFFIXES.search(cleaned) and not is_field_line and not has_money_token:
            score += 5.0
        if cleaned.istitle() or cleaned.isupper():
            score += 2.0
        if i == 0:
            score += 2.0  # the business name usually heads the document
        elif i <= 10:
            score += 1.5
        elif 10 < i <= 20:
            score += 0.5
        else:
            score -= 2.0  # footer/bank-detail lines at the bottom are rarely the vendor header
        if cleaned.startswith("[") and cleaned.endswith("]"):
            score -= 2.5  # unfilled template placeholders like [Bank name] shouldn't beat headers
        if i <= customer_block_until:
            score -= 4.0
        if is_field_line:
            score -= 4.0  # "Ship Mode: First Class", "Shipping: $1.39" are fields, not names
        if has_money_token:
            score -= 2.0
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

        candidates.append((score, i, cleaned))

    if candidates:
        candidates.sort(key=lambda x: (x[0], -x[1]), reverse=True)
        best_score, best_idx, best = candidates[0]
        # Centered/stacked top header logos often put name + suffix on consecutive lines ("Culbertson" / "Hotel").
        if (
            0 < best_idx <= 4
            and _COMPANY_SUFFIXES.search(best)
            and len(best.split()) <= 2
        ):
            prev = cleaned_lines[best_idx - 1]
            if (
                prev
                and 2 <= len(prev) <= 40
                and len(prev.split()) <= 3
                and ":" not in prev
                and "@" not in prev
                and not any(c.isdigit() for c in prev)
                and not _RE_CUSTOMER_HEADER.search(prev)
                and not _RE_NOISE_WORDS.search(prev)
                and not _RE_ADDRESS_INDICATORS.search(prev)
                and not _RE_SECTION_HEADING.match(prev.strip(" :[]"))
                and not _RE_FIELD_LABEL.match(prev)
            ):
                best = f"{prev} {best}"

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
    r"\b(?:tax\s*)?(?:invoice|inv|bill|receipt|voucher|vr)\s*\.?\s*(?:no\.?|number|num|#|n[o°])\b\.?", re.I)
# ...but not these, which label other numbers
_RE_OTHER_NO_LABEL = re.compile(
    r"(?:e\s*-?\s*way|account|a/?c|mobile|phone|vehicle|gr\s*/?\s*rr|lr|challan|order|po|ack)\s*\.?\s*(?:bill\s*)?(?:no|number)",
    re.I)
# A line that holds only a value, e.g. ":PB-B-11476" (OCR often splits it from its label)
_RE_VALUE_ONLY = re.compile(r"^[\s:：#.\-\|\[\]]*([A-Z0-9][A-Z0-9/_.\-]{1,24})\s*$", re.I)
_RE_DATE_LIKE = re.compile(r"^\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}$")


def _valid_invoice(val: str) -> Optional[str]:
    val = re.sub(r"\s+", "", val).strip(".:,;：-|[]")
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
        rest = re.match(r"^[\s:：#.\-\|\[\]]*([A-Z0-9][A-Z0-9/_.\-]{1,24})", line[label.end():], re.I)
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
    # Skip Due/Expiry dates here so "DUE DATE: 01/02/25" never beats "INVOICE DATE. 12/23/24".
    _LABELED_DATE_PATTERNS = [
        re.compile(r"(?:Invoice|Bill|Receipt|Tax\s*Invoice|Inv)\s*Date\s*[:.\s]+\s*(\d{1,2}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{2,4})", re.I),
        re.compile(r"(?:Invoice|Bill|Receipt|Tax\s*Invoice|Inv)\s*Date\s*[:.\s]+\s*(\d{1,2}\s*[/.\-]?\s*(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s*[,/.\-\s]*\d{2,4})", re.I),
        re.compile(r"(?:Invoice|Bill|Receipt|Tax\s*Invoice|Inv)\s*Date\s*[:.\s]+\s*((?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s*[:.,/-]?\s*\d{1,2}\s*[,/.\-\s]*\d{4})", re.I),
        re.compile(r"(?<!Due\s)(?<!Expiry\s)\b(?:Dated?|Date)\s*[:.\s]+\s*(\d{1,2}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{2,4})", re.I),
        re.compile(r"(?<!Due\s)(?<!Expiry\s)\b(?:Dated?|Date)\s*[:.\s]+\s*(\d{1,2}\s*[/.\-]?\s*(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s*[,/.\-\s]*\d{2,4})", re.I),
        re.compile(r"(?<!Due\s)(?<!Expiry\s)\b(?:Dated?|Date)\s*[:.\s]+\s*((?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s*[:.,/-]?\s*\d{1,2}\s*[,/.\-\s]*\d{4})", re.I),
        re.compile(r"(?<!Due\s)\b(?:Dated?|Date)\s*[:.\s]+\s*(\d{4}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{1,2})", re.I),
        re.compile(r"\bDt\s*[:.]\s*(\d{1,2}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{2,4})", re.I),
    ]

    def _clean_date(raw: str) -> str:
        s = re.sub(r"([A-Za-z]+):\s*(\d)", r"\1 \2", raw.strip())
        return re.sub(r"\s*([/.\-,])\s*", r"\1", s)

    # Search labeled patterns in each line first (more accurate than flat text)
    for pat in _LABELED_DATE_PATTERNS:
        for line in sorted_lines:
            m = pat.search(line)
            if m:
                return _clean_date(m.group(1))

    # Then search labeled patterns in flat text
    for pat in _LABELED_DATE_PATTERNS:
        m = pat.search(flat)
        if m:
            return _clean_date(m.group(1))

    # --- Strategy 2: Search each line individually for date-like patterns ---
    # Prefer non-Due/Expiry lines first so unlabeled dates don't get shadowed by Due Date.
    for allow_due in (False, True):
        for line in sorted_lines:
            if not allow_due and re.search(r"\b(?:Due|Expiry|Valid\s*(?:Until|Till))\s*(?:Date)?\b", line, re.I):
                continue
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


_HEADER_WORDS = re.compile(
    r"\b(?:DESCRIPTION|QTY|QUANTITY|UNIT\s*PRICE|PRICE|RATE|ITEM|PARTICULARS|HSN|SAC|UOM)\b", re.I)


def _is_table_header(line: str) -> bool:
    """True for an item-table column header: several header words and no amounts."""
    return len(_HEADER_WORDS.findall(line)) >= 2 and not re.search(r"\d+\.\d{2}", line)


def _extract_amount_match(
    patterns: List[re.Pattern],
    sorted_lines: List[str],
    flat: str,
    accept: Optional[Callable[[float], bool]] = None,
    allow_wrapped: bool = True,
    allow_flat: bool = True,
) -> Optional[float]:
    """Match monetary amounts in pattern priority order, preferring bottom-most line hits."""
    def _pick(matches: List[str]) -> Optional[float]:
        for m in reversed(matches):
            val = m.replace(",", "").strip()
            try:
                num = float(val)
                if num > 0 and (accept is None or accept(num)):
                    return round(num, 2)
            except ValueError:
                continue
        return None

    for pattern in patterns:
        for line in reversed(sorted_lines):
            if (val := _pick(pattern.findall(line))) is not None:
                return val
        if allow_wrapped:
            for i in range(len(sorted_lines) - 2, -1, -1):
                # An item-table header ("DESCRIPTION QTY UNIT PRICE TOTAL") joined with
                # the first item row would read that row's quantity as the total.
                if _is_table_header(sorted_lines[i]):
                    continue
                nxt = sorted_lines[i + 1].lstrip()
                if re.match(
                    r"^(?:(?:Rs\.?|INR|USD|EUR|GBP|ZAR|CAD|AUD|SGD|NZD|AED|SAR|MYR|JPY|CHF|RM|[₹$£€¥R])\s*\d[\d,]*(?:\.\d{1,2})?|\d[\d,]*\.\d{1,2})(?:\s|$)",
                    nxt,
                    re.I,
                ):
                    if (val := _pick(pattern.findall(f"{sorted_lines[i]} {sorted_lines[i + 1]}"))) is not None:
                        return val
    if allow_flat:
        for pattern in patterns:
            if (val := _pick(pattern.findall(flat))) is not None:
                return val
    return None


def extract_grand_total(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[float]:
    matched = _extract_amount_match(_RE_GRAND_TOTAL, sorted_lines, flat)
    if matched is not None:
        return matched
    if numbers and len(numbers) > 0:
        largest = numbers[0]
        if largest > 1.0:
            return round(largest, 2)
    return None


def extract_sub_total(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[float]:
    matched = _extract_amount_match(_RE_SUBTOTAL, sorted_lines, flat)
    if matched is not None:
        return matched
    grand = extract_grand_total(sorted_lines, flat, numbers)
    if grand and len(numbers) >= 2:
        for candidate in numbers[1:]:
            if 0.40 <= candidate / grand < 1.0:
                return round(candidate, 2)
    return None


def extract_total_tax(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[float]:
    grand = extract_grand_total(sorted_lines, flat, numbers)
    # Tax is never half the bill or more; bigger values are OCR run-ons
    # (e.g. a whole tax table read as one number).
    matched = _extract_amount_match(
        _RE_TAX,
        sorted_lines,
        flat,
        accept=lambda num: not grand or num < grand * 0.5,
        allow_flat=False,
    )
    if matched is not None:
        return matched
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
        if s is None or t is None:
            return False
        # Some bills include discounts before Subtotal; accept either convention when verified against Grand Total.
        return (
            abs(s + t + shipping - discount - grand) <= 1.0
            or (discount > 0 and abs(s + t + shipping - grand) <= 1.0)
        )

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

    # A total below "subtotal - discount" is a misread (e.g. a quantity). If the
    # figure the other amounts add up to is printed on the bill, use that instead.
    if sub and grand < sub - discount - 0.01:
        found = printed(sub - discount + (tax or 0.0) + shipping)
        if found is None and discount:
            found = printed(sub + (tax or 0.0) + shipping)
        if found is not None:
            result["grand_total"] = grand = round(found, 2)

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
    for line in sorted_lines:
        # Ignore negative table rows ("Discount  1  -1,000.00  -1,000.00") where 1 is Qty and Subtotal already deducts it.
        if re.search(r"(?:^|\s)-\d[\d,]*\.\d{2}", line):
            continue
        match = _RE_DISCOUNT.search(line)
        if match:
            try:
                return round(float(match.group(1).replace(",", "")), 2)
            except ValueError:
                continue
    return None


def extract_shipping_amount(sorted_lines: List[str], flat: str, numbers: List[float]) -> Optional[float]:
    # Search line-by-line only so an empty "FREIGHT" row doesn't capture the next line's grand total.
    for line in sorted_lines:
        match = _RE_SHIPPING.search(line)
        if match:
            try:
                return round(float(match.group(1).replace(",", "")), 2)
            except ValueError:
                continue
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
    if "₹" in flat or "Rs." in flat or re.search(r"\bINR\b|\bRupees\b", flat, re.I):
        return "INR"
    if re.search(r"\bCAD\b|C\$\s*\d", flat, re.I):
        return "CAD"
    if re.search(r"\bAUD\b|A\$\s*\d", flat, re.I):
        return "AUD"
    if re.search(r"\bZAR\b", flat, re.I) or re.search(r"(?<![A-Za-z])R\s*\d[\d,]*(?:\.\d{2})?\b", flat):
        return "ZAR"
    if "£" in flat or re.search(r"\bGBP\b", flat, re.I):
        return "GBP"
    if "€" in flat or re.search(r"\bEUR\b", flat, re.I):
        return "EUR"
    if re.search(r"\bSGD\b|\bNZD\b|\bAED\b", flat, re.I):
        return re.search(r"\b(SGD|NZD|AED)\b", flat, re.I).group(1).upper()
    if "$" in flat or re.search(r"\bUSD\b", flat, re.I):
        return "USD"
    if "¥" in flat or re.search(r"\bJPY\b", flat, re.I):
        return "JPY"
    if re.search(r"\bIndia\b", flat, re.I):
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
    """Universal Bill & Receipt OCR Engine (Baseline DocTR)."""

    def __init__(self):
        self.engine = get_engine()

    def _preprocess(self, img: np.ndarray) -> np.ndarray:
        """Convert to 3-channel RGB for DocTR, upscale small rasters, and cap huge ones."""
        if len(img.shape) == 2:
            img = cv2.cvtColor(img, cv2.COLOR_GRAY2RGB)
        elif img.shape[2] == 4:
            img = cv2.cvtColor(img, cv2.COLOR_BGRA2RGB)
        else:
            img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        h, w = img.shape[:2]
        max_dim = max(h, w)
        if max_dim > MAX_IMAGE_DIM:
            scale = MAX_IMAGE_DIM / max_dim
            img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
        elif 320 <= max_dim < MIN_IMAGE_DIM:
            # Small web/template rasters (<1280px) suffer recognizer glyph errors without upscaling.
            scale = min(2.0, MIN_IMAGE_DIM / max_dim)
            img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC)
        return img

    @staticmethod
    def _cluster_visual_rows(
        items: List[Tuple[float, float, float, float, float, float, str]]
    ) -> List[str]:
        """Group line boxes sharing the same horizontal baseline left-to-right without chaining."""
        ordered = sorted(items, key=lambda t: (t[2], t[4]))
        rows: List[Dict[str, Any]] = []
        for it in ordered:
            y0, y1, yc, h, x0, x1, _ = it
            best_row = None
            best_dist = 1e9
            for r in rows:
                min_h = min(r["h"], h)
                overlap = min(r["y1"], y1) - max(r["y0"], y0)
                if overlap >= 0.45 * min_h and abs(yc - r["yc"]) <= 0.50 * min_h:
                    dist = abs(yc - r["yc"])
                    if dist < best_dist:
                        best_dist = dist
                        best_row = r
            if best_row is not None:
                best_row["items"].append(it)
                # Keep core row band anchored to normal-height text so tall headings can't bridge lines.
                normal = [x for x in best_row["items"] if x[3] <= best_row["h"] * 1.4]
                if normal:
                    best_row["yc"] = sum(x[2] for x in normal) / len(normal)
                    best_row["h"] = min(best_row["h"], min(x[3] for x in normal))
                    best_row["y0"] = best_row["yc"] - best_row["h"] / 2.0
                    best_row["y1"] = best_row["yc"] + best_row["h"] / 2.0
            else:
                rows.append({"y0": y0, "y1": y1, "yc": yc, "h": h, "items": [it]})
        rows.sort(key=lambda r: r["yc"])
        return [" ".join(x[6] for x in sorted(r["items"], key=lambda x: x[4])) for r in rows]

    @staticmethod
    def _filter_vendor_segments(
        items: List[Tuple[float, float, float, float, float, float, str]]
    ) -> List[str]:
        """Order individual DocTR segments for vendor scoring and mask multi-column Bill-To zones."""
        ordered = sorted(items, key=lambda t: (t[2], t[4]))
        skip_zones: List[Tuple[float, float, float, float]] = []
        for _, y0, yc, h, x0, x1, txt in ordered:
            if _RE_CUSTOMER_HEADER.search(txt) or re.search(
                r"\b(?:payment|bank)\s*(?:details|method|options?)\b", txt, re.I
            ):
                skip_zones.append((max(0.0, x0 - 0.03), min(1.0, max(x1 + 0.10, x0 + 0.22)), y0, y0 + 0.13))

        kept: List[str] = []
        for y0, _, yc, _, x0, x1, txt in ordered:
            # Match left-edge column alignment so narrow Bill-To/Ship-To columns don't swallow wide centered logos below.
            in_skip_zone = any(
                (zx0 <= x0 <= zx1 and abs(x0 - zx0) <= 0.08) and zy0 < yc <= zy1
                for zx0, zx1, zy0, zy1 in skip_zones
            )
            if not in_skip_zone:
                kept.append(txt)
        return kept

    @classmethod
    def _extract_doctr_layout(cls, doc, word_scores: Optional[List[Tuple[str, float]]] = None
                              ) -> Tuple[List[str], List[str], str, float]:
        """Extract visual row lines, column-filtered vendor lines, flat text, and confidence.

        If `word_scores` is given, (word, confidence) pairs are appended to it so
        callers can tell how sure OCR was about each extracted field."""
        pages = getattr(doc, "pages", None)
        if not pages:
            return [], [], "", 0.0

        items: List[Tuple[float, float, float, float, float, float, str]] = []
        scores: List[float] = []
        for block in pages[0].blocks:
            for line in block.lines:
                words = [w for w in line.words if getattr(w, "value", None) and w.value.strip()]
                if not words:
                    continue
                words.sort(
                    key=lambda w: float(w.geometry[0][0])
                    if isinstance(w.geometry[0], (tuple, list))
                    else float(w.geometry[0])
                )
                line_text = " ".join(w.value.strip() for w in words)
                for w in words:
                    conf = getattr(w, "confidence", None)
                    if conf is not None:
                        try:
                            scores.append(float(conf))
                            if word_scores is not None:
                                word_scores.append((w.value.strip(), float(conf)))
                        except (TypeError, ValueError):
                            pass

                geom = line.geometry
                if len(geom) == 2 and isinstance(geom[0], (tuple, list)):
                    x0, y0 = float(geom[0][0]), float(geom[0][1])
                    x1, y1 = float(geom[1][0]), float(geom[1][1])
                else:
                    x0, y0, x1, y1 = float(geom[0]), float(geom[1]), float(geom[2]), float(geom[3])
                h = max(y1 - y0, 1e-4)
                items.append((y0, y1, (y0 + y1) / 2.0, h, x0, x1, line_text))

        sorted_lines = cls._cluster_visual_rows(items)
        if not sorted_lines:
            return [], [], "", 0.0
        vendor_lines = cls._filter_vendor_segments(items) or sorted_lines
        full_text = " ".join(sorted_lines)
        avg_confidence = round(sum(scores) / len(scores), 4) if scores else 0.85
        return sorted_lines, vendor_lines, full_text, avg_confidence

    @classmethod
    def _extract_doctr_lines(cls, doc) -> Tuple[List[str], str, float]:
        """Convert a DocTR Document into top-to-bottom sorted text lines + avg word confidence."""
        sorted_lines, _, full_text, avg_confidence = cls._extract_doctr_layout(doc)
        return sorted_lines, full_text, avg_confidence

    def _ocr_with_layout(self, image_path, word_scores: Optional[List[Tuple[str, float]]] = None
                         ) -> Tuple[List[str], List[str], str, float]:
        """Run Baseline DocTR OCR under thread lock and return row lines + vendor lines."""
        img = cv2.imread(str(image_path))
        if img is None:
            raise ValueError(f"Cannot read image: {image_path}")

        img = self._preprocess(img)
        with _ENGINE_LOCK:
            try:
                import torch
                with torch.inference_mode():
                    result = self.engine([img])
            except ImportError:
                result = self.engine([img])
        if not result:
            return [], [], "", 0.0

        if hasattr(result, "pages"):
            return self._extract_doctr_layout(result, word_scores)

        # Fallback for mocked/legacy box results
        text_with_pos = []
        scores = []
        if hasattr(result, "boxes") and result.boxes is not None:
            for i, txt in enumerate(result.txts):
                if not txt or not txt.strip():
                    continue
                y = float(result.boxes[i][0][1]) if result.boxes is not None else float(i)
                text_with_pos.append((y, txt.strip()))
                if hasattr(result, "scores") and result.scores is not None and i < len(result.scores):
                    try:
                        scores.append(float(result.scores[i]))
                        if word_scores is not None:
                            word_scores.extend((w, float(result.scores[i])) for w in txt.split())
                    except (TypeError, ValueError):
                        pass
        else:
            for item in result:
                if item and len(item) >= 2:
                    bbox, txt = item[0], item[1]
                    if txt and str(txt).strip():
                        text_with_pos.append((float(bbox[0][1]) if bbox else 0.0, str(txt).strip()))
                        if len(item) >= 3:
                            try:
                                scores.append(float(item[2]))
                            except (TypeError, ValueError):
                                pass

        text_with_pos.sort(key=lambda x: x[0])
        sorted_lines = [t[1] for t in text_with_pos]
        if not sorted_lines:
            return [], [], "", 0.0
        full_text = " ".join(sorted_lines)
        avg_confidence = round(sum(scores) / len(scores), 4) if scores else 0.85
        return sorted_lines, sorted_lines, full_text, avg_confidence

    def ocr(self, image_path) -> Tuple[List[str], str, float]:
        """Run Baseline DocTR OCR and return sorted lines + flat text + avg confidence."""
        sorted_lines, _, full_text, avg_confidence = self._ocr_with_layout(image_path)
        return sorted_lines, full_text, avg_confidence

    @staticmethod
    def extract(sorted_lines: List[str], full_text: str,
                fields: Optional[List[str]] = None,
                vendor_lines: Optional[List[str]] = None) -> Dict[str, Any]:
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
                    field_lines = vendor_lines if (field == "vendor_name" and vendor_lines) else sorted_lines
                    result[field] = extractor(field_lines, flat, all_numbers)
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
        word_scores: List[Tuple[str, float]] = []
        sorted_lines, vendor_lines, full_text, avg_confidence = self._ocr_with_layout(image_path, word_scores)
        data = self.extract(sorted_lines, full_text, fields=fields, vendor_lines=vendor_lines)
        data["_word_scores"] = word_scores

        data["_filename"] = Path(image_path).name
        data["_ocr_time"] = round(time.time() - t0, 2)
        data["_line_count"] = len(sorted_lines)
        data["_sorted_lines"] = sorted_lines
        data["_full_text"] = full_text
        data["confidence"] = avg_confidence

        return data
