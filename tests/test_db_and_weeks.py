import datetime as dt

import pytest

from app import db as dbmod
from app.weeks import week_bounds, previous_week, last_completed_week


def test_reference_data_loaded(db):
    names = {r["name"] for r in db.all("SELECT name FROM categories")}
    assert {"Food Delivery", "Groceries", "Travel", "Other", "Transfers", "Rent and Housing", "Education",
            "Personal Care", "Fitness", "EMI and Loans", "Insurance", "Investments", "Cash Withdrawal",
            "Home Services", "Income"} <= names
    assert db.one("SELECT count(*) AS n FROM merchants")["n"] == 77


def test_db_returns_plain_python_types(db):
    row = db.one("SELECT 12.50::numeric AS amount, 'x' AS label")
    assert row == {"amount": 12.5, "label": "x"}
    assert isinstance(row["amount"], float)


def test_parse_database_url():
    cfg = dbmod.parse_url("postgresql://app:p%40ss@db.example.com:5432/spendtracker?sslmode=require")
    assert cfg["user"] == "app"
    assert cfg["password"] == "p@ss"
    assert cfg["host"] == "db.example.com"
    assert cfg["port"] == 5432
    assert cfg["database"] == "spendtracker"
    assert cfg["sslmode"] == "require"


def test_week_bounds_iso_monday_to_next_monday():
    assert week_bounds("2026-W48") == (dt.date(2026, 11, 23), dt.date(2026, 11, 30))


@pytest.mark.parametrize("bad", ["2026-48", "W48", "2026-W54", "2026-W00", "", None, "2026-W4a"])
def test_week_bounds_rejects_bad_input(bad):
    with pytest.raises(ValueError):
        week_bounds(bad)


def test_previous_week_crosses_year():
    assert previous_week("2026-W01") == "2025-W52"
    assert previous_week("2026-W48") == "2026-W47"


def test_last_completed_week():
    # Wednesday 2 Dec 2026 is in W49, so the last full week is W48.
    assert last_completed_week(dt.date(2026, 12, 2)) == "2026-W48"
