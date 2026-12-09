"""App login used when Cognito and API Gateway are not available (Lambda Function URL)."""
import base64
import json
import time

import pytest

from app import auth, handler
from tests.conftest import add_txn, make_user


# ---------------- passwords ----------------

def test_password_hash_verifies_and_is_salted():
    h1, h2 = auth.hash_password("correct horse"), auth.hash_password("correct horse")
    assert h1 != h2 and h1.startswith("scrypt$")
    assert "correct horse" not in h1
    assert auth.verify_password("correct horse", h1)
    assert not auth.verify_password("wrong horse", h1)
    assert not auth.verify_password("anything", None)


# ---------------- tokens ----------------

def test_token_round_trip():
    token = auth.make_token(7, "s3cret")
    assert auth.read_token(token, "s3cret")["uid"] == 7


@pytest.mark.parametrize("mutate", [
    lambda t: t[:-2] + ("AA" if not t.endswith("AA") else "BB"),       # signature changed
    lambda t: ".".join([t.split(".")[0],
                        base64.urlsafe_b64encode(json.dumps({"uid": 1, "exp": 9999999999}).encode()).decode().rstrip("="),
                        t.split(".")[2]]),                                  # payload swapped
    lambda t: "not-a-token",
])
def test_tampered_tokens_rejected(mutate):
    token = auth.make_token(7, "s3cret")
    with pytest.raises(auth.InvalidToken):
        auth.read_token(mutate(token), "s3cret")


def test_wrong_secret_and_expired_tokens_rejected():
    with pytest.raises(auth.InvalidToken):
        auth.read_token(auth.make_token(7, "s3cret"), "other")
    with pytest.raises(auth.InvalidToken):
        auth.read_token(auth.make_token(7, "s3cret", ttl=-1), "s3cret")


def test_signing_secret_is_created_once_and_kept(db):
    first = auth.signing_secret(db)
    assert len(first) >= 32
    assert auth.signing_secret(db) == first


# ---------------- routes through the handler ----------------

def fn_url_event(method, path, body=None, token=None, query=None):
    """The event shape a Lambda Function URL sends (no authorizer)."""
    headers = {"content-type": "application/json"}
    if token:
        headers["authorization"] = f"Bearer {token}"
    return {"version": "2.0", "rawPath": path, "headers": headers,
            "requestContext": {"http": {"method": method, "path": path}},
            "queryStringParameters": query, "body": json.dumps(body) if body is not None else None,
            "isBase64Encoded": False}


@pytest.fixture()
def app(db, monkeypatch):
    monkeypatch.setattr(handler, "get_db", lambda: db)
    return handler


def call(app, ev):
    res = app.lambda_handler(ev, None)
    return res["statusCode"], json.loads(res["body"])


def signup(app, email="asha@example.com", password="longenough1", **extra):
    return call(app, fn_url_event("POST", "/auth/signup", {"email": email, "password": password, **extra}))


def test_signup_creates_a_customer_and_signs_in(app, db):
    code, body = signup(app)
    assert code == 201
    assert body["role"] == "customer" and body["email"] == "asha@example.com" and body["token"]
    row = db.one("SELECT role, password_hash FROM users WHERE email = 'asha@example.com'")
    assert row["role"] == "customer" and row["password_hash"].startswith("scrypt$")


def test_signup_cannot_choose_a_role(app, db):
    code, body = signup(app, role="admin")
    assert code == 201 and body["role"] == "customer"


@pytest.mark.parametrize("email,password", [("not-an-email", "longenough1"), ("a@b.com", "short")])
def test_signup_checks_email_and_password(app, email, password):
    code, body = signup(app, email=email, password=password)
    assert code == 400 and body["error"]


def test_signup_twice_with_same_email_is_rejected_case_insensitively(app):
    signup(app)
    code, _ = signup(app, email="ASHA@example.com")
    assert code == 409


def test_login_returns_a_token_that_works_on_other_routes(app, db):
    signup(app)
    code, body = call(app, fn_url_event("POST", "/auth/login", {"email": " Asha@Example.com ", "password": "longenough1"}))
    assert code == 200 and body["role"] == "customer"
    code, dash = call(app, fn_url_event("GET", "/me/dashboard", token=body["token"], query={"month": "2026-11"}))
    assert code == 200


def test_wrong_password_and_unknown_email_get_the_same_answer(app):
    signup(app)
    a = call(app, fn_url_event("POST", "/auth/login", {"email": "asha@example.com", "password": "nope-nope"}))
    b = call(app, fn_url_event("POST", "/auth/login", {"email": "who@example.com", "password": "nope-nope"}))
    assert a == b and a[0] == 401


def test_too_many_wrong_passwords_lock_the_account_for_a_while(app, db):
    signup(app)
    for _ in range(auth.MAX_FAILED_LOGINS):
        call(app, fn_url_event("POST", "/auth/login", {"email": "asha@example.com", "password": "nope-nope"}))
    code, body = call(app, fn_url_event("POST", "/auth/login", {"email": "asha@example.com", "password": "longenough1"}))
    assert code == 429 and "try again" in body["error"].lower()


def test_successful_login_resets_the_failure_count(app, db):
    signup(app)
    call(app, fn_url_event("POST", "/auth/login", {"email": "asha@example.com", "password": "nope-nope"}))
    call(app, fn_url_event("POST", "/auth/login", {"email": "asha@example.com", "password": "longenough1"}))
    assert db.one("SELECT failed_logins FROM users WHERE email = 'asha@example.com'")["failed_logins"] == 0


@pytest.mark.parametrize("token", [None, "garbage", "a.b.c"])
def test_routes_need_a_valid_token(app, token):
    code, _ = call(app, fn_url_event("GET", "/me/dashboard", token=token, query={"month": "2026-11"}))
    assert code == 401


def test_role_comes_from_the_database_not_the_token(app, db):
    _, body = signup(app)
    code, _ = call(app, fn_url_event("GET", "/trends/spend", token=body["token"]))
    assert code == 403
    db.run("UPDATE users SET role = 'analyst' WHERE email = 'asha@example.com'")
    code, _ = call(app, fn_url_event("GET", "/trends/spend", token=body["token"]))
    assert code == 200


def test_token_of_a_deleted_user_stops_working(app, db):
    _, body = signup(app)
    db.run("DELETE FROM users WHERE email = 'asha@example.com'")
    code, _ = call(app, fn_url_event("GET", "/me/dashboard", token=body["token"], query={"month": "2026-11"}))
    assert code == 401


def test_base64_bodies_are_decoded(app):
    ev = fn_url_event("POST", "/auth/signup")
    ev["body"] = base64.b64encode(json.dumps({"email": "b@example.com", "password": "longenough1"}).encode()).decode()
    ev["isBase64Encoded"] = True
    code, _ = call(app, ev)
    assert code == 201


# ---------------- console-only admin tasks ----------------

def test_set_role_task(app, db):
    signup(app)
    out = handler.lambda_handler({"admin_task": "set_role", "email": "ASHA@example.com", "role": "analyst"}, None)
    assert out["ok"] and db.one("SELECT role FROM users WHERE email = 'asha@example.com'")["role"] == "analyst"
    bad = handler.lambda_handler({"admin_task": "set_role", "email": "asha@example.com", "role": "king"}, None)
    assert not bad["ok"]


def test_attach_task_by_email_moves_demo_history_to_a_real_login(app, db):
    demo = make_user(db, "demo-customer-001")
    add_txn(db, demo, "Swiggy", 300, __import__("datetime").date(2026, 11, 2))
    signup(app)
    out = handler.lambda_handler({"admin_task": "attach", "email": "asha@example.com"}, None)
    assert out["ok"], out
    row = db.one("SELECT u.email, count(t.id) AS n FROM users u JOIN transactions t ON t.user_id = u.id "
                 "WHERE u.email = 'asha@example.com' GROUP BY u.email")
    assert row["n"] == 1
    # the login still works after the move
    code, _ = call(app, fn_url_event("POST", "/auth/login", {"email": "asha@example.com", "password": "longenough1"}))
    assert code == 200
