"""Monthly budgets (overall / per hostel / per category) and spending trends."""

import sqlite3
from datetime import date

SCOPES = ("overall", "hostel", "category")


class BudgetError(ValueError):
    pass


def _clean(scope: str, scope_value) -> str | None:
    if scope not in SCOPES:
        raise BudgetError(f"Unknown budget scope: {scope}")
    if scope == "overall":
        return None
    value = str(scope_value or "").strip()
    if not value:
        raise BudgetError(f"Choose which {scope} this budget is for.")
    if scope == "hostel" and not value.isdigit():
        raise BudgetError("Hostel must be a number.")
    return value


def list_budgets(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT * FROM budgets ORDER BY scope, CAST(scope_value AS INTEGER), scope_value")]


def create_budget(conn, scope: str, scope_value, monthly_limit: float, warn_pct: int = 80) -> dict:
    value = _clean(scope, scope_value)
    if monthly_limit is None or monthly_limit <= 0:
        raise BudgetError("The monthly limit must be more than zero.")
    if not 1 <= int(warn_pct) <= 100:
        raise BudgetError("Warn at must be between 1 and 100 percent.")
    exists = conn.execute(
        "SELECT 1 FROM budgets WHERE scope = ? AND scope_value IS ?", (scope, value)
    ).fetchone()
    if exists:
        raise BudgetError("There is already a budget for that.")
    cur = conn.execute(
        "INSERT INTO budgets (scope, scope_value, monthly_limit, warn_pct) VALUES (?, ?, ?, ?)",
        (scope, value, float(monthly_limit), int(warn_pct)),
    )
    return dict(conn.execute("SELECT * FROM budgets WHERE id = ?", (cur.lastrowid,)).fetchone())


def update_budget(conn, budget_id: int, monthly_limit: float | None = None, warn_pct: int | None = None) -> dict:
    row = conn.execute("SELECT * FROM budgets WHERE id = ?", (budget_id,)).fetchone()
    if not row:
        raise BudgetError("Budget not found.")
    if monthly_limit is not None:
        if monthly_limit <= 0:
            raise BudgetError("The monthly limit must be more than zero.")
        conn.execute("UPDATE budgets SET monthly_limit = ? WHERE id = ?", (float(monthly_limit), budget_id))
    if warn_pct is not None:
        if not 1 <= int(warn_pct) <= 100:
            raise BudgetError("Warn at must be between 1 and 100 percent.")
        conn.execute("UPDATE budgets SET warn_pct = ? WHERE id = ?", (int(warn_pct), budget_id))
    return dict(conn.execute("SELECT * FROM budgets WHERE id = ?", (budget_id,)).fetchone())


def _scope_sql(scope: str, value) -> tuple[str, list]:
    if scope == "hostel":
        return " AND hostel_no = ?", [int(value)]
    if scope == "category":
        return " AND category = ?", [value]
    return "", []


def _month_key(year: int, month: int) -> str:
    return f"{year:04d}-{month:02d}"


def spent(conn, scope: str, value, year: int, month: int) -> float:
    from services.finance_service import inr_sql
    extra, params = _scope_sql(scope, value)
    row = conn.execute(
        f"SELECT COALESCE(SUM({inr_sql(conn)}), 0) FROM receipts "
        "WHERE substr(date, 1, 7) = ? AND typeof(total) IN ('real', 'integer')" + extra,
        [_month_key(year, month), *params],
    ).fetchone()
    return float(row[0] or 0)


def status(conn, year: int | None = None, month: int | None = None) -> dict:
    """Each budget's spend for the month, and alerts for the ones near/over."""
    today = date.today()
    year, month = year or today.year, month or today.month
    items, alerts = [], []
    for b in list_budgets(conn):
        used = spent(conn, b["scope"], b["scope_value"], year, month)
        pct = round(used / b["monthly_limit"] * 100, 1)
        level = "over" if pct >= 100 else "warn" if pct >= b["warn_pct"] else "ok"
        label = ("All spending" if b["scope"] == "overall"
                 else f"Hostel {b['scope_value']}" if b["scope"] == "hostel"
                 else b["scope_value"])
        item = {**b, "label": label, "spent": round(used, 2), "pct": pct, "level": level,
                "remaining": round(b["monthly_limit"] - used, 2)}
        items.append(item)
        if level != "ok":
            alerts.append(item)
    alerts.sort(key=lambda i: -i["pct"])
    return {"year": year, "month": month, "budgets": items, "alerts": alerts}


def trend(conn, months: int = 12, group: str | None = None, end: date | None = None) -> dict:
    """Monthly spending for the last `months` months, optionally split by
    hostel or category (top 5 + "Other")."""
    end = end or date.today()
    keys = []
    y, m = end.year, end.month
    for _ in range(max(1, min(months, 36))):
        keys.append(_month_key(y, m))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    keys.reverse()

    col = {"hostel": "hostel_no", "category": "category"}.get(group or "")
    select_group = f", {col} AS grp" if col else ", NULL AS grp"
    from services.finance_service import inr_sql
    rows = conn.execute(
        f"""SELECT substr(date, 1, 7) AS ym{select_group}, SUM({inr_sql(conn)}) AS spent, COUNT(*) AS n
            FROM receipts
            WHERE substr(date, 1, 7) BETWEEN ? AND ? AND typeof(total) IN ('real', 'integer')
            GROUP BY ym, grp""",
        (keys[0], keys[-1]),
    ).fetchall()

    totals_by_group: dict = {}
    for r in rows:
        totals_by_group[r["grp"]] = totals_by_group.get(r["grp"], 0) + (r["spent"] or 0)
    if col:
        top = [g for g, _ in sorted(totals_by_group.items(), key=lambda kv: -kv[1]) if g not in (None, "")][:5]
    else:
        top = [None]

    def name(g):
        if not col:
            return "Spending"
        if g in top:
            return f"Hostel {g}" if group == "hostel" else str(g)
        return "Other"

    series: dict[str, dict[str, float]] = {}
    counts = {k: 0 for k in keys}
    for r in rows:
        series.setdefault(name(r["grp"]), {k: 0.0 for k in keys})[r["ym"]] += r["spent"] or 0
        counts[r["ym"]] += r["n"]
    order = [name(g) for g in top] + (["Other"] if "Other" in series else [])
    return {
        "months": keys,
        "series": [{"name": n, "values": [round(series.get(n, {}).get(k, 0.0), 2) for k in keys]}
                   for n in order if n in series] or [{"name": "Spending", "values": [0.0] * len(keys)}],
        "receipt_counts": [counts[k] for k in keys],
    }
