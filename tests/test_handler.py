import json

import pytest

from app import handler
from tests.test_agent import FakeBedrock, final


def event(method, path, groups=None, sub="sub-customer-1", body=None, query=None):
    claims = {"sub": sub, "email": f"{sub}@example.com"}
    if groups is not None:
        claims["cognito:groups"] = groups
    return {
        "version": "2.0",
        "routeKey": f"{method} {path}",
        "rawPath": path,
        "requestContext": {"http": {"method": method, "path": path},
                           "authorizer": {"jwt": {"claims": claims}}},
        "queryStringParameters": query or {},
        "body": json.dumps(body) if body is not None else None,
    }


@pytest.fixture()
def app(crowd, monkeypatch):
    monkeypatch.setattr(handler, "get_db", lambda: crowd)
    monkeypatch.setattr(handler, "get_bedrock", lambda: FakeBedrock([final("Summary text.")]))
    return handler


def call(app, ev):
    res = app.lambda_handler(ev, None)
    return res["statusCode"], json.loads(res["body"])


def test_customer_cannot_see_trends(app):
    code, body = call(app, event("GET", "/trends/spend", query={"week": "2026-W48"}))
    assert code == 403


def test_analyst_sees_trends(app):
    code, body = call(app, event("GET", "/trends/spend", groups="[analyst]", sub="an1",
                                 query={"week": "2026-W48"}))
    assert code == 200
    assert {c["category"] for c in body["categories"]} == {"Food Delivery", "Travel"}


def test_groups_claim_accepts_plain_string(app):
    code, _ = call(app, event("GET", "/trends/sentiment", groups="admin", sub="ad1",
                              query={"week": "2026-W48"}))
    assert code == 200


def test_analyst_weekly_summary(app):
    code, body = call(app, event("POST", "/insights/weekly", groups="[analyst]", sub="an1",
                                 body={"week": "2026-W48"}))
    assert code == 200
    assert body["summary"] == "Summary text."


def test_customer_cannot_run_agent(app):
    code, _ = call(app, event("POST", "/insights/weekly", body={"week": "2026-W48"}))
    assert code == 403


def test_customer_flow_parse_save_note_dashboard(app):
    sms = "Rs.450.00 debited from A/c XX1234 on 24-Nov-26 to VPA swiggy@ybl (UPI Ref 6338)"
    code, preview = call(app, event("POST", "/sms/parse", sub="new-customer", body={"sms": sms}))
    assert code == 200 and preview["amount"] == 450.0 and preview["category"] == "Food Delivery"

    code, saved = call(app, event("POST", "/transactions", sub="new-customer", body=preview))
    assert code == 201

    code, note = call(app, event("POST", f"/transactions/{saved['id']}/note", sub="new-customer",
                                 body={"text": "didn't need this"}))
    assert code == 201 and note["sentiment"] == "negative"

    code, dash = call(app, event("GET", "/me/dashboard", sub="new-customer", query={"month": "2026-11"}))
    assert code == 200 and dash["total_spend"] == 450.0


def test_parse_does_not_save(app, crowd):
    before = crowd.one("SELECT count(*) AS n FROM transactions")["n"]
    call(app, event("POST", "/sms/parse", body={"sms": "Rs 100 debited from A/c XX1111 on 01-12-26 to Uber"}))
    assert crowd.one("SELECT count(*) AS n FROM transactions")["n"] == before


def test_admin_review_queue(app):
    call(app, event("POST", "/transactions", sub="c9",
                    body={"amount": 99, "merchant": "Unknown Shop", "date": "01-12-26",
                          "account_last4": "1111", "txn_type": "debit", "confidence": 0.3}))
    code, body = call(app, event("GET", "/admin/review-queue", groups="[admin]", sub="ad1"))
    assert code == 200 and len(body["items"]) == 1
    code, _ = call(app, event("GET", "/admin/review-queue", groups="[analyst]", sub="an1"))
    assert code == 403


def test_bad_input_is_400_not_500(app):
    code, body = call(app, event("GET", "/trends/spend", groups="[analyst]", sub="an1",
                                 query={"week": "not-a-week"}))
    assert code == 400 and "week" in body["error"].lower()
    code, _ = call(app, event("POST", "/sms/parse", body={}))
    assert code == 400


def test_missing_identity_is_401(app):
    ev = event("GET", "/me/dashboard")
    ev["requestContext"]["authorizer"] = {}
    code, _ = call(app, ev)
    assert code == 401


def test_unknown_route_is_404(app):
    code, _ = call(app, event("GET", "/nope"))
    assert code == 404


def test_customer_can_ask_a_question(app):
    code, body = call(app, event("POST", "/ask", sub="crowd-1", body={"question": "What did I spend last week?"}))
    assert code == 200
    assert body["answer"] == "Summary text."
    assert "elapsed_ms" in body


def test_ask_accepts_conversation_history(app):
    hist = [{"q": "What did I spend last week?", "a": "Summary text."}]
    code, body = call(app, event("POST", "/ask", sub="crowd-1", body={"question": "And the week before?", "history": hist}))
    assert code == 200 and body["turns_remembered"] == 1
    code, _ = call(app, event("POST", "/ask", sub="crowd-1", body={"question": "x", "history": "not a list"}))
    assert code == 400


def test_ask_needs_a_question(app):
    code, body = call(app, event("POST", "/ask", body={}))
    assert code == 400


def test_customer_transactions_route(app):
    code, body = call(app, event("GET", "/me/transactions", sub="crowd-1", query={"month": "2026-11"}))
    assert code == 200 and len(body["transactions"]) == 3   # W47 and W48 both fall in November


def test_duplicate_save_returns_409(app):
    body = {"amount": 120, "merchant": "Uber", "date": "01-12-26", "account_last4": "1111",
            "txn_type": "debit", "confidence": 0.9}
    assert call(app, event("POST", "/transactions", sub="dup", body=body))[0] == 201
    code, res = call(app, event("POST", "/transactions", sub="dup", body=body))
    assert code == 409 and "already" in res["error"]


def test_get_db_retries_while_the_database_wakes_up(monkeypatch):
    """Neon's free tier sleeps when idle; the first connection after that can time out."""
    import pg8000
    from app import db as dbmod
    attempts, slept = [], []

    def flaky_connect():
        attempts.append(1)
        if len(attempts) < 3:
            raise pg8000.exceptions.InterfaceError("network error")
        return object()

    monkeypatch.setattr(handler, "_db", None)
    monkeypatch.setattr(dbmod, "connect", flaky_connect)
    monkeypatch.setattr(handler.time, "sleep", slept.append)
    assert handler.get_db() is not None
    assert len(attempts) == 3 and len(slept) == 2
    monkeypatch.setattr(handler, "_db", None)


def test_get_db_gives_up_after_a_few_tries(monkeypatch):
    import pg8000
    from app import db as dbmod

    def down():
        raise pg8000.exceptions.InterfaceError("network error")

    monkeypatch.setattr(handler, "_db", None)
    monkeypatch.setattr(dbmod, "connect", down)
    monkeypatch.setattr(handler.time, "sleep", lambda s: None)
    with pytest.raises(pg8000.exceptions.InterfaceError):
        handler.get_db()
    monkeypatch.setattr(handler, "_db", None)
