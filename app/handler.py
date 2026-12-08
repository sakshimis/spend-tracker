"""AWS Lambda entry point for API Gateway (HTTP API, payload format 2.0, Cognito JWT authorizer).

Routes                                   Roles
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
import json
import logging
import os
import re

import time

from app import agent, qa, tools
from app import db as dbmod
from app.weeks import last_completed_week

log = logging.getLogger()
log.setLevel(logging.INFO)

_db = None
_bedrock = None


def get_db():
    """One connection per Lambda instance, reused across calls."""
    global _db
    if _db is None:
        _db = dbmod.Db(dbmod.connect())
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
    try:
        return json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        raise HttpError(400, "Body must be JSON") from None


def _admin_task(event):
    """Setup tasks for the Lambda console 'Test' tab. Not reachable through API Gateway."""
    from scripts import seed_demo
    task = event.get("admin_task")
    try:
        db = get_db()
        if task == "setup":
            seed_demo.setup(db.conn)
            return {"ok": True, "result": "tables and reference data ready"}
        if task == "seed":
            result = seed_demo.seed(db, customers=int(event.get("customers", 60)),
                                    weeks=int(event.get("weeks", 12)), end_week=event.get("end_week"))
            return {"ok": True, "result": result}
        if task == "attach":
            return {"ok": True, "result": {"user_id": seed_demo.attach_history(db, event["cognito_sub"])}}
        if task == "summary":
            week = event.get("week") or last_completed_week()
            return {"ok": True, "result": agent.weekly_summary(db, week, bedrock=get_bedrock())}
        return {"ok": False, "error": f"unknown admin_task {task!r}; use setup, seed, attach or summary"}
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
        claims = _claims(event)
        if not claims:
            raise HttpError(401, "Not signed in")
        db = get_db()
        user = _current_user(db, claims)

        if method == "POST" and path == "/ask":
            question = _body(event).get("question")
            if not question:
                raise HttpError(400, "question is required")
            started = time.monotonic()
            role = "customer" if user["role"] == "customer" else "analyst"
            result = qa.ask(db, user["id"], role, question, bedrock=get_bedrock())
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

    except HttpError as exc:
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
