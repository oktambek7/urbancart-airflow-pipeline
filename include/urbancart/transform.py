"""T4: read one POS file into valid rows and rejects."""
from __future__ import annotations

import csv
import datetime as dt
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import parsing


@dataclass
class Batch:
    """The result of reading one POS file (given: don't change it)."""
    file_name: str
    rows: list[dict] = field(default_factory=list)       # valid, de-duplicated lines
    rejects: list[tuple[int, str]] = field(default_factory=list)   # (line_number, reason)
    rows_read: int = 0
    duplicates: int = 0


def load_catalog(landing_dir) -> dict[str, str]:
    """sku -> unit ('pcs' or 'kg'). Given."""
    with open(Path(landing_dir) / "catalog" / "products.csv", newline="", encoding="utf-8") as f:
        return {r["sku"].strip().upper(): r["unit"].strip() for r in csv.DictReader(f)}


def check_row(row: dict, business_date: dt.date, catalog: dict[str, str]) -> tuple[dict | None, str | None]:
    """Check one line of a POS file. Returns (clean row, None) or (None, reject reason).

    `reason` always names the check we are doing now. When a check fails it raises ValueError,
    so `reason` is then the first check that failed."""
    try:
        reason = "BAD_TIMESTAMP"
        sold_at = parsing.parse_sold_at(row["sold_at"] or "")

        reason = "WRONG_DATE"
        if parsing.business_date_of(sold_at) != business_date:
            raise ValueError("another business day")

        reason = "UNKNOWN_SKU"
        sku = "".join((row["sku"] or "").split()).upper()  # remove all spaces
        if sku not in catalog:
            raise ValueError("not in the catalog")

        reason = "BAD_QTY"
        qty = parsing.parse_qty(row["qty"] or "", catalog[sku])

        reason = "BAD_PRICE"
        unit_price = parsing.parse_price(row["unit_price"] or "")

        reason = "BAD_DISCOUNT"
        discount = parsing.parse_discount(row["discount"] or "")
    except ValueError:
        return None, reason

    amount = (qty * unit_price * (1 - discount)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    clean = {
        "receipt_id": row["receipt_id"],
        "line_no": int(row["line_no"]),
        "sold_at": sold_at,
        "sku": sku,
        "qty": qty,
        "unit_price": unit_price,
        "discount": discount,
        "amount": amount,
        "payment": (row["payment"] or "").upper(),
    }
    return clean, None


def read_sales_file(path, business_date: dt.date, catalog: dict[str, str]) -> Batch:
    """T4. Read one POS file: valid de-duplicated rows, rejects with line numbers (DATASET.md §2)."""
    batch = Batch(file_name=Path(path).name)
    seen = set()  # the (receipt_id, line_no) of the valid rows we already have

    with open(path, newline="", encoding="utf-8") as f:
        delimiter = ";" if ";" in f.readline() else ","
        f.seek(0)  # back to the start, so DictReader reads the header itself
        reader = csv.DictReader(f, delimiter=delimiter)

        for row in reader:
            batch.rows_read += 1
            clean, reason = check_row(row, business_date, catalog)
            if reason:
                batch.rejects.append((reader.line_num, reason))  # line_num: line in the file, header = 1
                continue

            key = (clean["receipt_id"], clean["line_no"])
            if key in seen:
                batch.duplicates += 1
                continue
            seen.add(key)
            batch.rows.append(clean)

    return batch
