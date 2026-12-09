"""App login for running without Cognito and API Gateway (Lambda Function URL).

- Passwords are stored as salted scrypt hashes (Python standard library), never in plain text.
- After signing in, the client gets a signed token (HMAC-SHA256, JWT-style) that expires after TOKEN_TTL.
- The signing secret is generated on first use and kept in the database, so no one has to copy a key around.
- The user's role is always read from the database, never trusted from the token.
"""
import base64
import hashlib
import hmac
import json
import re
import secrets
import time

TOKEN_TTL = 12 * 3600          # seconds a sign-in lasts
MAX_FAILED_LOGINS = 5          # wrong passwords before a temporary lock
LOCK_MINUTES = 15
MIN_PASSWORD = 8
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

_N, _R, _P = 2 ** 14, 8, 1     # scrypt cost; ~50 ms on Lambda


class InvalidToken(Exception):
    pass


class AuthError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------- passwords

def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return "scrypt${}${}".format(base64.b64encode(salt).decode(), base64.b64encode(digest).decode())


def verify_password(password, stored):
    try:
        scheme, salt, digest = (stored or "").split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=_N, r=_R, p=_P, dklen=len(expected))
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------- tokens

def _b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def make_token(user_id, secret, ttl=TOKEN_TTL):
    now = int(time.time())
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64(json.dumps({"uid": user_id, "iat": now, "exp": now + ttl}).encode())
    sig = _b64(hmac.new(secret.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest())
    return f"{header}.{payload}.{sig}"


def read_token(token, secret):
    try:
        header, payload, sig = token.split(".")
        expected = _b64(hmac.new(secret.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            raise InvalidToken("bad signature")
        data = json.loads(_unb64(payload))
    except InvalidToken:
        raise
    except Exception as exc:  # noqa: BLE001 - any malformed token is simply invalid
        raise InvalidToken("malformed token") from exc
    if not isinstance(data.get("uid"), int) or data.get("exp", 0) < time.time():
        raise InvalidToken("expired or incomplete token")
    return data


def signing_secret(db):
    row = db.one("SELECT value FROM app_secrets WHERE name = 'token_signing'")
    if row:
        return row["value"]
    db.run("INSERT INTO app_secrets (name, value) VALUES ('token_signing', :v) ON CONFLICT (name) DO NOTHING",
           v=secrets.token_urlsafe(48))
    return db.one("SELECT value FROM app_secrets WHERE name = 'token_signing'")["value"]


# ---------------------------------------------------------------- sign up / sign in

def _clean_email(email):
    email = str(email or "").strip().lower()
    if not EMAIL_RE.match(email) or len(email) > 254:
        raise ValueError("Enter a valid email address")
    return email


def _session(db, user):
    return {"token": make_token(user["id"], signing_secret(db)), "email": user["email"], "role": user["role"]}


def signup(db, email, password):
    """Create a customer login. Roles other than customer are given only from the Lambda console."""
    email = _clean_email(email)
    if len(str(password or "")) < MIN_PASSWORD:
        raise ValueError(f"Password must be at least {MIN_PASSWORD} characters")
    if db.one("SELECT 1 AS x FROM users WHERE lower(email) = :e", e=email):
        raise AuthError(409, "An account with this email already exists. Sign in instead.")
    user = db.one(
        "INSERT INTO users (cognito_sub, email, role, password_hash) VALUES (:s, :e, 'customer', :h) "
        "RETURNING id, email, role",
        s=f"app-{secrets.token_hex(8)}", e=email, h=hash_password(password),
    )
    return _session(db, user)


_WRONG = "Email or password is incorrect"


def login(db, email, password):
    try:
        email = _clean_email(email)
    except ValueError:
        raise AuthError(401, _WRONG) from None
    user = db.one(
        "SELECT id, email, role, password_hash, failed_logins, "
        "(locked_until IS NOT NULL AND locked_until > now()) AS locked FROM users WHERE lower(email) = :e", e=email)
    if user and user["locked"]:
        raise AuthError(429, f"Too many wrong passwords. Try again in {LOCK_MINUTES} minutes.")
    if not user or not verify_password(str(password or ""), user["password_hash"]):
        if user:
            db.run(
                "UPDATE users SET failed_logins = failed_logins + 1, locked_until = CASE WHEN failed_logins + 1 >= :max "
                "THEN now() + make_interval(mins => :mins) ELSE NULL END WHERE id = :u",
                max=MAX_FAILED_LOGINS, mins=LOCK_MINUTES, u=user["id"])
        raise AuthError(401, _WRONG)
    db.run("UPDATE users SET failed_logins = 0, locked_until = NULL WHERE id = :u", u=user["id"])
    return _session(db, user)


def user_from_token(db, token):
    """The signed-in user for a Bearer token, with the role read fresh from the database."""
    try:
        data = read_token(token or "", signing_secret(db))
    except InvalidToken:
        return None
    return db.one("SELECT id, role FROM users WHERE id = :u", u=data["uid"])
