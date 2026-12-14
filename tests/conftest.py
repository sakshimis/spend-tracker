"""Shared test fixtures.

Tests run against a real PostgreSQL database so the SQL is tested too.
Set TEST_DATABASE_URL to point at an empty database you can drop tables in.
Default: a local Postgres on port 5433 (see README, "Running the tests").
"""
import datetime as dt
import os
import pathlib

import pytest

from app import db as dbmod

ROOT = pathlib.Path(__file__).resolve().parent.parent
TEST_URL = os.environ.get("TEST_DATABASE_URL", "postgresql://postgres@localhost:5433/spend_test")


def _reset_schema(conn):
    conn.run("DROP SCHEMA IF EXISTS public CASCADE")
    conn.run("CREATE SCHEMA public")
    for name in ("schema.sql", "reference_data.sql"):
        dbmod.run_sql_file(conn, ROOT / "sql" / name)


@pytest.fixture(scope="session")
def _conn():
    conn = dbmod.connect(TEST_URL)
    _reset_schema(conn)
    conn.reference_merchants = conn.run("SELECT max(id) FROM merchants")[0][0]
    yield conn
    conn.close()


@pytest.fixture()
def db(_conn):
    """A Db wrapper on a clean set of tables (reference data kept)."""
    _conn.run("TRUNCATE notes, budgets, transactions, users, llm_cache RESTART IDENTITY CASCADE")
    _conn.run(f"DELETE FROM merchants WHERE id > {int(_conn.reference_merchants)}")
    return dbmod.Db(_conn)


def make_user(db, sub, role="customer", segment="Tier 1"):
    return db.one(
        "INSERT INTO users (cognito_sub, role, segment) VALUES (:s, :r, :g) RETURNING id",
        s=sub, r=role, g=segment,
    )["id"]


def merchant_id(db, name):
    return db.one("SELECT id FROM merchants WHERE lower(name) = lower(:n)", n=name)["id"]


def add_txn(db, user_id, merchant, amount, day, note=None, sentiment=None, regret=None):
    tid = db.one(
        "INSERT INTO transactions (user_id, amount, merchant_id, txn_date) "
        "VALUES (:u, :a, :m, :d) RETURNING id",
        u=user_id, a=amount, m=merchant_id(db, merchant), d=day,
    )["id"]
    if note is not None:
        db.run(
            "INSERT INTO notes (transaction_id, text, sentiment, impulse_or_regret) VALUES (:t, :x, :s, :r)",
            t=tid, x=note, s=sentiment, r=regret,
        )
    return tid


@pytest.fixture()
def crowd(db):
    """25 customers who each spent at Swiggy and Uber in ISO week 2026-W48 (Nov 23-29)
    and at Swiggy in 2026-W47. 10 of them wrote a regret note on Swiggy in W48.
    Plus 3 customers on Myntra in W48 (too few to report)."""
    w48 = dt.date(2026, 11, 24)
    w47 = dt.date(2026, 11, 17)
    for i in range(25):
        uid = make_user(db, f"crowd-{i}")
        if i < 10:
            add_txn(db, uid, "Swiggy", 400, w48, note="didn't need this", sentiment="negative", regret=True)
        else:
            add_txn(db, uid, "Swiggy", 400, w48, note="great dinner", sentiment="positive", regret=False)
        add_txn(db, uid, "Uber", 200, w48)
        add_txn(db, uid, "Swiggy", 200, w47)
    for i in range(3):
        uid = make_user(db, f"few-{i}")
        add_txn(db, uid, "Myntra", 1500, w48)
    return db
