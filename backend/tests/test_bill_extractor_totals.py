"""Grand-total extraction must not pick up SUBTOTAL or tax totals."""

import pytest

from services.bill_extractor import BillEngine, ALL_FIELD_NAMES

# extract() is pure text processing; skip __init__, which loads the OCR model.
engine = BillEngine.__new__(BillEngine)


def grand_total(text: str):
    return engine.extract(text.split("  "), text, fields=ALL_FIELD_NAMES)["grand_total"]


@pytest.mark.parametrize("text, expected", [
    # Template where TOTAL follows SUBTOTAL and TAX
    ("SUBTOTAL  $2,940.00  TAX  $249.90  TOTAL  $3,189.90", 3189.90),
    ("SUBTOTAL €688.00  VAT €158.24  Total €846.24", 846.24),
    ("Subtotal R5,000.00  VAT (15%) R750.00  Total to Pay R5,750.00", 5750.00),
    # Only SUBTOTAL is labelled; the real total is unlabelled and largest
    ("SUBTOTAL  2,400.00  TAX  120.00  FREIGHT  $2,520.00  PAY THIS AMOUNT", 2520.00),
    # Indian GST bill: Grand Total wins over the HSN summary "Total" row
    ("Grand Total ₹  3,900.00  HSN/SAC Total  3,536.80  181.60  181.60  363.20", 3900.00),
    ("Sub Total  1000  CGST 6%  60  SGST 6%  60  Total  1180", 1180.00),
    # "Total Tax" is not the grand total
    ("Total Tax Amount 630.00  Total  4,130.00", 4130.00),
])
def test_grand_total(text, expected):
    assert grand_total(text) == expected


def tax(text: str):
    return engine.extract(text.split("  "), text, fields=ALL_FIELD_NAMES)["total_tax"]


@pytest.mark.parametrize("text, expected", [
    # No tax at all: the gap between total and subtotal is shipping minus discount
    ("Subtotal: $511.62  Discount (10%): $51.16  Shipping: $112.20  Total: $572.66", 0.0),
    # No tax line, no extras: the gap is tax (common on Indian bills)
    ("Sub Total 1000  Total 1180", 180.0),
    # Labelled tax always wins
    ("Subtotal 100.00  Tax 18.00  Total 118.00", 18.0),
])
def test_total_tax(text, expected):
    assert tax(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("Subtotal: $511.62  Discount (10%): $51.16  Shipping: $112.20  Total: $572.66", 51.16),
    ("Subtotal: $2,257.54  Discount (0.2%): $4.52  Total: $2,384.15", 4.52),
    ("Sub Total 1000  Discount 50  Total 950", 50.0),
])
def test_discount_with_percentage_label(text, expected):
    assert engine.extract(text.split("  "), text, fields=ALL_FIELD_NAMES)["discount"] == expected


def test_implausible_tax_is_ignored():
    # OCR read a whole HSN tax table as one number; it can't be tax on a 9,770 bill
    text = "Grand Total 9,770.00  Total Tax 40590205.00  Sub Total 9604.28"
    assert tax(text) == 165.72


def test_hsn_table_heading_is_not_the_tax():
    # Real OCR of a Parkash Brothers GST bill. "Total Tax" is a column heading there, and the
    # first number under it is a row's taxable amount (900.00). The real tax (363.20) is printed
    # in the table's Total row and is what makes Taxable + Tax = Grand Total.
    import json
    from pathlib import Path
    lines = json.loads((Path(__file__).parent / "data" / "ocr_parkash_pb_b_11699.json").read_text(encoding="utf-8"))["lines"]
    r = engine.extract(lines, " ".join(lines), fields=ALL_FIELD_NAMES)
    assert (r["grand_total"], r["sub_total"], r["total_tax"]) == (3900.0, 3536.8, 363.2)


def test_rate_is_not_the_tax_amount():
    # "Tax 8%" — the 8 is the rate; 72.80 is printed and makes 910 + 72.80 = 982.80
    text = "Subtotal 910.00  Tax 8%  72.80  Total 982.80"
    assert tax(text) == 72.8


def test_labelled_tax_kept_when_difference_is_not_printed():
    # 1,200 - 1,000 = 200 appears nowhere on the bill, so the labelled 150 stays
    text = "Sub Total 1,000.00  Total Tax 150.00  Grand Total 1,200.00"
    assert tax(text) == 150.0
