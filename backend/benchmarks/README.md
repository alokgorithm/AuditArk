# OCR benchmark

Measures how often AuditArk extracts the right **grand total, date and vendor**, using receipts
whose correct answers were checked by hand.

| File | What it is |
|---|---|
| `ground_truth_images.json` | Answers for `D:/DATAset/images` (46 receipts: 22 phone photos of Indian GST bills, 15 invoice templates, 7 other printed, 2 handwritten) |
| `ground_truth_handwritten.json` | Answers for `D:/DATAset/handwritten` (26 receipts with handwritten values) |
| `pdf_benchmark.py` | Builds an answer key automatically for the 1,007 SuperStore PDF invoices and scores AuditArk on them |
| `run_ocr.py` | Runs one pipeline over a folder and saves what it extracted to `results*/` |
| `run_all.sh` | Runs every pipeline **one at a time** (parallel runs distort timings) |
| `score.py` | Compares results with the answers and prints/writes a report |
| `report_images.md`, `report_handwritten.md`, `report_pdfs.md` | Latest full reports |

## Run it

```bash
bash backend/benchmarks/run_all.sh            # SKIP_DOCTR=1 to run RapidOCR only
cd backend/benchmarks
../../.venv/Scripts/python.exe score.py --results results    --truth ground_truth_images.json      --report report_images.md
../../.venv/Scripts/python.exe score.py --results results_hw --truth ground_truth_handwritten.json --report report_handwritten.md
```

PDF invoices (text layer on all, plus render + OCR on a fixed random sample):

```bash
cd backend/benchmarks
../../.venv/Scripts/python.exe pdf_benchmark.py --pdfs "D:/DATAset/1000+ PDF_Invoice_Folder/1000+ PDF_Invoice_Folder" --ocr-sample 150
```

The Doctr pipeline needs the `D:/DATAset` venv (python-doctr + torch) and `D:/DATAset/rapidH.py`.

## Results (26 Sep 2026, CPU, same machine, pipelines run one at a time)

**Printed receipts** (`images`, 46 receipts)

| Pipeline | Grand total | Date | Vendor | Sec / receipt |
|---|---|---|---|---|
| A. AuditArk before fix (RapidOCR) | 69% | 86% | 90% | 3.5 |
| B. rapidH.py (Doctr + its own rules) | 69% | 76% | 87% | 3.3 |
| C. Doctr + AuditArk rules | 71% | 88% | 87% | 3.3 |
| **A2. AuditArk after total fix (RapidOCR)** | **80%** | 86% | 90% | 3.3 |
| C2. Doctr + fixed AuditArk rules | 78% | 88% | 87% | 3.2 |
| **A3. + vendor fixes (current code)** | **80%** | 86% | 90% | 3.1 |

Phone photos of Parkash Brothers GST bills: every pipeline gets 20/22 totals (91%).

**Bill / invoice numbers** (added later; 39 receipts in `images` have a readable number): 33% before
the invoice-number fix, **90% after** (all 22 Parkash Brothers bills now correct; 0 regressions;
PDF set unchanged at 99.9%). The cause was OCR placing ":PB-B-11476" on the line *above* "Invoice No.",
and a last-resort rule accepting numbers after "Account No." (the bank account was printed as the bill number).

**Handwritten receipts** (`handwritten`, 26 receipts)

| Pipeline | Grand total | Date | Vendor | Sec / receipt |
|---|---|---|---|---|
| A2. AuditArk (RapidOCR) | 16% | 5% | 42% | 2.0 |
| B. rapidH.py (Doctr) | 20% | 5% | 63% | 2.1 |
| C2. Doctr + AuditArk rules | 20% | 5% | 37% | 2.1 |
| **A3. + vendor fixes (current code)** | 16% | 5% | **58%** | 2.0 |

**PDF invoices** (`1000+ PDF_Invoice_Folder`: 1,007 PDFs; 992 with an automatic answer key, 15 blank
templates left out). The key is built from each PDF's raw text with template-specific rules, and a total
is only accepted when "Balance Due" and the totals block agree — independent of AuditArk's own parsing.

| Pipeline | Grand total | Date | Invoice no. | Vendor | Sec / PDF |
|---|---|---|---|---|---|
| Text layer (what AuditArk does for digital PDFs) | 100% | 100% | 99.9% | 92.0% (was 0% before the vendor fixes) | 0.005 |
| Rendered + RapidOCR (150 random; stands in for scanned PDFs) | 100% | 100% | 100% | 88.7% (was 48.7%) | 1.4 |

## What this shows

1. **The OCR engine is not the bottleneck; the extraction rules are.** Swapping RapidOCR for Doctr
   changed printed-receipt totals by 1–2 receipts either way. One rules fix (`Total` was matching
   inside `SUBTOTAL`) moved totals from 69% to 80% with no regressions.
2. **Handwriting is unsolved by either engine** (16–20% of totals). Doctr reads some handwritten
   digits that RapidOCR misses (8,300, 61,250, 5,895) but often drops decimal points
   (2316.77 → 2316.00, 1494.15 → 14941). Neither is good enough to trust without review.
3. **Speed is the same** (~2–3.5 s per receipt on CPU for both).
4. **Doctr costs ~540 MB extra** (PyTorch) vs ~70 MB for RapidOCR + ONNX Runtime, which roughly
   doubles the installer.
5. **Digital PDFs are solved**: reading the text layer is exact and ~300× faster than OCR. Remaining
   vendor misses are address / product-category lines winning over the one-word "SuperStore" heading.
6. AuditArk's `extract_vendor` also hard-codes five vendors that appear in the `images` set (Parkash
   Brothers, Surabhi, ICSI, Cosco, Taco Bell), so its 90% vendor score there is optimistic too.
7. `rapidH.py` hard-codes `PARKASH BROTHERS` as a known vendor and was tuned on these same images,
   so its vendor score on this set is optimistic.

Caveats: small sets (46 + 26), labelled by one person; handwritten receipts are mostly non-Indian.
Add more real customer receipts (with permission) to make the numbers more reliable.

**Tax / sub total** (added 27 Sep 2026; `cache_ocr_lines.py` + `check_amounts.py` re-run the rules on cached OCR text).
On GST bills "Total Tax" is a column heading of the HSN table, so the tax read was the first row's taxable
amount (e.g. 900.00 instead of 363.20). Now, when sub total + tax ≠ grand total, the difference is used if that
number is printed on the bill. Receipts whose sub total + tax = grand total: **20/45 → 30/45**; all 10 changed
values are corrections (checked on the bills), and the 992 PDF invoices are unchanged.
