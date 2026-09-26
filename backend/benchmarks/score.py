"""Score OCR pipeline results against the hand-labelled ground truth.

Usage:
  python score.py --results results --truth ground_truth_images.json --report report.md

Rules (identical for every pipeline):
  total   correct if within 0.01 of the true grand total (or an accepted alternative)
  date    correct if the extracted text, read as day-first OR month-first, gives the true
          date (AuditArk and rapidH both output raw date text, so both readings are allowed)
  vendor  correct if fuzzy match >= 85 (rapidfuzz partial_ratio) with an accepted name;
          receipts showing only a template placeholder are not scored for vendor
"""

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

from rapidfuzz import fuzz

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

PIPELINE_LABELS = {
    "rapid_auditark": "A. AuditArk today (RapidOCR + AuditArk rules)",
    "doctr_rapidh": "B. rapidH.py (Doctr + rapidH rules)",
    "doctr_auditark": "C. Hybrid (Doctr + AuditArk rules)",
    "rapid_auditark_fixed": "A2. AuditArk + total fix (RapidOCR + fixed rules)",
    "doctr_auditark_fixed": "C2. Hybrid + total fix (Doctr + fixed rules)",
    "rapid_auditark_vendorfix": "A3. AuditArk + total & vendor fixes (RapidOCR)",
}
CATEGORY_LABELS = {
    "phone": "Phone photos of printed Indian bills",
    "template": "Clean digital invoice templates",
    "other_print": "Other clean printed documents",
    "handwritten": "Handwritten",
}


def parse_amount(value) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace(",", "").replace("₹", "").replace("$", "").strip())
    except ValueError:
        return None


def _year(y: str) -> int:
    n = int(y)
    return n + 2000 if n < 100 else n


def candidate_dates(text) -> set[str]:
    """All ISO dates the text could mean (day-first and month-first readings)."""
    if not text:
        return set()
    s = str(text).strip().lower()
    out = set()

    def add(y, m, d):
        try:
            out.add(date(y, m, d).isoformat())
        except ValueError:
            pass

    m = re.search(r"(\d{4})\s*[-/.]\s*(\d{1,2})\s*[-/.]\s*(\d{1,2})", s)
    if m:
        add(int(m[1]), int(m[2]), int(m[3]))
        return out
    m = re.search(r"(\d{1,2})\s*[-/.]\s*(\d{1,2})\s*[-/.]\s*(\d{2,4})", s)
    if m:
        a, b, y = int(m[1]), int(m[2]), _year(m[3])
        add(y, b, a)  # day-first
        add(y, a, b)  # month-first
    m = re.search(r"(\d{1,2})\s*[-/. ]\s*([a-z]{3})[a-z]*\.?\s*[-/., ]\s*(\d{2,4})", s)
    if m and m[2] in MONTHS:
        add(_year(m[3]), MONTHS[m[2]], int(m[1]))
    m = re.search(r"([a-z]{3})[a-z]*\.?\s*[-/. ]\s*(\d{1,2}),?\s*[-/. ]?\s*(\d{4})", s)
    if m and m[1] in MONTHS:
        add(int(m[3]), MONTHS[m[1]], int(m[2]))
    return out


def norm_name(s) -> str:
    return re.sub(r"[^A-Z0-9 ]", "", str(s or "").upper()).strip()


def score_one(truth: dict, pred: dict) -> dict:
    res = {}
    if truth.get("total") is not None:
        got = parse_amount(pred.get("total"))
        accepted = [truth["total"], *truth.get("total_alt", [])]
        res["total"] = got is not None and any(abs(got - t) <= 0.01 for t in accepted)
    if truth.get("date"):
        accepted = {truth["date"], *truth.get("date_alt", [])}
        res["date"] = bool(candidate_dates(pred.get("date")) & accepted)
    if truth.get("invoice_no"):
        norm = lambda v: re.sub(r"[^A-Z0-9]", "", str(v or "").upper())
        res["invoice_no"] = bool(norm(pred.get("invoice_no"))) and norm(pred.get("invoice_no")) == norm(truth["invoice_no"])
    if truth.get("vendor"):
        got = norm_name(pred.get("vendor"))
        res["vendor"] = len(got) >= 3 and any(
            fuzz.partial_ratio(got, norm_name(v)) >= 85 and len(got) >= 0.5 * len(norm_name(v))
            or fuzz.ratio(got, norm_name(v)) >= 85
            for v in truth["vendor"])
    return res


def pct(ok: int, n: int) -> str:
    return f"{ok}/{n} ({100 * ok / n:.0f}%)" if n else "–"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=Path(__file__).parent / "results", type=Path)
    ap.add_argument("--truth", default=Path(__file__).parent / "ground_truth_images.json", type=Path)
    ap.add_argument("--report", default=None, type=Path)
    args = ap.parse_args()

    truth = json.loads(args.truth.read_text(encoding="utf-8"))["receipts"]
    runs = {}
    known = [n for n in PIPELINE_LABELS if (args.results / f"{n}.json").exists()]
    extra = sorted(p.stem for p in args.results.glob("*.json") if p.stem not in PIPELINE_LABELS)
    for name in known + extra:
        PIPELINE_LABELS.setdefault(name, name)
        runs[name] = json.loads((args.results / f"{name}.json").read_text(encoding="utf-8"))

    scored = {name: {f: score_one(truth[f], run["results"].get(f, {})) for f in truth}
              for name, run in runs.items()}

    lines = []
    w = lines.append

    w("## Overall accuracy\n")
    w("| Pipeline | Grand total | Date | Vendor | Invoice no. | All 3 fields right* | Avg sec / receipt | Model load |")
    w("|---|---|---|---|---|---|---|---|")
    for name, run in runs.items():
        s = scored[name]
        cells = []
        for field in ("total", "date", "vendor", "invoice_no"):
            vals = [r[field] for r in s.values() if field in r]
            cells.append(pct(sum(vals), len(vals)))
        full = [all(r[k] for k in ("total", "date", "vendor")) for r in s.values()
                if all(k in r for k in ("total", "date", "vendor"))]
        secs = [r.get("seconds", 0) for r in run["results"].values()]
        w(f"| {PIPELINE_LABELS[name]} | {' | '.join(cells)} | {pct(sum(full), len(full))} | "
          f"{sum(secs) / len(secs):.2f}s | {run['load_seconds']}s |")
    w("\n*Only receipts where all three fields are labelled.\n")

    w("## Grand-total accuracy by receipt type\n")
    w("| Receipt type | " + " | ".join(PIPELINE_LABELS[n].split(" (")[0] for n in runs) + " |")
    w("|---|" + "---|" * len(runs))
    for cat, label in CATEGORY_LABELS.items():
        files = [f for f, t in truth.items() if t["cat"] == cat]
        if not files:
            continue
        row = []
        for name in runs:
            vals = [scored[name][f]["total"] for f in files if "total" in scored[name][f]]
            row.append(pct(sum(vals), len(vals)))
        w(f"| {label} ({len(files)}) | " + " | ".join(row) + " |")
    w("")

    w("## Speed by receipt type (avg seconds per receipt)\n")
    w("| Receipt type | " + " | ".join(PIPELINE_LABELS[n].split(" (")[0] for n in runs) + " |")
    w("|---|" + "---|" * len(runs))
    for cat, label in CATEGORY_LABELS.items():
        files = [f for f, t in truth.items() if t["cat"] == cat]
        if not files:
            continue
        row = []
        for name, run in runs.items():
            secs = [run["results"].get(f, {}).get("seconds", 0) for f in files]
            row.append(f"{sum(secs) / len(secs):.2f}s")
        w(f"| {label} | " + " | ".join(row) + " |")
    w("")

    w("## Per-receipt results (✓ right, ✗ wrong, – not scored)\n")
    w("| Receipt | Type | True total | " + " | ".join(
        f"{PIPELINE_LABELS[n].split('.')[0]} total / date / vendor" for n in runs) + " |")
    w("|---|---|---|" + "---|" * len(runs))
    mark = {True: "✓", False: "✗", None: "–"}
    for f, t in truth.items():
        cells = []
        for name, run in runs.items():
            r = scored[name][f]
            got = run["results"].get(f, {}).get("total")
            cells.append(f"{got} {mark[r.get('total')]} / {mark[r.get('date')]} / {mark[r.get('vendor')]}")
        w(f"| {f} | {t['cat']} | {t['total']} | " + " | ".join(cells) + " |")

    report = "\n".join(lines)
    sys.stdout.reconfigure(encoding="utf-8")
    print(report)
    if args.report:
        args.report.write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
