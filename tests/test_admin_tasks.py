"""One-off setup tasks run from the Lambda console 'Test' tab (never reachable through API Gateway)."""
from app import handler
from tests.test_agent import FakeBedrock, final


def test_seed_task_from_console(db, monkeypatch):
    monkeypatch.setattr(handler, "get_db", lambda: db)
    out = handler.lambda_handler({"admin_task": "seed", "customers": 25, "weeks": 2, "end_week": "2026-W48"}, None)
    assert out["ok"] is True
    assert db.one("SELECT count(*) AS n FROM users")["n"] == 25


def test_summary_task_calls_agent(db, monkeypatch):
    monkeypatch.setattr(handler, "get_db", lambda: db)
    monkeypatch.setattr(handler, "get_bedrock", lambda: FakeBedrock([final("hello")]))
    handler.lambda_handler({"admin_task": "seed", "customers": 25, "weeks": 2, "end_week": "2026-W48"}, None)
    out = handler.lambda_handler({"admin_task": "summary", "week": "2026-W48"}, None)
    assert out["ok"] is True and out["result"]["summary"] == "hello"


def test_admin_task_ignored_when_it_comes_through_api_gateway(db, monkeypatch):
    monkeypatch.setattr(handler, "get_db", lambda: db)
    ev = {"admin_task": "seed", "requestContext": {"http": {"method": "GET", "path": "/x"}}, "rawPath": "/x"}
    res = handler.lambda_handler(ev, None)
    assert res["statusCode"] == 401
    assert db.one("SELECT count(*) AS n FROM users")["n"] == 0


def test_unknown_task(db, monkeypatch):
    monkeypatch.setattr(handler, "get_db", lambda: db)
    out = handler.lambda_handler({"admin_task": "explode"}, None)
    assert out["ok"] is False
