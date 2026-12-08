from scripts import seed_demo
from app import tools


def test_seed_gives_analysts_enough_data(db):
    seed_demo.seed(db, customers=40, weeks=4, end_week="2026-W48", random_seed=7)
    summary = tools.spend_summary(db, "2026-W48")
    assert len(summary["categories"]) >= 3            # several categories pass the 20-customer rule
    trends = tools.sentiment_trends(db, "2026-W48")
    assert trends["categories"], "needs notes from 20+ customers in at least one category"
    change = tools.spend_change(db, "2026-W48")
    assert any(c["change_pct"] is not None for c in change["categories"])


def test_seed_is_repeatable_and_creates_demo_logins(db):
    seed_demo.seed(db, customers=25, weeks=2, end_week="2026-W48", random_seed=1)
    first = db.one("SELECT count(*) AS n, sum(amount) AS total FROM transactions")
    db.run("TRUNCATE notes, transactions, users RESTART IDENTITY CASCADE")
    seed_demo.seed(db, customers=25, weeks=2, end_week="2026-W48", random_seed=1)
    second = db.one("SELECT count(*) AS n, sum(amount) AS total FROM transactions")
    assert first == second
    roles = {r["role"] for r in db.all("SELECT DISTINCT role FROM users")}
    assert roles == {"customer"}                        # analysts/admins come from Cognito, not the seed


def test_attach_demo_history_to_real_login(db):
    seed_demo.seed(db, customers=25, weeks=2, end_week="2026-W48", random_seed=1)
    seed_demo.attach_history(db, cognito_sub="real-cognito-sub-123")
    row = db.one("SELECT count(*) AS n FROM transactions t JOIN users u ON u.id = t.user_id "
                 "WHERE u.cognito_sub = 'real-cognito-sub-123'")
    assert row["n"] > 0
