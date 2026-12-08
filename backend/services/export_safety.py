"""Shared sanitization helpers for spreadsheet (CSV/XLSX) and PDF (ReportLab) exports."""

from typing import Any
from xml.sax.saxutils import escape as _sax_escape

_FORMULA_PREFIXES = ("=", "+", "-", "@")


def sanitize_spreadsheet_cell(value: Any) -> Any:
    """Neutralize spreadsheet formula injection in untrusted text cells.

    Numeric types, dates, booleans, and None are preserved untouched so Excel
    numbers, dates, and summation formulas continue to work normally.
    """
    if not isinstance(value, str) or not value:
        return value
    if value[0] in ("\t", "\r", "\n") or value.lstrip(" \t\r\n").startswith(_FORMULA_PREFIXES):
        return f"'{value}"
    return value


def xml_escape(value: Any) -> str:
    """Escape text for ReportLab Paragraph XML markup."""
    if value is None:
        return ""
    return _sax_escape(str(value), {'"': "&quot;", "'": "&apos;"})
