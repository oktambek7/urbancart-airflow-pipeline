"""My tests for T1-T2, on a small landing zone made in a temporary folder."""
import datetime as dt

from urbancart import files

DAY = dt.date(2026, 12, 5)


def make_landing(tmp_path, names, empty=()):
    (tmp_path / "stores.csv").write_text(
        "store_id,name,city,opened_on,closed_on\n"
        "S02,B,X,2025-01-01,\n"
        "S01,A,X,2026-12-05,\n"             # opens today: expected
        "S03,C,X,2025-01-01,2026-12-05\n"   # closed from today: not expected
        "S04,D,X,2025-01-01,2026-12-06\n",  # last day today: expected
        encoding="utf-8")
    folder = tmp_path / "sales" / "2026-12-05"
    folder.mkdir(parents=True)
    for name in names:
        (folder / name).write_text("header\n")
    for name in empty:
        (folder / name).write_text("")
    return tmp_path


def test_highest_version_wins_as_a_number(tmp_path):
    landing = make_landing(tmp_path, ["S01.csv", "S01_v2.csv", "S01_v10.csv"])
    assert files.list_sales_files(landing, DAY)["S01"].name == "S01_v10.csv"


def test_files_that_do_not_count(tmp_path):
    landing = make_landing(tmp_path, ["s02.csv", "S04.csv.part", "README.txt", ".DS_Store"],
                           empty=["S01.csv", "S02_v2.csv"])
    found = files.list_sales_files(landing, DAY)
    assert {store: path.name for store, path in found.items()} == {"S02": "s02.csv"}


def test_missing_day_folder(tmp_path):
    assert files.list_sales_files(tmp_path, DAY) == {}


def test_opening_and_closing_days(tmp_path):
    assert files.expected_stores(make_landing(tmp_path, []), DAY) == ["S01", "S02", "S04"]


def test_ready_counts_only_expected_stores(tmp_path):
    landing = make_landing(tmp_path, ["S01.csv", "S03.csv", "S99.csv"])
    assert files.sales_ready(landing, DAY, 1 / 3)
    assert not files.sales_ready(landing, DAY, 0.5)
    assert files.sales_ready(landing, dt.date(2020, 1, 1), 1.0)   # no store expected
