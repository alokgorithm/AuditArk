"""Vendor extraction: prefer the document's heading, skip customer blocks and field lines."""

import pytest

from services.bill_extractor import BillEngine, ALL_FIELD_NAMES


def vendor(lines):
    return BillEngine.extract(lines, " ".join(lines), fields=ALL_FIELD_NAMES)["vendor_name"]


@pytest.mark.parametrize("lines, expected", [
    # SuperStore PDF layout: one-word CamelCase name on top, field lines below
    (["SuperStore", "INVOICE", "# 36258", "Date: Mar 06 2012", "Bill To: Ship To:",
      "Ship Mode: Second Class", "Aaron Bergman 98103, Seattle,", "Washington , United Balance Due: $50.10",
      "Subtotal: $48.71", "Shipping: $1.39", "Total: $50.10"], "Superstore"),
    # Customer block must not win even with a company suffix
    (["TAX INVOICE", "Sharma General Store", "Railway Road, Kurukshetra", "Bill To:",
      "Ravi Kumar Enterprises Pvt Ltd", "Invoice No: 55", "Total 1,200.00"], "Sharma General Store"),
    # Indian GST bill: GSTIN line first, business name second
    (["GSTIN: 33BGHPS5967E1Z2", "SRI SANGAM PRINTERS", "274, P.K.S.A. Arumugam Road, Sivakasi",
      "Tax Invoice", "Bill To: Saroon Raj T.", "Total 1180"], "SRI SANGAM PRINTERS"),
])
def test_vendor(lines, expected):
    assert vendor(lines) == expected


@pytest.mark.parametrize("lines, expected", [
    (["SAMPLE MEDICAL BILL RECEIPT", "Receipt Number: 1000034821",
      "Name of Medical Institution: ChildCare Hospital", "Practitioner Name: Dr. Doo Little"],
     "ChildCare Hospital"),
    # OCR merged the words — still recognised
    (["SAMPLEMEDICALBILLRECEIPT", "Nameofmedical Institution:Childcarehospital"], "Childcarehospital"),
    (["INVOICE", "Vendor Name: Blue Dart Logistics", "Total: 500.00"], "Blue Dart Logistics"),
])
def test_vendor_from_label(lines, expected):
    assert vendor(lines) == expected


def test_field_lines_with_digits_are_not_vendors():
    lines = ["SuperStore", "Discount (20%): $9.33", "Shipping: $68.30", "Total: $50.10"]
    assert vendor(lines) == "Superstore"


def test_field_label_without_value_is_not_vendor():
    """OCR often splits "Discount (10%):" from its amount."""
    lines = ["SuperStore", "INVOICE", "Discount (10%):", "Ship Mode:", "Total:", "$50.10"]
    assert vendor(lines) == "Superstore"


def invoice(lines):
    return BillEngine.extract(lines, " ".join(lines), fields=ALL_FIELD_NAMES)["invoice_number"]


@pytest.mark.parametrize("lines, expected", [
    # OCR puts the value one line above its label, with a full-width colon
    (["PARKASH BROTHERS", "：PB-B-11476", "Invoice No.", "Party Details:", "Dated", "：02-02-2026",
      "Bank Details : Account No.: 50200064571678, IFS Code: HDFC0000302"], "PB-B-11476"),
    (["Tax Invoice", "Invoice No.", "SHB/456/20", "Dated", "20-Dec-20"], "SHB/456/20"),
    (["INVOICE", "Invoice No: KT-2291", "Date: 14/02/2026"], "KT-2291"),
    (["SuperStore", "INVOICE", "# 36258", "Date: Mar 06 2012"], "36258"),
    # Only an account number and a vehicle number — no invoice number at all
    (["SHARMA STORE", "Vehicle No. HR07AB1234", "Account No.: 50200064571678"], None),
])
def test_invoice_number(lines, expected):
    assert invoice(lines) == expected


def test_email_is_not_the_vendor():
    # Real OCR order of a handwritten US invoice
    assert vendor(["Denise Bollinger", "bollinger1951@gmail.com", "Bill to:", "Geauga County Court of Common Pleas",
                   "INVOICE", "Probate/JuvenileDivision", "231Main St Ste200"]) == "Denise Bollinger"


def test_ocr_joined_words_are_split_but_brands_kept():
    assert vendor(["MAKE CHECKS PAYABLE TO:", "NewYorkMedical Group", "PO BOX 202"]) == "New York Medical Group"
