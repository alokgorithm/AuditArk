## Overall accuracy

| Pipeline | Grand total | Date | Vendor | All 3 fields right* | Avg sec / receipt | Model load |
|---|---|---|---|---|---|---|
| A. AuditArk today (RapidOCR + AuditArk rules) | 4/25 (16%) | 1/20 (5%) | 8/19 (42%) | 1/15 (7%) | 2.09s | 2.19s |
| B. rapidH.py (Doctr + rapidH rules) | 5/25 (20%) | 1/20 (5%) | 12/19 (63%) | 1/15 (7%) | 2.08s | 2.75s |
| C. Hybrid (Doctr + AuditArk rules) | 5/25 (20%) | 1/20 (5%) | 7/19 (37%) | 0/15 (0%) | 2.08s | 2.75s |
| A2. AuditArk + total fix (RapidOCR + fixed rules) | 4/25 (16%) | 1/20 (5%) | 8/19 (42%) | 1/15 (7%) | 2.03s | 2.12s |
| C2. Hybrid + total fix (Doctr + fixed rules) | 5/25 (20%) | 1/20 (5%) | 7/19 (37%) | 0/15 (0%) | 2.09s | 2.77s |
| A3. AuditArk + total & vendor fixes (RapidOCR) | 4/25 (16%) | 1/20 (5%) | 11/19 (58%) | 1/15 (7%) | 1.97s | 2.09s |

*Only receipts where all three fields are labelled.

## Grand-total accuracy by receipt type

| Receipt type | A. AuditArk today | B. rapidH.py | C. Hybrid | A2. AuditArk + total fix | C2. Hybrid + total fix | A3. AuditArk + total & vendor fixes |
|---|---|---|---|---|---|---|
| Handwritten (26) | 4/25 (16%) | 5/25 (20%) | 5/25 (20%) | 4/25 (16%) | 5/25 (20%) | 4/25 (16%) |

## Speed by receipt type (avg seconds per receipt)

| Receipt type | A. AuditArk today | B. rapidH.py | C. Hybrid | A2. AuditArk + total fix | C2. Hybrid + total fix | A3. AuditArk + total & vendor fixes |
|---|---|---|---|---|---|---|
| Handwritten | 2.09s | 2.08s | 2.08s | 2.03s | 2.09s | 1.97s |

## Per-receipt results (✓ right, ✗ wrong, – not scored)

| Receipt | Type | True total | A total / date / vendor | B total / date / vendor | C total / date / vendor | A2 total / date / vendor | C2 total / date / vendor | A3 total / date / vendor |
|---|---|---|---|---|---|---|---|---|
| 1715964072.webp | handwritten | 120.0 | None ✗ / ✗ / – | 120.00 ✓ / ✗ / – | 120.0 ✓ / ✗ / – | None ✗ / ✗ / – | 120.0 ✓ / ✗ / – | None ✗ / ✗ / – |
| Expenses-Bill-Scan-Copy0007.webp | handwritten | 1800.0 | None ✗ / – / ✗ | None ✗ / – / ✗ | None ✗ / – / ✗ | None ✗ / – / ✗ | None ✗ / – / ✗ | None ✗ / – / ✗ |
| H1.png | handwritten | 945.0 | None ✗ / ✗ / ✗ | None ✗ / ✗ / ✗ | None ✗ / ✗ / ✗ | None ✗ / ✗ / ✗ | None ✗ / ✗ / ✗ | None ✗ / ✗ / ✗ |
| H10.jpg | handwritten | 500.0 | 860958.0 ✗ / ✗ / ✗ | None ✗ / ✗ / ✗ | None ✗ / ✗ / ✗ | 860958.0 ✗ / ✗ / ✗ | None ✗ / ✗ / ✗ | 860958.0 ✗ / ✗ / ✗ |
| H11.png | handwritten | 268.13 | 268.13 ✓ / ✓ / ✓ | 268.13 ✓ / ✓ / ✓ | 268.13 ✓ / ✓ / ✗ | 268.13 ✓ / ✓ / ✓ | 268.13 ✓ / ✓ / ✗ | 268.13 ✓ / ✓ / ✓ |
| H15.jpg | handwritten | None | 13.97 – / ✗ / – | 13.97 – / ✗ / – | 13.97 – / ✗ / – | 13.97 – / ✗ / – | 13.97 – / ✗ / – | 13.97 – / ✗ / – |
| H17.png | handwritten | 227.5 | 207.5 ✗ / ✗ / ✗ | 6.00 ✗ / ✗ / ✓ | 6.0 ✗ / ✗ / ✗ | 207.5 ✗ / ✗ / ✗ | 207.5 ✗ / ✗ / ✗ | 207.5 ✗ / ✗ / ✗ |
| H2.png | handwritten | 28.86 | None ✗ / – / ✓ | None ✗ / – / ✗ | None ✗ / – / ✓ | None ✗ / – / ✓ | None ✗ / – / ✓ | None ✗ / – / ✓ |
| H22.jpg | handwritten | 1180.0 | 1180.0 ✓ / ✗ / ✓ | 11.00 ✗ / ✗ / ✓ | 11.0 ✗ / ✗ / ✗ | 1180.0 ✓ / ✗ / ✓ | 11.0 ✗ / ✗ / ✗ | 1180.0 ✓ / ✗ / ✓ |
| H23.jpeg | handwritten | 8300.0 | 25.3 ✗ / ✗ / ✗ | 8300.00 ✓ / ✗ / ✓ | 8300.0 ✓ / ✗ / ✗ | 25.3 ✗ / ✗ / ✗ | 8300.0 ✓ / ✗ / ✗ | 25.3 ✗ / ✗ / ✓ |
| H25.jpg | handwritten | 42999.0 | 5.0 ✗ / ✗ / ✓ | 4299.00 ✗ / ✗ / ✗ | 4299.0 ✗ / ✗ / ✓ | 5.0 ✗ / ✗ / ✓ | 4299.0 ✗ / ✗ / ✓ | 5.0 ✗ / ✗ / ✓ |
| H26.jpg | handwritten | 13.34 | None ✗ / ✗ / ✗ | 2.75 ✗ / ✗ / ✓ | 2.75 ✗ / ✗ / ✗ | None ✗ / ✗ / ✗ | 2.75 ✗ / ✗ / ✗ | None ✗ / ✗ / ✗ |
| H27.png | handwritten | 13.73 | None ✗ / ✗ / ✓ | None ✗ / ✗ / ✓ | None ✗ / ✗ / ✓ | None ✗ / ✗ / ✓ | None ✗ / ✗ / ✓ | None ✗ / ✗ / ✓ |
| H3.jpg | handwritten | 2316.77 | None ✗ / ✗ / ✗ | 2316.00 ✗ / ✗ / ✓ | 2316.0 ✗ / ✗ / ✗ | None ✗ / ✗ / ✗ | 2316.0 ✗ / ✗ / ✗ | None ✗ / ✗ / ✗ |
| H4.jpg | handwritten | 5895.0 | 5895.0 ✓ / ✗ / ✗ | 5895.00 ✓ / ✗ / ✓ | 5895.0 ✓ / ✗ / ✓ | 5895.0 ✓ / ✗ / ✗ | 5895.0 ✓ / ✗ / ✓ | 5895.0 ✓ / ✗ / ✓ |
| H5.jpg | handwritten | 135.25 | 13.0 ✗ / ✗ / ✓ | None ✗ / ✗ / ✓ | None ✗ / ✗ / ✓ | None ✗ / ✗ / ✓ | None ✗ / ✗ / ✓ | None ✗ / ✗ / ✓ |
| H7.jpg | handwritten | 228.5 | 160.0 ✗ / – / ✗ | 8.00 ✗ / – / ✓ | 8.0 ✗ / – / ✗ | 160.0 ✗ / – / ✗ | 8.0 ✗ / – / ✗ | 160.0 ✗ / – / ✗ |
| H8.jpg | handwritten | 61250.0 | 45000.0 ✗ / ✗ / ✗ | 61250.00 ✓ / ✗ / ✓ | 61250.0 ✓ / ✗ / ✗ | 45000.0 ✗ / ✗ / ✗ | 61250.0 ✓ / ✗ / ✗ | 45000.0 ✗ / ✗ / ✗ |
| H9.jpg | handwritten | 146.0 | None ✗ / – / ✗ | None ✗ / – / ✗ | None ✗ / – / ✗ | None ✗ / – / ✗ | None ✗ / – / ✗ | None ✗ / – / ✓ |
| OIP (1).webp | handwritten | 80.0 | 1.03 ✗ / ✗ / – | None ✗ / ✗ / – | 7.99 ✗ / ✗ / – | 1.03 ✗ / ✗ / – | 7.99 ✗ / ✗ / – | 1.03 ✗ / ✗ / – |
| OIP.webp | handwritten | 135.25 | None ✗ / ✗ / ✓ | None ✗ / ✗ / ✓ | None ✗ / ✗ / ✓ | None ✗ / ✗ / ✓ | None ✗ / ✗ / ✓ | None ✗ / ✗ / ✓ |
| Screenshot 2025-11-22 144943.png | handwritten | 1494.15 | None ✗ / ✗ / ✓ | 14941.00 ✗ / ✗ / ✗ | 14941.0 ✗ / ✗ / ✓ | None ✗ / ✗ / ✓ | 14941.0 ✗ / ✗ / ✓ | None ✗ / ✗ / ✓ |
| Screenshot 2025-11-22 144958.png | handwritten | 465.72 | 465.72 ✓ / ✗ / – | 441.80 ✗ / ✗ / – | 441.8 ✗ / ✗ / – | 465.72 ✓ / ✗ / – | 441.8 ✗ / ✗ / – | 465.72 ✓ / ✗ / – |
| Screenshot 2025-11-22 145144.png | handwritten | 13750.0 | 13450.0 ✗ / – / – | None ✗ / – / – | None ✗ / – / – | 13450.0 ✗ / – / – | None ✗ / – / – | 13450.0 ✗ / – / – |
| Screenshot 2025-11-22 145224.png | handwritten | 671.39 | None ✗ / ✗ / – | 671.00 ✗ / ✗ / – | 671.0 ✗ / ✗ / – | None ✗ / ✗ / – | 671.0 ✗ / ✗ / – | None ✗ / ✗ / – |
| h20.jpg | handwritten | 8200.0 | 8.0 ✗ / – / – | None ✗ / – / – | None ✗ / – / – | 8.0 ✗ / – / – | None ✗ / – / – | 8.0 ✗ / – / – |