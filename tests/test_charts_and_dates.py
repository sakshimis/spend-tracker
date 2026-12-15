"""Charts under Ask answers, and plain-English dates (today / yesterday) on Add SMS."""
import datetime as dt

from app import nlp, qa, rules, tools
from tests.conftest import add_txn, make_user
from tests.test_agent import FakeBedrock, final, tool_use

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def ist_today():
    return dt.datetime.now(IST).date()


# ---------------- today / yesterday on Add SMS ----------------

def test_yesterday_becomes_a_real_date_in_the_form():
    out = tools.extract_entities("Got 500 rupees from Priya yesterday")
    assert out["date"] == (ist_today() - dt.timedelta(days=1)).strftime("%d-%m-%Y")
    assert out["date_text"] == "yesterday"          # kept so the app can highlight the word


def test_today_and_day_before_yesterday():
    assert tools.extract_entities("paid 200 to ramesh today")["date"] == ist_today().strftime("%d-%m-%Y")
    two_days = (ist_today() - dt.timedelta(days=2)).strftime("%d-%m-%Y")
    assert tools.extract_entities("paid 120 to chaiwala day before yesterday")["date"] == two_days


def test_a_written_date_in_a_bank_sms_is_left_alone():
    out = tools.extract_entities("Rs.649 spent on ICICI Bank Card XX4410 at ZOMATO on 07/12/2026.")
    assert out["date"] == "07/12/2026"
    assert "date_text" not in out


def test_rules_win_over_the_model_for_yesterday(monkeypatch):
    """The model only learned bank SMS dates; if it guesses a wrong span, 'yesterday' still decides."""
    monkeypatch.setattr(nlp, "available", lambda kind: True)
    monkeypatch.setattr(nlp, "read_sms", lambda text: {
        "amount": 500.0, "merchant": "Priya", "date": "500", "account_last4": None,
        "scores": {"amount": 0.9, "merchant": 0.9, "date": 0.4}})
    out = tools.extract_entities("Got 500 rupees from Priya yesterday")
    assert out["date"] == (ist_today() - dt.timedelta(days=1)).strftime("%d-%m-%Y")


def test_the_shown_date_saves_as_that_date():
    assert rules.parse_date("14-12-2026") == dt.date(2026, 12, 14)
    assert rules.parse_date("aaj", today=dt.date(2026, 12, 15)) == dt.date(2026, 12, 15)


# ---------------- charts ----------------

TODAY = dt.date(2026, 12, 15)


def me(db):
    uid = make_user(db, "chart-user")
    add_txn(db, uid, "Swiggy", 450, dt.date(2026, 12, 14))
    add_txn(db, uid, "Blinkit", 1200, dt.date(2026, 12, 14))
    add_txn(db, uid, "Uber", 300, dt.date(2026, 12, 12))
    return uid


def test_spend_by_day_fills_every_day(db):
    uid = me(db)
    out = qa.CustomerTools(db, uid).spend_by_day("2026-12-10", "2026-12-14")
    assert [d["total"] for d in out["days"]] == [0.0, 0.0, 300.0, 0.0, 1650.0]
    assert out["grand_total"] == 1950.0


def test_spend_by_day_has_a_limit(db):
    uid = me(db)
    try:
        qa.CustomerTools(db, uid).spend_by_day("2026-01-01", "2026-12-14")
    except ValueError as exc:
        assert "at most" in str(exc)
    else:
        raise AssertionError("expected a ValueError")


def test_graph_of_yesterday_is_drawn_from_the_tool_result(db):
    uid = me(db)
    br = FakeBedrock([
        tool_use(("list_transactions", {"start_date": "2026-12-14", "end_date": "2026-12-14"})),
        final("Yesterday you made 2 payments; the chart shows each one."),
    ])
    out = qa.ask(db, uid, "customer", "show me the graph for yesterday", bedrock=br, today=TODAY)
    chart = out["chart"]
    assert chart["kind"] == "rows"
    assert sorted(i["value"] for i in chart["items"]) == [450.0, 1200.0]   # from the database, not the text
    assert "Graphs and charts" in br.requests[0]["system"][0]["text"]


def test_no_chart_unless_asked(db):
    uid = me(db)
    br = FakeBedrock([
        tool_use(("spend_by_category", {"start_date": "2026-12-01", "end_date": "2026-12-15"})),
        final("You spent ₹1,950.00 this month."),
    ])
    out = qa.ask(db, uid, "customer", "how much did I spend this month", bedrock=br, today=TODAY)
    assert out["chart"] is None


def test_tomorrow_gets_no_chart(db):
    uid = me(db)
    br = FakeBedrock([final("Tomorrow hasn't happened yet, so there is no spending to show.")])
    out = qa.ask(db, uid, "customer", "show me the graph for tomorrow", bedrock=br, today=TODAY)
    assert out["chart"] is None
    assert out["tool_calls"] == []


def test_chart_kinds():
    by_day = qa.build_chart("graph please", [{"name": "spend_by_day", "input": {}, "output": {
        "start_date": "2026-12-13", "end_date": "2026-12-14", "category": None, "grand_total_display": "₹10.00",
        "days": [{"date": "2026-12-13", "total": 0.0, "total_display": "₹0.00", "transactions": 0},
                 {"date": "2026-12-14", "total": 10.0, "total_display": "₹10.00", "transactions": 1}]}}])
    assert by_day["kind"] == "columns" and by_day["items"][1]["label"] == "14 Dec"
    compare = qa.build_chart("chart this", [{"name": "compare_periods", "input": {}, "output": {
        "first_period": "Nov", "second_period": "Dec", "change_display": "₹5.00", "category": None,
        "first_total": 5.0, "second_total": 10.0, "first_total_display": "₹5.00", "second_total_display": "₹10.00",
        "by_category": []}}])
    assert compare["kind"] == "compare" and compare["legend"] == ["Nov", "Dec"]
    empty = qa.build_chart("graph", [{"name": "spend_by_day", "input": {}, "output": {
        "start_date": "a", "end_date": "b", "category": None, "grand_total_display": "₹0.00",
        "days": [{"date": "2026-12-16", "total": 0.0, "total_display": "₹0.00", "transactions": 0}]}}])
    assert empty is None                     # nothing to draw
