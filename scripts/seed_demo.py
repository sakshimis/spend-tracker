"""Fill the database with realistic, made-up demo data (no real people or accounts).

Usage (DATABASE_URL must be set):
  python -m scripts.seed_demo --setup                 # create tables + reference data
  python -m scripts.seed_demo --customers 60 --weeks 12
  python -m scripts.seed_demo --attach <cognito-sub>  # give a real demo login a spending history
"""
import argparse
import datetime as dt
import pathlib
import random

from app import db as dbmod
from app import tools
from app.weeks import last_completed_week, week_bounds

ROOT = pathlib.Path(__file__).resolve().parent.parent

# (category, merchants, amount range in Rs, visits per week as (min, max) or a probability)
PATTERNS = [
    ("Food Delivery", ["Swiggy", "Zomato", "Dominos"], (150, 700), (1, 3)),
    ("Groceries", ["Blinkit", "Zepto", "BigBasket", "DMart"], (200, 1500), (1, 2)),
    ("Travel", ["Uber", "Ola", "Rapido", "IRCTC"], (80, 450), (1, 3)),
    ("Shopping", ["Amazon", "Flipkart", "Myntra", "Nykaa"], (300, 3000), 0.55),
    ("Entertainment", ["Netflix", "BookMyShow", "Spotify"], (149, 900), 0.45),
    ("Fuel", ["Indian Oil", "HP Petrol"], (500, 2500), 0.5),
    ("Health", ["Apollo Pharmacy", "1mg", "PharmEasy"], (120, 1200), 0.25),
]
NOTES = {
    "Food Delivery": ["didn't need this", "late night craving, regret it", "great dinner with family",
                      "worth it, delicious", "office lunch", "bekaar kharcha", "ordered again, impulse",
                      "team party, good food"],
    "Shopping": ["impulse buy on sale", "shouldn't have bought this", "needed new shoes",
                 "love it, great quality", "gift for mom", "waste of money", "work laptop bag"],
    "Entertainment": ["fun movie night", "forgot to cancel, waste", "worth it", "weekend plan"],
    "Groceries": ["weekly groceries", "monthly stock", "overspent on snacks"],
    "Travel": ["office commute", "airport cab", "late for work"],
}
NOTE_RATE = {"Food Delivery": 0.45, "Shopping": 0.45, "Entertainment": 0.3, "Groceries": 0.15, "Travel": 0.1}


def setup(conn):
    for name in ("schema.sql", "reference_data.sql"):
        dbmod.run_sql_file(conn, ROOT / "sql" / name)


def _merchant_ids(db):
    return {r["name"]: r["id"] for r in db.all("SELECT id, name FROM merchants")}


def _visits(rng, rule):
    if isinstance(rule, tuple):
        return rng.randint(*rule)
    return 1 if rng.random() < rule else 0


def seed(db, customers=60, weeks=12, end_week=None, random_seed=42):
    """Create `customers` demo customers with `weeks` weeks of transactions ending at `end_week`."""
    rng = random.Random(random_seed)
    end_week = end_week or last_completed_week()
    _, end_next_monday = week_bounds(end_week)
    first_monday = end_next_monday - dt.timedelta(weeks=weeks)
    merchants = _merchant_ids(db)

    for c in range(1, customers + 1):
        uid = db.one(
            "INSERT INTO users (cognito_sub, role, segment) VALUES (:s, 'customer', :g) "
            "ON CONFLICT (cognito_sub) DO UPDATE SET segment = EXCLUDED.segment RETURNING id",
            s=f"demo-customer-{c:03d}", g=rng.choice(["Tier 1", "Tier 2", "Tier 3"]),
        )["id"]
        appetite = rng.uniform(0.7, 1.4)      # some customers spend more than others
        for w in range(weeks):
            monday = first_monday + dt.timedelta(weeks=w)
            trend = 1 + 0.03 * w              # food and shopping creep up over time
            rows = []
            for category, names, (lo, hi), rule in PATTERNS:
                for _ in range(_visits(rng, rule)):
                    scale = appetite * (trend if category in ("Food Delivery", "Shopping") else 1)
                    rows.append((category, rng.choice(names), round(rng.uniform(lo, hi) * scale, 2),
                                 monday + dt.timedelta(days=rng.randint(0, 6))))
            if monday.day <= 7:              # monthly bills in the first week of the month
                rows.append(("Bills and Utilities", rng.choice(["Airtel", "Jio", "Tata Power", "BESCOM"]),
                             round(rng.uniform(299, 2500), 2), monday + dt.timedelta(days=rng.randint(0, 6))))
            _insert_week(db, uid, rows, merchants, rng)
    return {"customers": customers, "weeks": weeks, "end_week": end_week}


def _insert_week(db, uid, rows, merchants, rng):
    if not rows:
        return
    params, values = {}, []
    for i, (_, name, amount, day) in enumerate(rows):
        values.append(f"(:u, :a{i}, :m{i}, :d{i}, :l, 0.95, 'confirmed')")
        params.update({f"a{i}": amount, f"m{i}": merchants[name], f"d{i}": day})
    ids = db.all(
        "INSERT INTO transactions (user_id, amount, merchant_id, txn_date, account_last4, ner_confidence, status) "
        f"VALUES {', '.join(values)} RETURNING id",
        u=uid, l=f"{uid % 10000:04d}", **params,
    )
    for (category, *_), row in zip(rows, ids):
        if rng.random() < NOTE_RATE.get(category, 0):
            text = rng.choice(NOTES[category])
            s = tools.classify_sentiment(text)
            db.run(
                "INSERT INTO notes (transaction_id, text, sentiment, impulse_or_regret, sentiment_confidence) "
                "VALUES (:t, :x, :s, :r, :c)",
                t=row["id"], x=text, s=s["sentiment"], r=s["impulse_or_regret"], c=s["confidence"],
            )


def attach_history(db, cognito_sub, from_sub="demo-customer-001"):
    """Give a real Cognito login the history of a seeded demo customer (for the live demo)."""
    existing = db.one("SELECT id FROM users WHERE cognito_sub = :s", s=cognito_sub)
    if existing:
        has = db.one("SELECT count(*) AS n FROM transactions WHERE user_id = :u", u=existing["id"])["n"]
        if has:
            raise ValueError("that login already has transactions; nothing changed")
        db.run("DELETE FROM users WHERE id = :u", u=existing["id"])
    updated = db.one("UPDATE users SET cognito_sub = :new WHERE cognito_sub = :old RETURNING id",
                     new=cognito_sub, old=from_sub)
    if not updated:
        raise ValueError(f"no seeded user {from_sub}; run the seed first")
    return updated["id"]


def attach_history_to_email(db, email, from_sub="demo-customer-001"):
    """Move a seeded demo customer's history to an app login (signed up by email), for the live demo."""
    target = db.one("SELECT id FROM users WHERE lower(email) = lower(:e)", e=str(email).strip())
    if not target:
        raise ValueError(f"no account with email {email}; sign up on the website first")
    if db.one("SELECT count(*) AS n FROM transactions WHERE user_id = :u", u=target["id"])["n"]:
        raise ValueError("that login already has transactions; nothing changed")
    demo = db.one("SELECT id FROM users WHERE cognito_sub = :s", s=from_sub)
    if not demo:
        raise ValueError(f"no seeded user {from_sub}; run the seed first")
    db.run("UPDATE users SET segment = (SELECT segment FROM users WHERE id = :d) WHERE id = :t", d=demo["id"], t=target["id"])
    db.run("UPDATE transactions SET user_id = :t WHERE user_id = :d", t=target["id"], d=demo["id"])
    db.run("UPDATE budgets SET user_id = :t WHERE user_id = :d", t=target["id"], d=demo["id"])
    db.run("DELETE FROM users WHERE id = :d", d=demo["id"])
    return target["id"]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--setup", action="store_true", help="create tables and reference data")
    p.add_argument("--customers", type=int, default=0, help="number of demo customers to create")
    p.add_argument("--weeks", type=int, default=12)
    p.add_argument("--end-week", default=None, help="last ISO week, default: last completed week")
    p.add_argument("--attach", metavar="COGNITO_SUB", help="give this login demo-customer-001's history")
    args = p.parse_args()

    conn = dbmod.connect()
    db = dbmod.Db(conn)
    if args.setup:
        setup(conn)
        print("Tables and reference data ready.")
    if args.customers:
        print("Seeded:", seed(db, customers=args.customers, weeks=args.weeks, end_week=args.end_week))
    if args.attach:
        attach_history(db, args.attach)
        print(f"Attached demo history to {args.attach}.")
    conn.close()


if __name__ == "__main__":
    main()
