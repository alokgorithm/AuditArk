"""Service to aggregate data and build context for template interpolation."""

from datetime import datetime
from typing import List, Dict, Any, Optional
import json

def build_export_context(
    conn, 
    receipts: List[Dict[str, Any]], 
    filters: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Builds the context variables dictionary for template double-bracket interpolation.
    
    Variables:
    - batch_name: Name of the current batch (if batch_id filtered)
    - total_receipts: Count of receipts exported
    - total_amount: Sum of grand totals
    - total_tax: Sum of tax amounts
    - current_date: Today's date (DD-MMM-YYYY format)
    - institution_name: Global institution name from settings
    - hostel_number: Current hostel filter (e.g. "Hostel No. 7" or "All Hostels")
    - batch_date_range: Date range of receipts (e.g. "01-May-2026 to 15-May-2026")
    """
    
    # 1. Basic aggregates
    total_receipts = len(receipts)
    total_amount = sum(
        float(r.get("total") if r.get("total") is not None else (r.get("grand_total") or 0.0))
        for r in receipts
    )
    total_tax = sum(
        float(r.get("tax") if r.get("tax") is not None else (r.get("total_tax") or 0.0))
        for r in receipts
    )
    
    # 2. Today's date
    current_date = datetime.now().strftime("%d-%b-%Y")
    
    # 3. Fetch institution name from user_settings table
    institution_name = "AuditArk Institution"
    try:
        row = conn.execute(
            "SELECT value FROM user_settings WHERE key = ?", 
            ("institution_name",)
        ).fetchone()
        if row:
            institution_name = row[0]
        else:
            # Fall back to general institution name or try to fetch from other settings keys
            row_alt = conn.execute(
                "SELECT value FROM user_settings WHERE key = ?", 
                ("institution",)
            ).fetchone()
            if row_alt:
                institution_name = row_alt[0]
    except Exception:
        pass
        
    # 4. Fetch batch details
    batch_name = "General Export"
    batch_id = filters.get("batch_id")
    if batch_id:
        try:
            row = conn.execute(
                "SELECT name FROM batches WHERE id = ?", 
                (batch_id,)
            ).fetchone()
            if row:
                batch_name = row[0]
        except Exception:
            pass
            
    # 5. Determine receipt date range
    batch_date_range = "N/A"
    if receipts:
        dates = []
        for r in receipts:
            dt_str = r.get("date")
            if dt_str:
                dates.append(dt_str)
        if dates:
            try:
                min_date = min(dates)
                max_date = max(dates)
                
                # Format to DD-MMM-YYYY
                d_min = datetime.strptime(min_date, "%Y-%m-%d")
                d_max = datetime.strptime(max_date, "%Y-%m-%d")
                
                if min_date == max_date:
                    batch_date_range = d_min.strftime("%d-%b-%Y")
                else:
                    batch_date_range = f"{d_min.strftime('%d-%b-%Y')} to {d_max.strftime('%d-%b-%Y')}"
            except Exception:
                batch_date_range = f"{min(dates)} to {max(dates)}"
                
    # 6. Hostel numbers details
    hostel_no = filters.get("hostel_no")
    if hostel_no:
        hostel_number = f"Hostel No. {hostel_no}"
    else:
        hostel_number = "All Hostels"
        
    # Convert total amount to words (Indian numbering system)
    total_amount_words = num_to_words_indian(total_amount)
        
    return {
        "batch_name": batch_name,
        "total_receipts": str(total_receipts),
        "total_amount": total_amount,
        "total_tax": total_tax,
        "total_amount_words": total_amount_words,
        "current_date": current_date,
        "institution_name": institution_name,
        "hostel_number": hostel_number,
        "batch_date_range": batch_date_range
    }


def num_to_words_indian(num: float) -> str:
    """Converts a number to Indian numbering system words (Rupees Only)."""
    try:
        num = round(num, 2)
        integer_part = int(num)
        decimal_part = int(round((num - integer_part) * 100))
        
        def _helper(n):
            units = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
                     "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
            tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]
            
            if n < 20:
                return units[n]
            elif n < 100:
                return tens[n // 10] + (" " + units[n % 10] if n % 10 != 0 else "")
            elif n < 1000:
                return units[n // 100] + " Hundred" + (" and " + _helper(n % 100) if n % 100 != 0 else "")
            elif n < 100000:
                return _helper(n // 1000) + " Thousand" + (" " + _helper(n % 1000) if n % 1000 != 0 else "")
            elif n < 10000000:
                return _helper(n // 100000) + " Lakh" + (" " + _helper(n % 100000) if n % 100000 != 0 else "")
            else:
                return _helper(n // 10000000) + " Crore" + (" " + _helper(n % 10000000) if n % 10000000 != 0 else "")

        if integer_part == 0:
            words = "Zero Rupees"
        else:
            words = _helper(integer_part) + " Rupees"
            
        if decimal_part > 0:
            words += f" and {_helper(decimal_part)} Paise"
            
        return words + " Only"
    except Exception:
        return ""

