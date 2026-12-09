"""Turn whatever date text OCR read into YYYY-MM-DD.

One reader for every path (staging scan, background queue, repair of old
rows), so a bill reads the same way wherever it came in.

Numeric dates are the hard part: 12/29/2023 can only be month-first, 29/12/2023
only day-first, but 08/09/2024 could be either. For those, day-first is the
default (India), and month-first is used when the bill is in US dollars.
"""

import re
from datetime import date, datetime

_MONTH_FORMATS = (
    "%d %b %Y", "%d %B %Y", "%d %b %y", "%d %B %y",
    "%b %d %Y", "%B %d %Y", "%b %d %y", "%B %d %y",
    "%d%b%Y", "%d%B%Y",
)
_ISO = re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$")
_NUMERIC = re.compile(r"(?<!\d)(\d{1,4})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{2,4})(?!\d)")
MONTH_FIRST_CURRENCIES = {"USD"}


def _year(y: str) -> int:
    n = int(y)
    return n + 2000 if len(y) <= 2 else n


def _ok(d: date) -> str:
    return d.strftime("%Y-%m-%d") if 1990 <= d.year <= 2100 else ""


def _numeric(a: str, b: str, y: str, month_first: bool) -> str:
    if len(a) == 4:  # YYYY-MM-DD written with other separators
        try:
            return _ok(date(int(a), int(b), int(y)))
        except ValueError:
            return ""
    x, z, year = int(a), int(b), _year(y)
    if x > 12 and z <= 12:
        order = [(z, x)]                        # day first: 29/12
    elif z > 12 and x <= 12:
        order = [(x, z)]                        # month first: 12/29
    else:
        order = [(x, z), (z, x)] if month_first else [(z, x), (x, z)]
    for month, day in order:
        try:
            return _ok(date(year, month, day))
        except ValueError:
            continue
    return ""


def normalize_date(raw, month_first: bool = False) -> str:
    """YYYY-MM-DD, or "" when the text isn't a date we can be sure of."""
    if raw is None:
        return ""
    text = str(raw).strip()
    if not text:
        return ""
    # OCR noise: "October: 21, 2015", commas, ordinals ("21st"), runs of spaces.
    text = re.sub(r"([A-Za-z]+):\s*(\d)", r"\1 \2", text)
    text = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", text, flags=re.I)
    text = " ".join(text.replace(",", " ").split())

    m = _ISO.match(text)
    if m:
        try:
            return _ok(date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
        except ValueError:
            return ""

    # "21-Dec-20", "16-Mar-2024", "Dec 21 2020", "21 December 2020"
    spaced = re.sub(r"[-/.]", " ", text)
    for fmt in _MONTH_FORMATS:
        try:
            return _ok(datetime.strptime(spaced, fmt).date())
        except ValueError:
            continue

    # Numeric, possibly inside noisy text: "Invoice Date: 12/29/2023 Due ..."
    m = _NUMERIC.search(text)
    if m:
        return _numeric(m.group(1), m.group(2), m.group(3), month_first)

    # A month name somewhere in longer text: "Date 21 Dec 2020 Page 1"
    m = re.search(r"\d{1,2}\s+[A-Za-z]{3,9}\s+\d{2,4}|[A-Za-z]{3,9}\s+\d{1,2}\s+\d{4}", spaced)
    if m and m.group(0) != spaced:
        return normalize_date(m.group(0), month_first)
    return ""


def month_first_for(currency) -> bool:
    return str(currency or "").upper() in MONTH_FIRST_CURRENCIES
