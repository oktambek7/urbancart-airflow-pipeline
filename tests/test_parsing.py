"""My tests for T3."""
import datetime as dt
from decimal import Decimal

import pytest

from urbancart import parsing


@pytest.mark.parametrize("text", ["", "-", "abc", " 5", "5 ", "1 000", "1,000.5", "1.", ".5", "+5", "1e3", "NaN", "5\n"])
def test_not_a_number(text):
    with pytest.raises(ValueError):
        parsing.parse_decimal(text)


@pytest.mark.parametrize("text", ["", "2026-13-05 10:00:00", "2026-12-05", "05/12/2026 10:00:00", "2026-12-05 25:00:00"])
def test_bad_timestamp(text):
    with pytest.raises(ValueError):
        parsing.parse_sold_at(text)


def test_other_offset_and_4_oclock_rule():
    ts = parsing.parse_sold_at("2026-12-05T22:59:59Z")            # 03:59:59 on 6 December in Tashkent
    assert parsing.business_date_of(ts) == dt.date(2026, 12, 5)
    assert parsing.parse_sold_at("2026-12-05T12:00:00+03:00") == ts.replace(day=5, hour=14, minute=0, second=0)
    # also right when the timestamp is given in UTC
    assert parsing.business_date_of(dt.datetime(2026, 12, 5, 23, tzinfo=dt.timezone.utc)) == dt.date(2026, 12, 6)


def test_qty():
    assert parsing.parse_qty("-2", "pcs") == -2
    assert parsing.parse_qty("0,848", "kg") == Decimal("0.848")
    for text, unit in [("0", "kg"), ("0.000", "pcs"), ("1,5", "pcs")]:
        with pytest.raises(ValueError):
            parsing.parse_qty(text, unit)


@pytest.mark.parametrize("text", ["1", "1.5", "-0.1", "100%", "120%", "%", "15 %", "abc", "-5%"])
def test_bad_discount(text):
    with pytest.raises(ValueError):
        parsing.parse_discount(text)


def test_good_discount():
    assert parsing.parse_discount("0,15") == parsing.parse_discount("15%") == Decimal("0.15")
    assert parsing.parse_discount("0") == 0
