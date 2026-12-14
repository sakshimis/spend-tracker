"""Plain-English entries and everyday categories."""
import datetime as dt

import pytest

from app import rules, tools


@pytest.mark.parametrize("text, kind, amount, payee", [
    ("I paid Rs 500 to Ramesh for vegetables", "debit", 500, "Ramesh"),
    ("I got rupees 500 from Priya", "credit", 500, "Priya"),
    ("Ramesh sent me 300 rupees", "credit", 300, "Ramesh"),
    ("Received ₹1,200 from Suresh today", "credit", 1200, "Suresh"),
    ("Priya paid me back 250", "credit", 250, "Priya"),
    ("Spent 120 on chai at Shenoy cafe", "debit", 120, "Shenoy cafe"),
    ("Bought groceries for 650 at Sai Kirana", "debit", 650, "Sai Kirana"),
    ("Gave 200 rs to the milkman yesterday", "debit", 200, "milkman"),
    ("Paid my maid 3000 today", "debit", 3000, "maid"),
    ("Kirana wale ko 300 rupaye diye", "debit", 300, "Kirana"),
    ("Got cashback of Rs 50 from Paytm", "credit", 50, "Paytm"),
    ("Earned 2000 from freelancing", "credit", 2000, "freelancing"),
])
def test_plain_english_entries(text, kind, amount, payee):
    out = rules.rules_extract(text)
    assert (out["txn_type"], out["amount"], out["merchant"]) == (kind, amount, payee)


@pytest.mark.parametrize("text, kind", [
    ("Sent Rs.140.00 From HDFC Bank A/C *7682 To MANOHAR MOOLYA On 30/10/26", "debit"),
    ("ICICI Bank Acct XX556 debited for Rs 25.00 on 16-Sep-25; SUDARSANA BEHER credited. UPI:5625", "debit"),
    ("Dear Customer, Acct XX556 is credited with Rs 20000.00 on 17-Jun-25 from SUBHASHREE BADA.", "credit"),
    ("Your A/c XXXX2217 is credited with Rs 15,000.00 on 05-12-26 by RAHUL SHARMA.", "credit"),
])
def test_bank_sms_still_read_the_same_way(text, kind):
    assert rules.rules_extract(text)["txn_type"] == kind


def test_today_and_yesterday_become_dates():
    today = dt.date(2026, 12, 14)
    assert rules.parse_date("today", today=today) == today
    assert rules.parse_date("Yesterday", today=today) == dt.date(2026, 12, 13)
    assert rules.parse_date(None, today=today) == today   # no date in the text: today


@pytest.mark.parametrize("name, category", [
    ("Sai Kirana Store", "Groceries"), ("Fresh Vegetables", "Groceries"), ("Amul Milk Parlour", "Groceries"),
    ("Shenoy cold drink", "Food Delivery"), ("Tea Stall", "Food Delivery"),
    ("Maa Medical Hall", "Health"), ("Raj Beauty Parlour", "Personal Care"), ("Gold Gym", "Fitness"),
    ("Sunrise PG", "Rent and Housing"), ("DPS School fees", "Education"), ("LIC of India", "Insurance"),
    ("ICICI Prudential premium", "Insurance"), ("Bajaj Finance Ltd", "EMI and Loans"),
    ("ATM WDL", "Cash Withdrawal"), ("Monthly salary", "Income"), ("Torrent Power", "Bills and Utilities"),
    ("*0429@okicici", "Transfers"), ("9876543210@ybl", "Transfers"), ("Ramesh Kumar", "Transfers"),
    ("Coca Cola", "Other"),
])
def test_everyday_categories(name, category):
    assert tools.category_for_name(name)[0] == category


def test_old_payees_in_other_are_moved(db):
    db.run("INSERT INTO merchants (name, category_id) SELECT 'Shenoy Cold Drink', id FROM categories WHERE name = 'Other'")
    db.run("INSERT INTO merchants (name, category_id) SELECT 'misc', id FROM categories WHERE name = 'Other'")
    moved = tools.recategorize_others(db)
    assert moved == [{"merchant": "Shenoy Cold Drink", "category": "Food Delivery"}]


def test_plain_english_entry_saves_with_today(db):
    uid = db.one("INSERT INTO users (cognito_sub, role) VALUES ('p1', 'customer') RETURNING id")["id"]
    fields = rules.rules_extract("I paid Rs 500 to Sai Kirana")
    out = tools.save_transaction(db, uid, fields, confidence=0.9)
    row = db.one("SELECT amount, txn_date FROM transactions WHERE id = :i", i=out["id"])
    assert row["amount"] == 500 and out["category"] == "Groceries"


def test_received_into_my_account_number():
    out = rules.rules_extract("I got 500000 from Archit to my account number 50067677899")
    assert (out["txn_type"], out["amount"], out["merchant"], out["account_last4"]) == ("credit", 500000, "Archit", "7899")


def test_spent_on_something_becomes_the_payee():
    out = rules.rules_extract("SPENT rs 54500 ON PERSONAL INSURANCE")
    assert (out["txn_type"], out["amount"], out["merchant"]) == ("debit", 54500, "PERSONAL INSURANCE")
    assert tools.category_for_name(out["merchant"])[0] == "Insurance"


def test_customer_can_choose_another_category(db):
    uid = db.one("INSERT INTO users (cognito_sub, role) VALUES ('p2', 'customer') RETURNING id")["id"]
    out = tools.save_transaction(db, uid, {"amount": 300, "merchant": "Swiggy", "category": "Groceries"}, 0.9)
    assert out["category"] == "Groceries"
    from app import qa
    total = qa.CustomerTools(db, uid).spend_total(start_date=(dt.date.today() - dt.timedelta(days=5)).isoformat(),
                                                    end_date=(dt.date.today() + dt.timedelta(days=1)).isoformat(),
                                                    category="Groceries")
    assert total["total"] == 300
    # the payee itself keeps its own category for everyone else
    assert tools.categorize_merchant(db, "Swiggy")["category"] == "Food Delivery"


def test_entry_with_no_payee_can_still_have_a_category(db):
    uid = db.one("INSERT INTO users (cognito_sub, role) VALUES ('p3', 'customer') RETURNING id")["id"]
    out = tools.save_transaction(db, uid, {"amount": 50, "category": "Personal Care", "account_last4": "556"}, 0.9)
    assert out["category"] == "Personal Care"


def test_unknown_category_is_refused(db):
    uid = db.one("INSERT INTO users (cognito_sub, role) VALUES ('p4', 'customer') RETURNING id")["id"]
    with pytest.raises(ValueError):
        tools.save_transaction(db, uid, {"amount": 50, "merchant": "Swiggy", "category": "Spaceships"}, 0.9)


def test_categories_list_ends_with_other(db):
    cats = tools.list_categories(db)
    assert cats[-1] == "Other" and "Groceries" in cats and len(cats) == 20
