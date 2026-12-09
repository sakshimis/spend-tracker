import datetime as dt

import pytest

from app import tools
from tests.conftest import add_txn, make_user


# ---------- extract_entities (rule-based placeholder until the BERT model is ready) ----------

@pytest.mark.parametrize("sms, amount, merchant, date, account", [
    ("Rs.450.00 debited from A/c XX1234 on 24-Nov-26 to VPA swiggy@ybl (UPI Ref 6338)",
     450.0, "swiggy@ybl", "24-Nov-26", "1234"),
    ("INR 1,299.00 spent on HDFC Bank Card XX9876 at AMAZON on 2026-11-20.",
     1299.0, "AMAZON", "2026-11-20", "9876"),
    ("Your a/c no. XXXXXX5521 is debited for Rs 220 on 03/11/2026 and credited to Uber (UPI Ref No 1234).",
     220.0, "Uber", "03/11/2026", "5521"),
    ("Sent ₹85.50 from Kotak Bank AC X4410 to blinkit@ybl on 21-11-26.",
     85.5, "blinkit@ybl", "21-11-26", "4410"),
])
def test_extract_entities_finds_all_four_fields(sms, amount, merchant, date, account):
    out = tools.extract_entities(sms)
    assert out["amount"] == amount
    assert out["merchant"] == merchant
    assert out["date"] == date
    assert out["account_last4"] == account
    assert out["txn_type"] == "debit"
    assert 0 < out["confidence"] <= 1


def test_extract_entities_marks_credit():
    out = tools.extract_entities("Rs 5,000.00 credited to A/c XX1234 on 01-Dec-26 by NEFT from ACME PAYROLL.")
    assert out["txn_type"] == "credit"
    assert out["amount"] == 5000.0


def test_extract_entities_low_confidence_when_fields_missing():
    out = tools.extract_entities("Hello, your OTP is 123456")
    assert out["amount"] is None
    assert out["confidence"] < 0.7


# ---------- classify_sentiment (keyword placeholder until the BERT model is ready) ----------

@pytest.mark.parametrize("text, sentiment, regret", [
    ("didn't need this", "negative", True),
    ("total waste of money", "negative", True),
    ("bekaar kharcha", "negative", True),
    ("great dinner with family, worth it", "positive", False),
    ("monthly rent", "neutral", False),
])
def test_classify_sentiment(text, sentiment, regret):
    out = tools.classify_sentiment(text)
    assert out["sentiment"] == sentiment
    assert out["impulse_or_regret"] is regret
    assert 0 < out["confidence"] <= 1


# ---------- categorize_merchant ----------

def test_categorize_known_merchant_by_name_or_vpa(db):
    assert tools.categorize_merchant(db, "SWIGGY")["category"] == "Food Delivery"
    assert tools.categorize_merchant(db, "zepto@icici")["category"] == "Groceries"


def test_categorize_new_merchant_by_keyword_and_remembers_it(db):
    out = tools.categorize_merchant(db, "Sharma Medical Store")
    assert out["category"] == "Health"
    again = tools.categorize_merchant(db, "sharma medical store")
    assert again["merchant_id"] == out["merchant_id"]


def test_categorize_unknown_merchant_goes_to_other(db):
    assert tools.categorize_merchant(db, "XYZ Enterprises")["category"] == "Other"


# ---------- save_transaction and add_note ----------

def test_save_transaction_sends_low_confidence_to_review(db):
    uid = make_user(db, "c1")
    fields = {"amount": 450.0, "merchant": "swiggy@ybl", "date": "24-Nov-26",
              "account_last4": "1234", "txn_type": "debit"}
    ok = tools.save_transaction(db, uid, fields, confidence=0.95)
    review = tools.save_transaction(db, uid, {**fields, "amount": 99.0}, confidence=0.40)
    assert ok["status"] == "confirmed"
    assert review["status"] == "needs_review"
    row = db.one("SELECT amount, txn_date FROM transactions WHERE id = :i", i=ok["id"])
    assert row["amount"] == 450.0
    assert row["txn_date"] == dt.date(2026, 11, 24)


def test_add_note_classifies_and_stores(db):
    uid = make_user(db, "c1")
    tid = add_txn(db, uid, "Swiggy", 300, dt.date(2026, 11, 24))
    out = tools.add_note(db, uid, tid, "didn't need this")
    assert out["sentiment"] == "negative" and out["impulse_or_regret"] is True
    assert db.one("SELECT count(*) AS n FROM notes")["n"] == 1


def test_add_note_refuses_someone_elses_transaction(db):
    owner = make_user(db, "owner")
    other = make_user(db, "other")
    tid = add_txn(db, owner, "Swiggy", 300, dt.date(2026, 11, 24))
    with pytest.raises(PermissionError):
        tools.add_note(db, other, tid, "not mine")


# ---------- customer dashboard ----------

def test_customer_dashboard_shows_only_own_spend(db):
    me = make_user(db, "me")
    other = make_user(db, "other")
    add_txn(db, me, "Swiggy", 300, dt.date(2026, 11, 5), note="didn't need this", sentiment="negative", regret=True)
    add_txn(db, me, "Swiggy", 100, dt.date(2026, 11, 6))
    add_txn(db, me, "Uber", 250, dt.date(2026, 11, 7))
    add_txn(db, other, "Swiggy", 9999, dt.date(2026, 11, 5))
    out = tools.customer_dashboard(db, me, "2026-11")
    by_cat = {c["category"]: c for c in out["categories"]}
    assert out["total_spend"] == 650.0
    assert by_cat["Food Delivery"]["spend"] == 400.0
    assert by_cat["Food Delivery"]["regret_spend_share_pct"] == 75.0
    assert by_cat["Travel"]["spend"] == 250.0


# ---------- analyst tools: anonymised, groups of at least 20 ----------

W48 = "2026-W48"


def test_spend_summary_hides_small_groups(crowd):
    out = tools.spend_summary(crowd, W48)
    cats = {c["category"]: c for c in out["categories"]}
    assert set(cats) == {"Food Delivery", "Travel"}          # Shopping (3 users) hidden
    assert cats["Food Delivery"]["total_spend"] == 10000.0   # 25 x 400
    assert cats["Food Delivery"]["users"] == 25
    assert cats["Travel"]["total_spend"] == 5000.0
    assert out["hidden_small_groups"] == 1
    assert cats["Food Delivery"]["total_spend_display"] == "₹10,000.00"
    assert cats["Food Delivery"]["avg_spend_per_user_display"] == "₹400.00"


def test_sentiment_trends(crowd):
    out = tools.sentiment_trends(crowd, W48)
    food = {c["category"]: c for c in out["categories"]}["Food Delivery"]
    assert food["notes"] == 25
    assert food["negative_pct"] == 40.0
    assert food["regret_pct"] == 40.0


def test_spend_change_vs_previous_week(crowd):
    out = tools.spend_change(crowd, W48)
    food = {c["category"]: c for c in out["categories"]}["Food Delivery"]
    assert food["previous_week_spend"] == 5000.0
    assert food["this_week_spend"] == 10000.0
    assert food["change_pct"] == 100.0
    assert food["this_week_spend_display"] == "₹10,000.00"
    assert food["previous_week_spend_display"] == "₹5,000.00"


def test_analyst_tools_never_return_individual_rows(crowd):
    for fn in (tools.spend_summary, tools.sentiment_trends, tools.spend_change):
        text = str(fn(crowd, W48))
        assert "crowd-" not in text and "user_id" not in text


def test_customer_transactions_for_a_month(db):
    me = make_user(db, "me")
    other = make_user(db, "other")
    t1 = add_txn(db, me, "Swiggy", 300, dt.date(2026, 11, 5), note="didn't need this", sentiment="negative", regret=True)
    add_txn(db, me, "Uber", 250, dt.date(2026, 11, 7))
    add_txn(db, me, "Uber", 99, dt.date(2026, 10, 7))
    add_txn(db, other, "Swiggy", 9999, dt.date(2026, 11, 5))
    out = tools.customer_transactions(db, me, "2026-11")
    assert [t["merchant"] for t in out["transactions"]] == ["Uber", "Swiggy"]
    swiggy = out["transactions"][1]
    assert swiggy["id"] == t1 and swiggy["note"] == "didn't need this" and swiggy["sentiment"] == "negative"
    assert swiggy["date"] == "2026-11-05"


def test_same_sms_saved_twice_is_rejected_as_duplicate(db):
    uid = make_user(db, "c1")
    fields = {"amount": 450.0, "merchant": "swiggy@ybl", "date": "24-Nov-26",
              "account_last4": "1234", "txn_type": "debit"}
    tools.save_transaction(db, uid, fields, confidence=0.95)
    with pytest.raises(tools.DuplicateTransaction):
        tools.save_transaction(db, uid, fields, confidence=0.95)
    assert db.one("SELECT count(*) AS n FROM transactions")["n"] == 1
    # a genuinely repeated purchase can still be saved on purpose
    tools.save_transaction(db, uid, {**fields, "allow_duplicate": True}, confidence=0.95)
    assert db.one("SELECT count(*) AS n FROM transactions")["n"] == 2
