"""Benchmark AuditArk on the 1,000+ SuperStore PDF invoices.

The answer key is built automatically and independently of AuditArk's code: each
PDF's raw text (pdfium's own order, not AuditArk's line rebuild) is parsed with
rules specific to this one invoice template. A total is only accepted when two
separate places in the invoice agree (Balance Due and the last amount of the
totals block); PDFs where they disagree are left out of the key.

Pipelines:
  pdf_text   what AuditArk does for a digital PDF: read the text layer (no OCR)
  pdf_ocr    render the PDF and run RapidOCR, i.e. what happens with a scanned
             PDF or a photo of a printout (slow, so run on a fixed sample)

Usage:
  python pdf_benchmark.py --pdfs "D:/DATAset/1000+ PDF_Invoice_Folder/1000+ PDF_Invoice_Folder"
                          [--ocr-sample 150] [--report report_pdfs.md]
"""

import argparse
import json
import random
import re
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

import pypdfium2 as pdfium

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from services import pdf_service  # noqa: E402
from services.bill_extractor import BillEngine, ALL_FIELD_NAMES  # noqa: E402
from score import candidate_dates, parse_amount, norm_name  # noqa: E402

RE_MONEY = re.compile(r"\$([\d,]+\.\d{2})")
RE_DATE = re.compile(r"\b([A-Z][a-z]{2} \d{2} \d{4})\b")
RE_INVOICE = re.compile(r"#\s*(\d+)")


def truth_for(path: Path) -> dict | None:
    """Template-specific answer key from the raw text layer, or None if unsure."""
    pdf = pdfium.PdfDocument(str(path))
    try:
        raw = pdf[0].get_textpage().get_text_range()
    finally:
        pdf.close()
    head, sep, _ = raw.partition("Date:")
    block, sep2, _ = raw.partition("Subtotal:")
    if not sep or not sep2:
        return None
    head_money = RE_MONEY.findall(head)          # Balance Due is the only $ before "Date:"
    block_money = RE_MONEY.findall(block)        # totals block ends with the grand total
    date = RE_DATE.search(raw)
    inv = RE_INVOICE.search(raw)
    if len(head_money) != 1 or not block_money or not date or not inv:
        return None
    balance, total = float(head_money[0].replace(",", "")), float(block_money[-1].replace(",", ""))
    if abs(balance - total) > 0.005:
        return None
    return {
        "total": total,
        "date": datetime.strptime(date.group(1), "%b %d %Y").date().isoformat(),
        "invoice_no": inv.group(1),
        "vendor": "SuperStore",
    }


def score(truth: dict, got: dict) -> dict:
    total = parse_amount(got.get("grand_total"))
    return {
        "total": total is not None and abs(total - truth["total"]) <= 0.01,
        "date": truth["date"] in candidate_dates(got.get("date")),
        "invoice_no": re.sub(r"\D", "", str(got.get("invoice_number") or "")) == truth["invoice_no"],
        "vendor": norm_name(got.get("vendor_name")) == norm_name(truth["vendor"]),
    }


def run_text(path: Path) -> dict:
    pdf = pdf_service.open_pdf(path.read_bytes())
    try:
        lines = pdf_service.extract_lines(pdf)
    finally:
        pdf.close()
    return BillEngine.extract(lines, " ".join(lines), fields=ALL_FIELD_NAMES)


def run_ocr(path: Path, engine) -> dict:
    pdf = pdf_service.open_pdf(path.read_bytes())
    try:
        png = pdf_service.render_png(pdf)
    finally:
        pdf.close()
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        tmp.write(png)
    try:
        lines, text, _ = engine.ocr(tmp.name)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    return BillEngine.extract(lines, text, fields=ALL_FIELD_NAMES)


def summarise(name: str, rows: list[dict]) -> str:
    n = len(rows)
    fields = ["total", "date", "invoice_no", "vendor"]
    pct = lambda k: f"{sum(r['score'][k] for r in rows)}/{n} ({100 * sum(r['score'][k] for r in rows) / n:.1f}%)"
    all4 = sum(all(r["score"].values()) for r in rows)
    secs = sum(r["seconds"] for r in rows) / n
    return (f"| {name} | {n} | " + " | ".join(pct(k) for k in fields)
            + f" | {all4}/{n} ({100 * all4 / n:.1f}%) | {secs:.3f}s |")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdfs", required=True, type=Path)
    ap.add_argument("--ocr-sample", type=int, default=150, help="0 to skip the OCR pipeline")
    ap.add_argument("--report", type=Path, default=Path(__file__).parent / "report_pdfs.md")
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "results_pdf")
    args = ap.parse_args()

    files = sorted(args.pdfs.glob("*.pdf"))
    keyed, unkeyed, unreadable = [], [], []
    for f in files:
        try:
            t = truth_for(f)
        except pdfium.PdfiumError:
            unreadable.append(f.name)
            continue
        (keyed.append((f, t)) if t else unkeyed.append(f.name))
    print(f"{len(files)} PDFs: {len(keyed)} with answer key, {len(unkeyed)} ambiguous, {len(unreadable)} unreadable")

    results = {"pdf_text": [], "pdf_ocr": []}
    for f, t in keyed:
        start = time.perf_counter()
        got = run_text(f)
        results["pdf_text"].append({"file": f.name, "truth": t, "got": {k: got.get(k) for k in
                                    ("grand_total", "date", "invoice_number", "vendor_name")},
                                    "score": score(t, got), "seconds": time.perf_counter() - start})

    if args.ocr_sample:
        sample = random.Random(42).sample(keyed, min(args.ocr_sample, len(keyed)))
        engine = BillEngine()
        for i, (f, t) in enumerate(sample, 1):
            start = time.perf_counter()
            got = run_ocr(f, engine)
            results["pdf_ocr"].append({"file": f.name, "truth": t, "got": {k: got.get(k) for k in
                                       ("grand_total", "date", "invoice_number", "vendor_name")},
                                       "score": score(t, got), "seconds": time.perf_counter() - start})
            if i % 25 == 0:
                print(f"  OCR {i}/{len(sample)}")

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "pdf_results.json").write_text(json.dumps(results, indent=1), encoding="utf-8")

    lines = [
        "## SuperStore PDF invoices\n",
        f"{len(files)} PDFs; answer key built for {len(keyed)} "
        f"({len(unkeyed)} ambiguous, {len(unreadable)} unreadable — left out).\n",
        "| Pipeline | Receipts | Grand total | Date | Invoice no. | Vendor | All 4 right | Sec / receipt |",
        "|---|---|---|---|---|---|---|---|",
        summarise("PDF text layer (what AuditArk now does)", results["pdf_text"]),
    ]
    if results["pdf_ocr"]:
        lines.append(summarise(f"Rendered + RapidOCR (random sample of {len(results['pdf_ocr'])})",
                               results["pdf_ocr"]))
    for name, rows in results.items():
        misses = [r for r in rows if not r["score"]["total"]][:15]
        if misses:
            lines += [f"\n### {name}: first grand-total misses\n", "| File | True total | Got |", "|---|---|---|"]
            lines += [f"| {r['file']} | {r['truth']['total']} | {r['got']['grand_total']} |" for r in misses]
    if unreadable:
        lines += ["\nUnreadable: " + ", ".join(unreadable)]
    report = "\n".join(lines)
    sys.stdout.reconfigure(encoding="utf-8")
    print(report)
    args.report.write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
