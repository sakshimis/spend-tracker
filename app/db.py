"""PostgreSQL access with pg8000 (pure Python, so it packages cleanly for Lambda)."""
import datetime as dt
import decimal
import os
import pathlib
import ssl
import urllib.parse

import pg8000.native


def parse_url(url):
    """Split a postgresql:// URL into connection settings."""
    u = urllib.parse.urlparse(url)
    if u.scheme not in ("postgres", "postgresql"):
        raise ValueError("DATABASE_URL must start with postgresql://")
    query = dict(urllib.parse.parse_qsl(u.query))
    return {
        "user": urllib.parse.unquote(u.username or ""),
        "password": urllib.parse.unquote(u.password or ""),
        "host": u.hostname or "localhost",
        "port": u.port or 5432,
        "database": (u.path or "/").lstrip("/") or "postgres",
        "sslmode": query.get("sslmode", "disable"),
    }


def _ssl_context(sslmode):
    if sslmode in ("disable", "allow", "prefer"):
        return None
    if sslmode in ("verify-ca", "verify-full"):
        # Download the RDS bundle from AWS and point RDS_CA_BUNDLE at it to verify the server.
        ctx = ssl.create_default_context(cafile=os.environ.get("RDS_CA_BUNDLE"))
        ctx.check_hostname = sslmode == "verify-full"
        return ctx
    # sslmode=require: encrypted, server certificate not verified (same meaning as libpq).
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def connect(url=None):
    cfg = parse_url(url or os.environ["DATABASE_URL"])
    return pg8000.native.Connection(
        user=cfg["user"],
        password=cfg["password"] or None,
        host=cfg["host"],
        port=cfg["port"],
        database=cfg["database"],
        ssl_context=_ssl_context(cfg["sslmode"]),
        timeout=20,
    )


def run_sql_file(conn, path):
    """Run a .sql file statement by statement (comment lines removed)."""
    text = pathlib.Path(path).read_text()
    lines = [line for line in text.splitlines() if not line.strip().startswith("--")]
    for statement in "\n".join(lines).split(";"):
        if statement.strip():
            conn.run(statement)


def _plain(value):
    if isinstance(value, decimal.Decimal):
        return float(value)
    return value


class Db:
    """Small helper: named parameters in, lists of plain dicts out."""

    def __init__(self, conn):
        self.conn = conn

    def all(self, sql, **params):
        rows = self.conn.run(sql, **params) or []
        cols = [c["name"] for c in (self.conn.columns or [])]
        return [{k: _plain(v) for k, v in zip(cols, row)} for row in rows]

    def one(self, sql, **params):
        rows = self.all(sql, **params)
        return rows[0] if rows else None

    def run(self, sql, **params):
        self.conn.run(sql, **params)

    # --- LLM cache (course rule: never send the same question twice) ---
    def get_cache(self, key):
        row = self.one("SELECT response FROM llm_cache WHERE prompt_hash = :k", k=key)
        return row["response"] if row else None

    def set_cache(self, key, response):
        self.run(
            "INSERT INTO llm_cache (prompt_hash, response) VALUES (:k, :r) "
            "ON CONFLICT (prompt_hash) DO UPDATE SET response = EXCLUDED.response, created_at = now()",
            k=key, r=response,
        )


def json_default(value):
    """For json.dumps: dates and decimals from the database."""
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    if isinstance(value, decimal.Decimal):
        return float(value)
    raise TypeError(f"Not JSON serialisable: {type(value).__name__}")
