"""My tests for T4."""
import datetime as dt
from decimal import Decimal

from urbancart import transform

DAY = dt.date(2026, 12, 5)
CATALOG = {"SKU-1": "pcs", "SKU-2": "kg"}
HEADER = "receipt_id,line_no,sold_at,sku,qty,unit_price,discount,payment\n"


def read(tmp_path, text):
    path = tmp_path / "S01.csv"
    path.write_text(text, encoding="utf-8")
    return transform.read_sales_file(path, DAY, CATALOG)


def test_first_reason_wins_and_line_numbers(tmp_path):
    batch = read(tmp_path, HEADER
                 + "R1,1,bad,NOPE,0,0,9,CASH\n"
                 + "R1,2,2026-12-05 03:59:59,NOPE,0,0,9,CASH\n"
                 + "R1,3,2026-12-05 10:00:00,NOPE,0,0,9,CASH\n"
                 + "R1,4,2026-12-05 10:00:00,SKU-1,1.5,0,9,CASH\n"
                 + "R1,5,2026-12-05 10:00:00,SKU-1,1,0,9,CASH\n"
                 + "R1,6,2026-12-05 10:00:00,SKU-1,1,5,9,CASH\n"
                 + "R1,7,2026-12-06 03:59:59, sku - 1 ,1,5,,cash\n")
    assert batch.rejects == [(2, "BAD_TIMESTAMP"), (3, "WRONG_DATE"), (4, "UNKNOWN_SKU"),
                             (5, "BAD_QTY"), (6, "BAD_PRICE"), (7, "BAD_DISCOUNT")]
    assert [(r["line_no"], r["sku"], r["payment"]) for r in batch.rows] == [(7, "SKU-1", "CASH")]
    assert batch.rows_read == 7


def test_duplicates_only_among_valid_rows(tmp_path):
    good = "R1,1,2026-12-05 10:00:00,SKU-1,1,{},,CASH\n"
    batch = read(tmp_path, HEADER + good.format("0") + good.format("10") + good.format("20") + good.format("0"))
    assert [r["unit_price"] for r in batch.rows] == [10]     # the first VALID one is kept
    assert batch.duplicates == 1
    assert batch.rejects == [(2, "BAD_PRICE"), (5, "BAD_PRICE")]


def test_eu_file_other_column_order_and_rounding(tmp_path):
    batch = read(tmp_path, "cashier_id;payment;sku;discount;unit_price;qty;sold_at;line_no;receipt_id\n"
                           "7;card;SKU-2;50%;0,01;1,000;05.12.2026 10:00:00;1;R1\n"
                           "7;card;SKU-2;50%;0,01;-1,000;05.12.2026 10:00:00;1;R1R\n")
    assert [r["amount"] for r in batch.rows] == [Decimal("0.01"), Decimal("-0.01")]   # half up


def test_header_only_file(tmp_path):
    batch = read(tmp_path, HEADER)
    assert (batch.rows, batch.rejects, batch.rows_read, batch.duplicates) == ([], [], 0, 0)
