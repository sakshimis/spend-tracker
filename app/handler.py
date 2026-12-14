"""AWS Lambda entry point. Works behind a Lambda Function URL (app login with Bearer tokens) or
API Gateway HTTP API with a Cognito JWT authorizer; both send payload format 2.0.

Routes                                   Roles
  POST /auth/signup {"email","password"} anyone (creates a customer)
  POST /auth/login  {"email","password"} anyone
  POST /sms/parse                        customer, admin
  POST /transactions                     customer, admin
  POST /transactions/{id}/note           customer, admin
  GET  /me/dashboard?month=2026-11       customer, admin
  GET  /me/transactions?month=2026-11    customer, admin
  GET  /trends/spend?week=2026-W48       analyst, admin
  GET  /trends/sentiment?week=2026-W48   analyst, admin
  POST /insights/weekly {"week": ...}    analyst, admin
  GET  /admin/review-queue               admin
  POST /ask {"question": "..."}          everyone: customers about their own data, analysts/admins anonymised
"""
import base64
import json
import logging
import os
import re
import time

import pg8000

from app import agent, auth, qa, tools
from app import db as dbmod
from app.weeks import last_completed_week

log = logging.getLogger()
log.setLevel(logging.INFO)

_db = None
_bedrock = None


def get_db(attempts=3):
    """One connection per Lambda instance, reused across calls.

    Neon's free database sleeps when idle and the first connection after that can time out while it wakes,
    so connecting is tried a few times with a short pause."""
    global _db
    if _db is None:
        for attempt in range(1, attempts + 1):
            try:
                _db = dbmod.Db(dbmod.connect())
                break
            except pg8000.exceptions.InterfaceError:
                if attempt == attempts:
                    raise
                log.warning("database not reachable yet (attempt %s); retrying", attempt)
                time.sleep(2 * attempt)
    return _db


def get_bedrock():
    global _bedrock
    if _bedrock is None:
        import boto3
        _bedrock = boto3.client("bedrock-runtime", region_name=os.environ.get("AWS_REGION", "ap-south-1"))
    return _bedrock


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _reply(status, body):
    return {"statusCode": status, "headers": {"content-type": "application/json"},
            "body": json.dumps(body, default=dbmod.json_default)}


def _claims(event):
    try:
        return event["requestContext"]["authorizer"]["jwt"]["claims"]
    except (KeyError, TypeError):
        return None


def _groups(claims):
    raw = claims.get("cognito:groups") or ""
    if isinstance(raw, list):
        return {g.strip().lower() for g in raw}
    return {g.strip().strip("'\"").lower() for g in raw.strip("[]").replace(",", " ").split() if g.strip()}


def _role(claims):
    groups = _groups(claims)
    for role in ("admin", "analyst"):
        if role in groups:
            return role
    return "customer"


def _current_user(db, claims):
    """Find the caller's row by Cognito id, creating it on first visit; keep the role in sync with Cognito."""
    sub = claims.get("sub")
    if not sub:
        raise HttpError(401, "Not signed in")
    role = _role(claims)
    row = db.one(
        "INSERT INTO users (cognito_sub, email, role) VALUES (:s, :e, :r) "
        "ON CONFLICT (cognito_sub) DO UPDATE SET role = EXCLUDED.role RETURNING id, role",
        s=sub, e=claims.get("email"), r=role,
    )
    return row


def _require(user, *roles):
    if user["role"] not in roles:
        raise HttpError(403, "Not allowed for your role")


def _body(event):
    raw = event.get("body") or "{}"
    try:
        if event.get("isBase64Encoded"):
            raw = base64.b64decode(raw).decode()
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError, UnicodeDecodeError):
        raise HttpError(400, "Body must be JSON") from None
    if not isinstance(data, dict):
        raise HttpError(400, "Body must be a JSON object")
    return data


def _bearer(event):
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    value = headers.get("authorization", "")
    return value[7:].strip() if value.lower().startswith("bearer ") else None


def _signed_in_user(db, event):
    """Cognito claims from API Gateway if present, otherwise the app's own Bearer token."""
    claims = _claims(event)
    if claims:
        return _current_user(db, claims)
    user = auth.user_from_token(db, _bearer(event))
    if not user:
        raise HttpError(401, "Not signed in")
    return user


def _admin_task(event):
    """Setup tasks for the Lambda console 'Test' tab. Not reachable through API Gateway."""
    from scripts import seed_demo
    task = event.get("admin_task")
    try:
        db = get_db()
        if task == "setup":
            seed_demo.setup(db.conn)
            moved = tools.recategorize_others(db)
            return {"ok": True, "result": {"ready": "tables and reference data", "payees_recategorised": moved}}
        if task == "seed":
            result = seed_demo.seed(db, customers=int(event.get("customers", 60)),
                                    weeks=int(event.get("weeks", 12)), end_week=event.get("end_week"))
            return {"ok": True, "result": result}
        if task == "attach":
            if event.get("email"):
                return {"ok": True, "result": {"user_id": seed_demo.attach_history_to_email(db, event["email"])}}
            return {"ok": True, "result": {"user_id": seed_demo.attach_history(db, event["cognito_sub"])}}
        if task == "set_role":
            role = event.get("role")
            if role not in ("customer", "analyst", "admin"):
                raise ValueError("role must be customer, analyst or admin")
            row = db.one("UPDATE users SET role = :r WHERE lower(email) = lower(:e) RETURNING id, email, role",
                         r=role, e=str(event.get("email", "")).strip())
            if not row:
                raise ValueError("no account with that email; sign up on the website first")
            return {"ok": True, "result": row}
        if task == "summary":
            week = event.get("week") or last_completed_week()
            return {"ok": True, "result": agent.weekly_summary(db, week, bedrock=get_bedrock())}
        return {"ok": False, "error": f"unknown admin_task {task!r}; use setup, seed, attach, set_role or summary"}
    except Exception as exc:  # noqa: BLE001 - console output for the person running the task
        log.exception("admin task %s failed", task)
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def lambda_handler(event, context):
    if "admin_task" in event and "requestContext" not in event:
        return _admin_task(event)
    method = event.get("requestContext", {}).get("http", {}).get("method", "")
    path = event.get("rawPath", "")
    query = event.get("queryStringParameters") or {}
    try:
        if method == "POST" and path in ("/auth/signup", "/auth/login"):
            db = get_db()
            data = _body(event)
            if path == "/auth/signup":
                return _reply(201, auth.signup(db, data.get("email"), data.get("password")))
            return _reply(200, auth.login(db, data.get("email"), data.get("password")))

        db = get_db()
        user = _signed_in_user(db, event)

        if method == "POST" and path == "/ask":
            body = _body(event)
            question = body.get("question")
            if not question:
                raise HttpError(400, "question is required")
            history = body.get("history") or []
            if not isinstance(history, list):
                raise HttpError(400, "history must be a list of {q, a}")
            started = time.monotonic()
            role = "customer" if user["role"] == "customer" else "analyst"
            result = qa.ask(db, user["id"], role, question, bedrock=get_bedrock(), history=history)
            result["elapsed_ms"] = int((time.monotonic() - started) * 1000)
            return _reply(200, result)

        if method == "POST" and path == "/sms/parse":
            _require(user, "customer", "admin")
            sms = _body(event).get("sms")
            if not sms:
                raise HttpError(400, "sms is required")
            fields = tools.extract_entities(sms)
            if fields["merchant"]:
                fields.update(tools.categorize_merchant(db, fields["merchant"]))
            return _reply(200, fields)

        if method == "GET" and path == "/categories":
            return _reply(200, {"categories": tools.list_categories(db)})

        if method == "POST" and path == "/transactions":
            _require(user, "customer", "admin")
            data = _body(event)
            saved = tools.save_transaction(db, user["id"], data, confidence=data.get("confidence"))
            return _reply(201, saved)

        m = re.fullmatch(r"/transactions/(\d+)/note", path)
        if method == "POST" and m:
            _require(user, "customer", "admin")
            note = tools.add_note(db, user["id"], int(m.group(1)), _body(event).get("text"))
            return _reply(201, note)

        if method == "GET" and path == "/me/dashboard":
            _require(user, "customer", "admin")
            month = query.get("month")
            if not month:
                raise HttpError(400, "month is required, e.g. 2026-11")
            return _reply(200, tools.customer_dashboard(db, user["id"], month))

        if method == "GET" and path == "/me/transactions":
            _require(user, "customer", "admin")
            month = query.get("month")
            if not month:
                raise HttpError(400, "month is required, e.g. 2026-11")
            return _reply(200, tools.customer_transactions(db, user["id"], month))

        if method == "GET" and path == "/trends/spend":
            _require(user, "analyst", "admin")
            return _reply(200, tools.spend_summary(db, query.get("week") or last_completed_week()))

        if method == "GET" and path == "/trends/sentiment":
            _require(user, "analyst", "admin")
            return _reply(200, tools.sentiment_trends(db, query.get("week") or last_completed_week()))

        if method == "POST" and path == "/insights/weekly":
            _require(user, "analyst", "admin")
            week = _body(event).get("week") or last_completed_week()
            return _reply(200, agent.weekly_summary(db, week, bedrock=get_bedrock()))

        if method == "GET" and path == "/admin/review-queue":
            _require(user, "admin")
            return _reply(200, tools.review_queue(db))

        raise HttpError(404, "Not found")

    except (HttpError, auth.AuthError) as exc:
        return _reply(exc.status, {"error": str(exc)})
    except tools.DuplicateTransaction as exc:
        return _reply(409, {"error": str(exc)})
    except PermissionError as exc:
        return _reply(403, {"error": str(exc)})
    except LookupError as exc:
        return _reply(404, {"error": str(exc)})
    except ValueError as exc:
        return _reply(400, {"error": str(exc)})
    except Exception:  # noqa: BLE001 - never leak internals to the client
        log.exception("Unhandled error on %s %s", method, path)
        global _db
        _db = None  # drop a possibly broken connection; the next call reconnects
        return _reply(500, {"error": "Internal error"})
