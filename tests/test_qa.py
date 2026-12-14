"""Plain-English questions answered by the LLM agent, with every number coming from tools."""
import datetime as dt
import json

import pytest

from app import qa
from tests.conftest import add_txn, make_user
from tests.test_agent import FakeBedrock, final, tool_use

TODAY = dt.date(2026, 12, 8)


@pytest.fixture()
def me(db):
    """One customer with October and November spending, plus a stranger with big spends."""
    uid = make_user(db, "me")
    add_txn(db, uid, "Swiggy", 450, dt.date(2026, 10, 3), note="didn't need this", sentiment="negative", regret=True)
    add_txn(db, uid, "Zomato", 550, dt.date(2026, 10, 18), note="great dinner", sentiment="positive", regret=False)
    add_txn(db, uid, "Blinkit", 1200, dt.date(2026, 10, 20))
    add_txn(db, uid, "Uber", 300, dt.date(2026, 10, 25))
    add_txn(db, uid, "Swiggy", 800, dt.date(2026, 11, 2))
    add_txn(db, uid, "Amazon", 2500, dt.date(2026, 11, 15), note="impulse buy on sale", sentiment="negative", regret=True)
    stranger = make_user(db, "stranger")
    add_txn(db, stranger, "Swiggy", 99999, dt.date(2026, 10, 5))
    return uid


def tools_for(db, uid):
    return qa.CustomerTools(db, uid)


# ---------------- customer tools ----------------

def test_spend_total_for_a_category_and_month(db, me):
    out = tools_for(db, me).spend_total(start_date="2026-10-01", end_date="2026-10-31", category="Food Delivery")
    assert out["total"] == 1000.0
    assert out["transactions"] == 2
    assert out["total_display"] == "₹1,000.00"


def test_spend_total_ignores_other_customers(db, me):
    out = tools_for(db, me).spend_total(start_date="2026-10-01", end_date="2026-10-31")
    assert out["total"] == 2500.0


def test_category_names_are_forgiving(db, me):
    t = tools_for(db, me)
    assert t.spend_total(start_date="2026-10-01", end_date="2026-10-31", category="food delivery")["total"] == 1000.0
    assert t.spend_total(start_date="2026-10-01", end_date="2026-10-31", category="groceries")["total"] == 1200.0


def test_unknown_category_lists_the_valid_ones(db, me):
    with pytest.raises(ValueError) as err:
        tools_for(db, me).spend_total(start_date="2026-10-01", end_date="2026-10-31", category="Pets")
    assert "Food Delivery" in str(err.value)


def test_merchant_filter(db, me):
    out = tools_for(db, me).spend_total(start_date="2026-10-01", end_date="2026-11-30", merchant="swiggy")
    assert out["total"] == 1250.0


@pytest.mark.parametrize("start, end", [("2026-10-31", "2026-10-01"), ("October", "2026-10-31"), ("2020-01-01", "2026-10-31")])
def test_bad_dates_rejected(db, me, start, end):
    with pytest.raises(ValueError):
        tools_for(db, me).spend_total(start_date=start, end_date=end)


def test_spend_by_category(db, me):
    out = tools_for(db, me).spend_by_category(start_date="2026-10-01", end_date="2026-10-31")
    cats = [(c["category"], c["total"]) for c in out["categories"]]
    assert cats[0] == ("Groceries", 1200.0)
    assert ("Food Delivery", 1000.0) in cats
    assert out["grand_total"] == 2500.0


def test_top_merchants(db, me):
    out = tools_for(db, me).top_merchants(start_date="2026-10-01", end_date="2026-11-30", limit=2)
    assert [m["merchant"] for m in out["merchants"]] == ["Amazon", "Swiggy"]


def test_compare_periods_works_out_the_change(db, me):
    out = tools_for(db, me).compare_periods(
        first_start="2026-10-01", first_end="2026-10-31",
        second_start="2026-11-01", second_end="2026-11-30", category="Food Delivery")
    assert out["first_total"] == 1000.0
    assert out["second_total"] == 800.0
    assert out["change"] == -200.0
    assert out["change_pct"] == -20.0


def test_list_transactions_newest_first_and_limited(db, me):
    out = tools_for(db, me).list_transactions(start_date="2026-10-01", end_date="2026-11-30", limit=3)
    assert len(out["transactions"]) == 3
    assert out["transactions"][0]["merchant"] == "Amazon"
    assert out["transactions"][0]["date"] == "2026-11-15"


def test_mood_summary(db, me):
    out = tools_for(db, me).mood_summary(start_date="2026-10-01", end_date="2026-11-30")
    assert out["notes"] == 3
    assert out["regret_notes"] == 2
    assert out["regret_spend"] == 2950.0
    assert "didn't need" not in json.dumps(out)       # note text is never sent to the LLM


def test_mood_summary_lists_the_regret_purchases_newest_first(db, me):
    out = tools_for(db, me).mood_summary(start_date="2026-10-01", end_date="2026-11-30")
    assert out["regret_purchases"] == [
        {"date": "2026-11-15", "merchant": "Amazon", "category": "Shopping",
         "amount": 2500.0, "amount_display": "₹2,500.00"},
        {"date": "2026-10-03", "merchant": "Swiggy", "category": "Food Delivery",
         "amount": 450.0, "amount_display": "₹450.00"},
    ]
    assert "impulse buy" not in json.dumps(out)       # still no note text


def test_compare_periods_breaks_the_change_down_by_category_on_the_same_dates(db, me):
    out = tools_for(db, me).compare_periods(
        first_start="2026-10-01", first_end="2026-10-31",
        second_start="2026-11-01", second_end="2026-11-30")
    cats = {c["category"]: c for c in out["by_category"]}
    assert cats["Shopping"]["first_total"] == 0.0 and cats["Shopping"]["second_total"] == 2500.0
    assert cats["Shopping"]["change_display"] == "₹2,500.00"
    assert cats["Groceries"]["change"] == -1200.0
    assert out["by_category"][0]["category"] == "Shopping"     # biggest move first


def test_compare_periods_flags_periods_of_different_length(db, me):
    out = tools_for(db, me).compare_periods(
        first_start="2026-10-01", first_end="2026-10-31",
        second_start="2026-11-01", second_end="2026-11-09")
    assert out["first_days"] == 31 and out["second_days"] == 9
    assert out["like_for_like"] is False
    assert "same number of days" in out["note"]


def test_compare_periods_of_similar_length_is_like_for_like(db, me):
    out = tools_for(db, me).compare_periods(
        first_start="2026-10-01", first_end="2026-10-31",
        second_start="2026-11-01", second_end="2026-11-30")
    assert out["like_for_like"] is True
    assert "note" not in out


def test_prompts_fix_the_currency_and_fair_comparisons():
    assert "₹" in qa._CUSTOMER_PROMPT and "₹" in qa._ANALYST_PROMPT
    assert "same number of days" in qa._CUSTOMER_PROMPT


def test_budget_status(db, me):
    cat = db.one("SELECT id FROM categories WHERE name = 'Food Delivery'")["id"]
    db.run("INSERT INTO budgets (user_id, category_id, monthly_limit) VALUES (:u, :c, 1500)", u=me, c=cat)
    out = tools_for(db, me).budget_status(month="2026-10")
    food = out["budgets"][0]
    assert food["category"] == "Food Delivery"
    assert food["spent"] == 1000.0 and food["remaining"] == 500.0 and food["used_pct"] == 66.7


# ---------------- the agent ----------------

def test_answers_a_plain_english_question_with_tools(db, me):
    br = FakeBedrock([
        tool_use(("spend_total", {"start_date": "2026-10-01", "end_date": "2026-10-31", "category": "Food Delivery"})),
        final("You spent ₹1,000.00 on food delivery in October."),
    ])
    out = qa.ask(db, me, "customer", "How much did I spend on food delivery in October?", bedrock=br, today=TODAY)
    assert out["answer"] == "You spent ₹1,000.00 on food delivery in October."
    assert out["cached"] is False
    assert out["tool_calls"][0]["output"]["total"] == 1000.0
    system = br.requests[0]["system"][0]["text"]
    assert "2026-12-08" in system                       # the model knows today's date for "last month"


def test_model_cannot_reach_another_users_data(db, me):
    br = FakeBedrock([
        tool_use(("spend_total", {"start_date": "2026-10-01", "end_date": "2026-10-31", "user_id": 2})),
        final("done"),
    ])
    out = qa.ask(db, me, "customer", "How much did everyone spend?", bedrock=br, today=TODAY)
    assert out["tool_calls"][0]["output"]["total"] == 2500.0   # still only my data


def test_tool_errors_go_back_to_the_model(db, me):
    br = FakeBedrock([
        tool_use(("spend_total", {"start_date": "2026-10-01", "end_date": "2026-10-31", "category": "Pets"})),
        final("I don't track a Pets category."),
    ])
    qa.ask(db, me, "customer", "pet spending in october?", bedrock=br, today=TODAY)
    result = br.requests[1]["messages"][-1]["content"][0]["toolResult"]
    assert result["status"] == "error"
    assert "Food Delivery" in result["content"][0]["text"]


def test_same_question_is_answered_from_cache(db, me):
    q = "How much did I spend on food delivery in October?"
    qa.ask(db, me, "customer", q, bedrock=FakeBedrock([final("first")]), today=TODAY)
    out = qa.ask(db, me, "customer", "  how much did I spend on FOOD delivery in october ", bedrock=FakeBedrock([]), today=TODAY)
    assert out["answer"] == "first" and out["cached"] is True


def test_new_transaction_invalidates_the_cache(db, me):
    q = "What did I spend in November?"
    qa.ask(db, me, "customer", q, bedrock=FakeBedrock([final("old answer")]), today=TODAY)
    add_txn(db, me, "Uber", 100, dt.date(2026, 11, 20))
    out = qa.ask(db, me, "customer", q, bedrock=FakeBedrock([final("new answer")]), today=TODAY)
    assert out["answer"] == "new answer"


def test_cache_is_per_user(db, me):
    other = make_user(db, "other")
    qa.ask(db, me, "customer", "total spend?", bedrock=FakeBedrock([final("mine")]), today=TODAY)
    out = qa.ask(db, other, "customer", "total spend?", bedrock=FakeBedrock([final("theirs")]), today=TODAY)
    assert out["answer"] == "theirs"


def test_customer_and_analyst_get_different_tools(db, me):
    br = FakeBedrock([final("x")])
    qa.ask(db, me, "customer", "q1", bedrock=br, today=TODAY)
    names = {t["toolSpec"]["name"] for t in br.requests[0]["toolConfig"]["tools"]}
    assert {"spend_total", "compare_periods", "mood_summary"} <= names
    assert "spend_summary" not in names

    analyst = make_user(db, "an", role="analyst")
    br2 = FakeBedrock([final("y")])
    qa.ask(db, analyst, "analyst", "q2", bedrock=br2, today=TODAY)
    names2 = {t["toolSpec"]["name"] for t in br2.requests[0]["toolConfig"]["tools"]}
    assert {"spend_summary", "sentiment_trends", "spend_change", "category_spend_all"} <= names2
    assert "spend_total" not in names2


def test_analyst_period_tool_is_anonymised(crowd):
    analyst = make_user(crowd, "an", role="analyst")
    t = qa.AnalystTools(crowd)
    out = t.category_spend_all(start_date="2026-11-23", end_date="2026-11-29")
    cats = {c["category"] for c in out["categories"]}
    assert cats == {"Food Delivery", "Travel"}               # Shopping (3 customers) hidden


@pytest.mark.parametrize("question", ["", "   ", "x" * 501])
def test_question_length_checked(db, me, question):
    with pytest.raises(ValueError):
        qa.ask(db, me, "customer", question, bedrock=FakeBedrock([]), today=TODAY)


def test_food_covers_delivery_and_groceries_with_split(db):
    me = make_user(db, "food-test")
    add_txn(db, me, "Swiggy", 400, "2026-11-05")
    add_txn(db, me, "BigBasket", 600, "2026-11-06")
    out = tools_for(db, me).spend_total(start_date="2026-11-01", end_date="2026-11-30", category="food")
    assert out["category"] == "Food Delivery + Groceries"
    assert out["total"] == 1000.0 and out["transactions"] == 2
    assert {s["category"]: s["total"] for s in out["split"]} == {"Food Delivery": 400.0, "Groceries": 600.0}


def test_answer_cache_misses_after_new_transaction(db):
    me = make_user(db, "food-test")
    add_txn(db, me, "Swiggy", 400, "2026-11-05")
    before = qa._data_version(db, "customer", me)
    add_txn(db, me, "Swiggy", 100, "2026-11-07")
    assert qa._data_version(db, "customer", me) != before


# ---------------- conversation and trace ----------------

def test_follow_up_question_gets_the_earlier_turns(db, me):
    history = [{"q": "How much did I spend on food delivery in October?", "a": "You spent ₹1,000.00."}]
    br = FakeBedrock([
        tool_use(("spend_total", {"start_date": "2026-11-01", "end_date": "2026-11-30", "category": "Food Delivery"})),
        final("In November you spent ₹0.00 on food delivery."),
    ])
    out = qa.ask(db, me, "customer", "And in November?", bedrock=br, today=TODAY, history=history)
    msgs = br.requests[0]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    assert msgs[0]["content"][0]["text"].startswith("How much did I spend")
    assert msgs[2]["content"][0]["text"] == "And in November?"
    assert "follow-up" in br.requests[0]["system"][0]["text"]
    assert out["turns_remembered"] == 1


def test_history_is_trimmed_and_bad_turns_dropped():
    turns = [{"q": f"q{i}", "a": f"a{i}"} for i in range(10)] + [{"q": "no answer"}, "junk"]
    kept = qa.clean_history(turns)
    assert [t["q"] for t in kept] == ["q6", "q7", "q8", "q9"]
    assert qa.clean_history([{"q": "x" * 5000, "a": "y"}])[0]["q"] == "x" * qa.MAX_HISTORY_CHARS


def test_same_words_in_a_different_conversation_are_not_served_from_cache(db, me):
    qa.ask(db, me, "customer", "And in November?", bedrock=FakeBedrock([final("about food")]), today=TODAY,
           history=[{"q": "food in October?", "a": "₹1,000"}])
    out = qa.ask(db, me, "customer", "And in November?", bedrock=FakeBedrock([final("about travel")]), today=TODAY,
                 history=[{"q": "travel in October?", "a": "₹500"}])
    assert out["answer"] == "about travel" and out["cached"] is False


def test_trace_shows_every_step(db, me):
    br = FakeBedrock([
        tool_use(("spend_total", {"start_date": "2026-10-01", "end_date": "2026-10-31", "category": "Pets"})),
        tool_use(("spend_total", {"start_date": "2026-10-01", "end_date": "2026-10-31"})),
        final("You spent ₹2,500.00 in October."),
    ])
    out = qa.ask(db, me, "customer", "October spend?", bedrock=br, today=TODAY)
    steps = [(s["step"], s.get("name") or s.get("decision")) for s in out["trace"]]
    assert steps == [("start", None), ("model", "call tools"), ("tool", "spend_total"), ("model", "call tools"),
                     ("tool", "spend_total"), ("model", "write the answer")]
    assert out["trace"][0]["data_scope"] == "only your own transactions"
    assert out["trace"][2]["ok"] is False and "Pets" in out["trace"][2]["error"]
    assert all(isinstance(s["ms"], int) for s in out["trace"] if s["step"] != "start")
