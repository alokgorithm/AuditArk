"""Accounting exports: Tally Prime/ERP 9 XML vouchers and a GST purchase register CSV.

Tally: one Purchase voucher per receipt.
    Cr  <vendor>                       grand total   (party ledger, bill-wise "New Ref")
    Dr  <purchase ledger>              taxable value
    Dr  Input CGST + Input SGST        tax / 2 each   (supplier in our state, or no GSTIN)
     or Input IGST                     tax            (supplier GSTIN from another state)
    Dr/Cr Round Off                    whatever keeps the voucher balanced
Optionally the vendor ledgers are created too (under Sundry Creditors, with
their GSTIN), so the import works on a company that doesn't have them yet.

In Tally's XML a debit is a negative AMOUNT with ISDEEMEDPOSITIVE=Yes and a
credit is positive with ISDEEMEDPOSITIVE=No; a voucher's amounts sum to zero.
"""

import csv
import io
import sqlite3
from datetime import datetime
from xml.sax.saxutils import escape

from services.settings_service import get_setting

DEFAULT_SETTINGS = {
    "company_name": "",            # Tally company to import into (blank = the open one)
    "company_state_code": "",      # 2-digit GST state code of your organisation, e.g. "06"
    "purchase_ledger": "Purchase Accounts",
    "party_group": "Sundry Creditors",
    "cgst_ledger": "Input CGST",
    "sgst_ledger": "Input SGST",
    "igst_ledger": "Input IGST",
    "round_off_ledger": "Round Off",
    "voucher_type": "Purchase",
    "create_party_ledgers": True,
}

# GST state codes, for "Place of supply" in the register.
STATE_CODES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh",
    "05": "Uttarakhand", "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh",
    "10": "Bihar", "11": "Sikkim", "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur",
    "15": "Mizoram", "16": "Tripura", "17": "Meghalaya", "18": "Assam", "19": "West Bengal",
    "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh",
    "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra",
    "29": "Karnataka", "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu",
    "34": "Puducherry", "35": "Andaman and Nicobar Islands", "36": "Telangana",
    "37": "Andhra Pradesh", "38": "Ladakh", "97": "Other Territory",
}


def settings(conn: sqlite3.Connection) -> dict:
    return {**DEFAULT_SETTINGS, **(get_setting(conn, "accounting") or {})}


def _f(v) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def amounts(r: dict) -> dict | None:
    """Taxable value, tax and total for a receipt, or None if it can't be posted."""
    total, tax, amount = _f(r.get("total")), _f(r.get("tax")) or 0.0, _f(r.get("amount"))
    if total is None and amount is not None:
        total = amount + tax
    if total is None or total <= 0:
        return None
    taxable = amount if amount is not None else total - tax
    return {"taxable": round(taxable, 2), "tax": round(tax, 2), "total": round(total, 2)}


def tax_split(r: dict, cfg: dict, tax: float) -> dict:
    """IGST for a supplier registered in another state, otherwise CGST + SGST."""
    gstin = (r.get("gstin") or "").strip().upper()
    ours = (cfg.get("company_state_code") or "").strip()
    if tax and gstin[:2].isdigit() and ours and gstin[:2] != ours:
        return {"igst": round(tax, 2), "cgst": 0.0, "sgst": 0.0}
    half = round(tax / 2, 2)
    return {"igst": 0.0, "cgst": half, "sgst": round(tax - half, 2)}


def _party(r: dict) -> str:
    return (r.get("vendor") or r.get("normalized_vendor") or "").strip()


def _tally_date(d: str | None) -> str | None:
    try:
        return datetime.strptime((d or "")[:10], "%Y-%m-%d").strftime("%Y%m%d")
    except ValueError:
        return None


def _amt(x: float) -> str:
    return f"{x:.2f}"


def _ledger_entry(name: str, amount: float, party: bool = False, bill: str | None = None) -> str:
    """amount > 0: credit, amount < 0: debit (Tally's convention)."""
    deemed = "Yes" if amount < 0 else "No"
    bill_xml = ""
    if bill:
        bill_xml = (f"<BILLALLOCATIONS.LIST><NAME>{escape(bill)}</NAME><BILLTYPE>New Ref</BILLTYPE>"
                    f"<AMOUNT>{_amt(amount)}</AMOUNT></BILLALLOCATIONS.LIST>")
    return (f"<ALLLEDGERENTRIES.LIST><LEDGERNAME>{escape(name)}</LEDGERNAME>"
            f"<ISDEEMEDPOSITIVE>{deemed}</ISDEEMEDPOSITIVE>"
            f"<ISPARTYLEDGER>{'Yes' if party else 'No'}</ISPARTYLEDGER>"
            f"<AMOUNT>{_amt(amount)}</AMOUNT>{bill_xml}</ALLLEDGERENTRIES.LIST>")


def tally_xml(receipts: list[dict], cfg: dict) -> tuple[str, list[dict]]:
    """Build the import file. Returns (xml, skipped) where skipped explains each receipt left out."""
    vouchers, skipped, parties = [], [], {}
    for r in receipts:
        party = _party(r)
        a = amounts(r)
        date = _tally_date(r.get("date"))
        reason = ("no vendor" if not party else "no total" if not a else
                  "no valid date" if not date else None)
        if reason:
            skipped.append({"id": r.get("id"), "reason": reason})
            continue
        split = tax_split(r, cfg, a["tax"])
        bill = (r.get("invoice_no") or f"AA-{r['id']}").strip()
        entries = [_ledger_entry(party, a["total"], party=True, bill=bill),
                   _ledger_entry(cfg["purchase_ledger"], -a["taxable"])]
        for key, ledger in (("cgst", "cgst_ledger"), ("sgst", "sgst_ledger"), ("igst", "igst_ledger")):
            if split[key]:
                entries.append(_ledger_entry(cfg[ledger], -split[key]))
        diff = round(a["total"] - a["taxable"] - a["tax"], 2)
        if diff:
            # Debits must equal the credit: Round Off absorbs paise / missing tax.
            entries.append(_ledger_entry(cfg["round_off_ledger"], -diff))
        gstin = (r.get("gstin") or "").strip().upper()
        if party not in parties or (gstin and not parties[party]):
            parties[party] = gstin
        narration = f"AuditArk receipt #{r['id']}" + (f", hostel {r['hostel_no']}" if r.get("hostel_no") else "") \
            + (f", {r['category']}" if r.get("category") else "")
        vouchers.append(
            f'<TALLYMESSAGE xmlns:UDF="TallyUDF"><VOUCHER VCHTYPE="{escape(cfg["voucher_type"])}" '
            f'ACTION="Create" OBJVIEW="Accounting Voucher View">'
            f"<DATE>{date}</DATE><REFERENCEDATE>{date}</REFERENCEDATE>"
            f"<VOUCHERTYPENAME>{escape(cfg['voucher_type'])}</VOUCHERTYPENAME>"
            f"<REFERENCE>{escape(bill)}</REFERENCE>"
            f"<PARTYLEDGERNAME>{escape(party)}</PARTYLEDGERNAME>"
            + (f"<PARTYGSTIN>{escape(gstin)}</PARTYGSTIN>" if gstin else "")
            + f"<NARRATION>{escape(narration)}</NARRATION>"
            f"<PERSISTEDVIEW>Accounting Voucher View</PERSISTEDVIEW>"
            + "".join(entries) + "</VOUCHER></TALLYMESSAGE>"
        )

    masters = []
    if cfg.get("create_party_ledgers"):
        for party, gstin in sorted(parties.items()):
            masters.append(
                f'<TALLYMESSAGE xmlns:UDF="TallyUDF"><LEDGER NAME="{escape(party, {chr(34): "&quot;"})}" '
                f'ACTION="Create"><NAME.LIST><NAME>{escape(party)}</NAME></NAME.LIST>'
                f"<PARENT>{escape(cfg['party_group'])}</PARENT><ISBILLWISEON>Yes</ISBILLWISEON>"
                + (f"<PARTYGSTIN>{escape(gstin)}</PARTYGSTIN><GSTREGISTRATIONTYPE>Regular</GSTREGISTRATIONTYPE>"
                   if gstin else "<GSTREGISTRATIONTYPE>Unregistered</GSTREGISTRATIONTYPE>")
                + "</LEDGER></TALLYMESSAGE>"
            )

    company = (f"<STATICVARIABLES><SVCURRENTCOMPANY>{escape(cfg['company_name'])}</SVCURRENTCOMPANY>"
               f"</STATICVARIABLES>") if cfg.get("company_name") else ""

    # One envelope, masters first so the ledgers exist before vouchers use them
    # (Tally processes TALLYMESSAGEs in order). A file must have one root element.
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           f"<ENVELOPE><HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER><BODY><IMPORTDATA>"
           f"<REQUESTDESC><REPORTNAME>Vouchers</REPORTNAME>{company}</REQUESTDESC>"
           f"<REQUESTDATA>{''.join(masters + vouchers)}</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>")
    return xml, skipped


GST_COLUMNS = [
    "GSTIN of Supplier", "Supplier Name", "Registration", "Invoice Number", "Invoice Date",
    "Invoice Value", "Place Of Supply", "Reverse Charge", "Invoice Type", "Taxable Value",
    "Integrated Tax", "Central Tax", "State/UT Tax", "Cess", "Category", "Hostel", "Status",
    "AuditArk ID",
]


def gst_register_csv(receipts: list[dict], cfg: dict) -> tuple[str, list[dict]]:
    """Purchase register in the column layout of GSTR-2B's B2B section, plus
    unregistered suppliers marked as such."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(GST_COLUMNS)
    skipped = []
    for r in receipts:
        a = amounts(r)
        if not a:
            skipped.append({"id": r.get("id"), "reason": "no total"})
            continue
        gstin = (r.get("gstin") or "").strip().upper()
        split = tax_split(r, cfg, a["tax"])
        pos_code = gstin[:2] if gstin[:2].isdigit() else (cfg.get("company_state_code") or "")
        pos = r.get("place_of_supply") or (f"{pos_code}-{STATE_CODES[pos_code]}" if pos_code in STATE_CODES else "")
        try:
            inv_date = datetime.strptime((r.get("date") or "")[:10], "%Y-%m-%d").strftime("%d-%m-%Y")
        except ValueError:
            inv_date = r.get("date") or ""
        w.writerow([
            gstin, _party(r), "Registered" if gstin else "Unregistered", r.get("invoice_no") or "",
            inv_date, _amt(a["total"]), pos, "N", "Regular", _amt(a["taxable"]),
            _amt(split["igst"]), _amt(split["cgst"]), _amt(split["sgst"]), "0.00",
            r.get("category") or "", r.get("hostel_no") or "", r.get("status") or "", r.get("id"),
        ])
    # Excel opens UTF-8 CSVs correctly only with a BOM (₹, Hindi vendor names).
    return "﻿" + buf.getvalue(), skipped
