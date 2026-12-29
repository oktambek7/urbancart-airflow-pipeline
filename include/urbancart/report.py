"""T7: the daily report that operations reads every morning."""
from __future__ import annotations

import datetime as dt

from .warehouse import fetch_all


def build_report(conn, business_date: dt.date, expected: list[str], files: dict) -> dict:
    """T7. The report dict of DATASET.md §5."""
    day = (business_date,)
    audit = fetch_all(
        conn,
        """SELECT store_id, rows_loaded, rows_rejected, duplicates
           FROM urbancart.load_audit WHERE business_date = %s""", day)
    reasons = fetch_all(
        conn, "SELECT reason, COUNT(*) FROM urbancart.rejects WHERE business_date = %s GROUP BY reason", day)
    net_amount = fetch_all(
        conn,
        "SELECT COALESCE(SUM(net_amount), 0) FROM urbancart.daily_store_sales WHERE business_date = %s", day)[0][0]

    loaded = sorted(row[0] for row in audit)
    return {
        "business_date": business_date.isoformat(),
        "expected_stores": sorted(expected),
        "loaded_stores": loaded,
        "missing_stores": sorted(set(expected) - set(loaded)),
        "ignored_files": sorted(path.name for store_id, path in files.items() if store_id not in expected),
        "rows_loaded": sum(row[1] for row in audit),
        "rows_rejected": sum(row[2] for row in audit),
        "duplicates": sum(row[3] for row in audit),
        "rejects_by_reason": dict(sorted(reasons)),
        "net_amount": f"{net_amount:.2f}",
    }
