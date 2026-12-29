"""My tests for T5-T7. They need a database (URBANCART_TEST_DSN) and WIPE its `urbancart` schema."""
import datetime as dt
import os
from decimal import Decimal
from pathlib import Path

import pytest

from urbancart import report, warehouse
from urbancart.parsing import TZ
from urbancart.transform import Batch

DSN = os.environ.get("URBANCART_TEST_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="set URBANCART_TEST_DSN to run the database tests")
DAY, OTHER_DAY = dt.date(2026, 12, 5), dt.date(2026, 12, 4)


@pytest.fixture
def conn():
    import psycopg2
    connection = psycopg2.connect(DSN)
    with connection.cursor() as cur:
        cur.execute("DROP SCHEMA IF EXISTS urbancart CASCADE")
    warehouse.create_tables(connection)
    yield connection
    connection.close()


def line(receipt_id, line_no, qty, amount):
    return {"receipt_id": receipt_id, "line_no": line_no, "sold_at": dt.datetime(2026, 12, 5, 10, tzinfo=TZ),
            "sku": "SKU-1", "qty": Decimal(qty), "unit_price": Decimal(10), "discount": Decimal(0),
            "amount": Decimal(amount), "payment": "CASH"}


def batch(name, rows, rejects=()):
    return Batch(name, list(rows), list(rejects), len(rows) + len(rejects), 0)


def everything(conn):
    """The content of the tables, without the load time."""
    return [sorted(warehouse.fetch_all(conn, sql, ())) for sql in (
        "SELECT business_date, store_id, receipt_id, line_no, amount FROM urbancart.sales_lines",
        "SELECT * FROM urbancart.rejects",
        "SELECT business_date, store_id, file_name, rows_read, rows_loaded, rows_rejected FROM urbancart.load_audit",
        "SELECT * FROM urbancart.daily_store_sales")]


def test_rerun_with_other_batches_leaves_nothing_behind(conn):
    other = {"S01": batch("S01.csv", [line("OLD", 1, 1, 10)], [(3, "BAD_QTY")])}
    new = {"S01": batch("S01_v2.csv", [line("B", 1, 1, 10)])}
    warehouse.load_sales(conn, OTHER_DAY, other)
    warehouse.load_sales(conn, DAY, new)
    want = everything(conn)
    warehouse.load_sales(conn, DAY, {"S01": batch("S01.csv", [line("A", 1, 1, 10)], [(3, "BAD_QTY")]),
                                     "S02": batch("S02.csv", [line("C", 1, 1, 10)])})
    warehouse.load_sales(conn, DAY, new)
    assert everything(conn) == want


def test_crash_halfway_keeps_the_previous_state(conn):
    warehouse.load_sales(conn, DAY, {"S01": batch("S01.csv", [line("A", 1, 1, 10)])})
    want = everything(conn)
    with pytest.raises(Exception):
        warehouse.load_sales(conn, DAY, {"S01": batch("S01.csv", [line("B", 1, 1, 10), line("B", 1, 1, 10)])})
    assert everything(conn) == want


def test_mart_and_report(conn):
    batches = {"S02": batch("S02.csv", []),
               "S01": batch("S01.csv", [line("A", 1, 2, 20), line("A", 2, 1, 10), line("AR", 1, -1, -10)],
                            [(5, "WRONG_DATE"), (6, "BAD_QTY")])}
    warehouse.load_sales(conn, DAY, batches)
    warehouse.build_daily_summary(conn, DAY)
    warehouse.build_daily_summary(conn, DAY)
    mart = sorted(warehouse.fetch_all(conn, "SELECT * FROM urbancart.daily_store_sales", ()))
    assert mart == [(DAY, "S01", 1, 3, 30, 10, 20), (DAY, "S02", 0, 0, 0, 0, 0)]

    files = {"S01": Path("S01.csv"), "S02": Path("S02.csv"), "S09": Path("s09_v2.csv")}
    assert report.build_report(conn, DAY, ["S01", "S02", "S03"], files) == {
        "business_date": "2026-12-05", "expected_stores": ["S01", "S02", "S03"],
        "loaded_stores": ["S01", "S02"], "missing_stores": ["S03"], "ignored_files": ["s09_v2.csv"],
        "rows_loaded": 3, "rows_rejected": 2, "duplicates": 0,
        "rejects_by_reason": {"BAD_QTY": 1, "WRONG_DATE": 1}, "net_amount": "20.00"}


def test_quality(conn):
    assert warehouse.check_quality(conn, DAY, 0.05) == ["NO_DATA"]
    good = [line(f"R{i}", 1, 1, 10) for i in range(19)]
    warehouse.load_sales(conn, DAY, {
        "S03": batch("S03.csv", [], [(2, "BAD_QTY")]),
        "S01": batch("S01.csv", [], [(2, "BAD_QTY")]),
        "S02": batch("S02.csv", good, [(2, "BAD_QTY")]),    # exactly 5%: fine
        "S04": batch("S04.csv", [])})                         # no rows: fine
    assert warehouse.check_quality(conn, DAY, 0.05) == ["HIGH_REJECTS:S01", "HIGH_REJECTS:S03"]
