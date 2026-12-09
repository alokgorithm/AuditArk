"""PDF invoice support — text-layer extraction and page rendering.

Uses pypdfium2 (Apache-2.0 / BSD-3), which is safe to ship in a proprietary
product (unlike PyMuPDF, which is AGPL).

Digital PDFs carry an exact text layer, so no OCR is needed: we rebuild the
visual reading order from character positions (labels and their values end up
on the same line, e.g. "Total: $50.10"). Scanned PDFs have no text layer; the
caller renders them to an image and runs normal OCR.
"""

import io
import re
import threading

import pypdfium2 as pdfium
from PIL import Image

MAX_PAGES = 5            # invoices are short; caps work on huge PDFs
RENDER_SCALE = 2.0       # 144 dpi — sharp enough for OCR and on-screen review
MIN_TEXT_CHARS = 20      # fewer alphanumerics than this = treat as scanned

# PDFium is not thread-safe, and FastAPI runs requests on a thread pool
# (several uploads or gallery thumbnails at once). Every use of pypdfium2 —
# open, read, render, close — must hold this lock, or the process can crash.
PDFIUM_LOCK = threading.RLock()

_RE_SPLIT_DECIMAL = re.compile(r"(\d)\s+([.,]\d)")
_RE_SPLIT_THOUSANDS = re.compile(r"(\d)\s*,\s+(\d{3})\b")


class PdfError(ValueError):
    """The file is not a readable PDF."""


def open_pdf(data: bytes) -> pdfium.PdfDocument:
    try:
        pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as e:
        raise PdfError(f"Not a readable PDF: {e}") from e
    if len(pdf) == 0:
        raise PdfError("PDF has no pages")
    return pdf


def _page_lines(page) -> list[str]:
    """Text lines of one page, in visual reading order (top-to-bottom, left-to-right)."""
    tp = page.get_textpage()
    words = []  # [left, bottom, right, top, text]
    cur = None
    try:
        for i in range(tp.count_chars()):
            ch = tp.get_text_range(i, 1)
            if not ch or ch.isspace():
                cur = None
                continue
            left, bottom, right, top = tp.get_charbox(i)
            h = max(top - bottom, 1.0)
            same_word = (
                cur is not None
                and -h * 0.5 <= left - cur[2] <= h * 1.0
                and not (top < cur[1] or bottom > cur[3] + h)
            )
            if same_word:
                cur[1] = min(cur[1], bottom)
                cur[2] = max(cur[2], right)
                cur[3] = max(cur[3], top)
                cur[4] += ch
            else:
                cur = [left, bottom, right, top, ch]
                words.append(cur)
    finally:
        tp.close()

    # Words whose vertical centre falls inside an existing line's band join that line.
    lines = []  # [bottom, top, [words]]
    for w in sorted(words, key=lambda w: -w[3]):
        mid = (w[1] + w[3]) / 2
        for ln in lines:
            if ln[0] - 1 <= mid <= ln[1] + 1:
                ln[2].append(w)
                ln[0] = min(ln[0], w[1])
                ln[1] = max(ln[1], w[3])
                break
        else:
            lines.append([w[1], w[3], [w]])
    lines.sort(key=lambda ln: -ln[1])

    out = []
    for ln in lines:
        text = " ".join(w[4] for w in sorted(ln[2], key=lambda w: w[0]))
        text = _RE_SPLIT_THOUSANDS.sub(r"\1,\2", _RE_SPLIT_DECIMAL.sub(r"\1\2", text))
        out.append(text)
    return out


def extract_lines(pdf: pdfium.PdfDocument, max_pages: int = MAX_PAGES) -> list[str]:
    lines = []
    for i in range(min(len(pdf), max_pages)):
        page = pdf[i]
        try:
            lines.extend(_page_lines(page))
        finally:
            page.close()
    return lines


def has_text_layer(lines: list[str]) -> bool:
    return sum(c.isalnum() for line in lines for c in line) >= MIN_TEXT_CHARS


def render_png(pdf: pdfium.PdfDocument, max_pages: int = MAX_PAGES,
               scale: float = RENDER_SCALE) -> bytes:
    """Render the first pages stacked vertically into one PNG (one receipt = one image)."""
    pages = []
    for i in range(min(len(pdf), max_pages)):
        page = pdf[i]
        try:
            bitmap = page.render(scale=scale)
            try:
                pages.append(bitmap.to_pil().convert("RGB"))
            finally:
                bitmap.close()
        finally:
            page.close()
    width = max(p.width for p in pages)
    sheet = Image.new("RGB", (width, sum(p.height for p in pages)), "white")
    y = 0
    for p in pages:
        sheet.paste(p, (0, y))
        y += p.height
    buf = io.BytesIO()
    sheet.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
