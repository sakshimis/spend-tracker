"""The tools. Every number shown to a user or to the LLM comes from here.

extract_entities and classify_sentiment are rule-based placeholders so the agent
and screens work end to end now. In the NLP phase they are replaced by the
fine-tuned DistilBERT ONNX models, keeping the same inputs and outputs.
"""
import datetime as dt
import logging
import os
import re

from app import nlp
from app.money import inr
from app.weeks import month_bounds, previous_week, week_bounds

log = logging.getLogger(__name__)

MIN_GROUP = int(os.environ.get("MIN_GROUP", "20"))      # anonymity: smallest group an analyst may see
REVIEW_THRESHOLD = 0.7                                   # below this, a transaction goes to the admin queue

# ---------------------------------------------------------------- extraction

_AMOUNT = re.compile(r"(?:rs\.?|inr|₹)\s*([\d,]+(?:\.\d{1,2})?)", re.I)
_ACCOUNT = re.compile(r"\b(?:a/c|ac|acct|account|card)\b\.?\s*(?:no\.?\s*)?[x*]+(\d{4})", re.I)
_DATE = re.compile(
    r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}[-/][A-Za-z]{3}[-/]\d{2,4}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{1,2}[A-Za-z]{3}\d{2,4})\b"
)
_VPA = re.compile(r"\b([\w.\-]+@[a-z]+)\b", re.I)
_PAYEE = re.compile(
    r"\b(?:at|to|from)\s+([A-Za-z][A-Za-z0-9&.' ]{0,40}?)(?=\s+(?:on|via|for|ref|upi|by)\b|\s*[.(]|\s*$)",
    re.I,
)
_DEBIT_WORDS = re.compile(r"\b(debited|spent|sent|paid|withdrawn|purchase)\b", re.I)
_CREDIT_WORDS = re.compile(r"\b(credited|received|deposited)\b", re.I)
_DATE_FORMATS = ("%d-%b-%y", "%d-%b-%Y", "%d/%b/%y", "%d/%b/%Y", "%Y-%m-%d", "%d/%m/%Y",
                 "%d/%m/%y", "%d-%m-%Y", "%d-%m-%y", "%d%b%y", "%d%b%Y")


def extract_entities(sms):
    """Pull amount, merchant, date and account from a bank/UPI SMS.

    Uses the fine-tuned DistilBERT NER model when it is available (see app/nlp.py). Any field the model
    misses is filled in by the rules, and the result says which was used. Without a model: rules only."""
    rules = _rules_extract(sms)
    if not nlp.available("ner"):
        return rules
    try:
        bert = nlp.read_sms(sms or "")
    except Exception:  # noqa: BLE001 - never fail the request because of the model
        log.exception("NER model failed; using rules")
        return rules
    out = dict(rules)
    filled = False
    for key in ("amount", "merchant", "date", "account_last4"):
        if bert[key] is not None:
            out[key] = bert[key]
        elif rules[key] is not None:
            filled = True
    scores = [bert["scores"][k] for k in bert["scores"]]
    found = sum(1 for k in ("amount", "merchant", "date", "account_last4") if out[k] is not None)
    out["confidence"] = round((sum(scores) / len(scores) if scores else 0.0) * found / 4, 2)
    out["method"] = "bert+rules" if filled else "bert"
    return out


def _rules_extract(sms):
    """Rule-based version: regular expressions for amount, account, date and payee."""
    sms = sms or ""
    amount = _AMOUNT.search(sms)
    account = _ACCOUNT.search(sms)
    date = _DATE.search(sms)
    vpa = _VPA.search(sms)
    payee = None if vpa else _first_real_payee(sms)
    merchant = vpa.group(1) if vpa else payee
    if _DEBIT_WORDS.search(sms):
        txn_type = "debit"
    elif _CREDIT_WORDS.search(sms):
        txn_type = "credit"
    else:
        txn_type = "debit"
    found = [amount, account, date, merchant]
    return {
        "amount": float(amount.group(1).replace(",", "")) if amount else None,
        "merchant": merchant,
        "date": date.group(1) if date else None,
        "account_last4": account.group(1) if account else None,
        "txn_type": txn_type,
        "confidence": round(0.9 * sum(1 for f in found if f) / 4, 2),
        "method": "rules",
    }


def _first_real_payee(sms):
    for m in _PAYEE.finditer(sms):
        name = m.group(1).strip(" .")
        if name and not re.match(r"^(a/?c|ac|acct|account|card|your)\b", name, re.I):
            return name
    return None


def parse_date(raw):
    if isinstance(raw, dt.date):
        return raw
    for fmt in _DATE_FORMATS:
        try:
            return dt.datetime.strptime((raw or "").strip(), fmt).date()
        except ValueError:
            continue
    raise ValueError(f"could not read the date '{raw}'")


# ---------------------------------------------------------------- sentiment

_REGRET = ("didn't need", "did not need", "dont need", "don't need", "regret", "waste", "impulse",
           "shouldn't have", "should not have", "unnecessary", "bekaar", "faltu", "overspent",
           "not worth", "kyun liya")
_NEGATIVE = ("bad", "terrible", "overpriced", "expensive", "worst", "awful", "disappointed", "cold food")
_POSITIVE = ("great", "worth it", "love", "happy", "good", "awesome", "amazing", "enjoyed",
             "mast", "badhiya", "accha", "delicious", "nice")


def classify_sentiment(text):
    """Label a note positive/neutral/negative and flag impulse or regret.

    Uses the fine-tuned DistilBERT mood model (positive / neutral / negative / regret) when available;
    "regret" means negative and impulse_or_regret=True. Without a model: keyword rules."""
    if nlp.available("mood"):
        try:
            m = nlp.read_mood(text or "")
            return {"sentiment": "negative" if m["label"] == "regret" else m["label"],
                    "impulse_or_regret": m["label"] == "regret", "confidence": m["confidence"], "method": "bert"}
        except Exception:  # noqa: BLE001
            log.exception("mood model failed; using rules")
    return _rules_sentiment(text)


def _rules_sentiment(text):
    """Keyword version of classify_sentiment."""
    t = (text or "").lower()
    if any(k in t for k in _REGRET):
        return {"sentiment": "negative", "impulse_or_regret": True, "confidence": 0.6, "method": "rules"}
    if any(re.search(rf"\b{re.escape(k)}\b", t) for k in _NEGATIVE):
        return {"sentiment": "negative", "impulse_or_regret": False, "confidence": 0.6, "method": "rules"}
    if any(re.search(rf"\b{re.escape(k)}\b", t) for k in _POSITIVE):
        return {"sentiment": "positive", "impulse_or_regret": False, "confidence": 0.6, "method": "rules"}
    return {"sentiment": "neutral", "impulse_or_regret": False, "confidence": 0.5, "method": "rules"}


# ---------------------------------------------------------------- merchants

_CATEGORY_KEYWORDS = [   # checked in this order
    ("Health", ("medical", "pharma", "chemist", "clinic", "hospital", "pharmacy", "diagnostic")),
    ("Fuel", ("petrol", "fuel", "diesel", "pump", "filling")),
    ("Bills and Utilities", ("electricity", "recharge", "broadband", "gas", "water", "bill", "telecom", "power")),
    ("Food Delivery", ("restaurant", "cafe", "food", "pizza", "biryani", "dhaba", "kitchen", "bakery", "sweets")),
    ("Groceries", ("kirana", "grocery", "supermarket", "mart", "provision", "dairy", "vegetable")),
    ("Travel", ("cab", "taxi", "travels", "rail", "airline", "airways", "metro", "bus", "tours")),
    ("Entertainment", ("cinema", "movie", "pvr", "inox", "games", "theatre")),
    ("Shopping", ("fashion", "retail", "mall", "garments", "electronics", "footwear")),
]


def categorize_merchant(db, merchant):
    """Find the merchant (by name or UPI id); if new, pick a category by keyword and remember it."""
    raw = (merchant or "").strip()
    if not raw:
        raise ValueError("merchant is empty")
    row = db.one(
        "SELECT m.id, m.name, c.name AS category FROM merchants m JOIN categories c ON c.id = m.category_id "
        "WHERE lower(m.name) = lower(:n) OR lower(m.upi_vpa) = lower(:n) LIMIT 1",
        n=raw,
    )
    if row:
        return {"merchant_id": row["id"], "merchant": row["name"], "category": row["category"], "source": "known"}

    name = raw.split("@")[0] if "@" in raw else raw
    vpa = raw if "@" in raw else None
    lowered = name.lower()
    category, source = "Other", "default"
    for cat, words in _CATEGORY_KEYWORDS:
        if any(w in lowered for w in words):
            category, source = cat, "rule"
            break
    display = name if not name.isupper() else name.title()
    db.run(
        "INSERT INTO merchants (name, upi_vpa, category_id) "
        "SELECT :n, :v, id FROM categories WHERE name = :c ON CONFLICT (lower(name)) DO NOTHING",
        n=display, v=vpa, c=category,
    )
    row = db.one(
        "SELECT m.id, m.name, c.name AS category FROM merchants m JOIN categories c ON c.id = m.category_id "
        "WHERE lower(m.name) = lower(:n)",
        n=display,
    )
    return {"merchant_id": row["id"], "merchant": row["name"], "category": row["category"], "source": source}


# ---------------------------------------------------------------- customer actions

class DuplicateTransaction(Exception):
    """The same transaction (amount, date, merchant, account, type) is already saved for this user."""

def save_transaction(db, user_id, fields, confidence):
    amount = fields.get("amount")
    if amount is None or float(amount) <= 0:
        raise ValueError("amount must be a positive number")
    txn_date = parse_date(fields.get("date"))
    txn_type = fields.get("txn_type") or "debit"
    if txn_type not in ("debit", "credit"):
        raise ValueError("txn_type must be debit or credit")
    last4 = fields.get("account_last4")
    if last4 is not None and not re.fullmatch(r"\d{4}", str(last4)):
        raise ValueError("account_last4 must be 4 digits")
    merchant = categorize_merchant(db, fields["merchant"]) if fields.get("merchant") else None
    merchant_id = merchant["merchant_id"] if merchant else None
    if not fields.get("allow_duplicate"):
        dup = db.one(
            "SELECT id FROM transactions WHERE user_id = :u AND amount = :a AND txn_date = :d AND txn_type = :t "
            "AND merchant_id IS NOT DISTINCT FROM :m AND account_last4 IS NOT DISTINCT FROM :l LIMIT 1",
            u=user_id, a=float(amount), d=txn_date, t=txn_type, m=merchant_id, l=last4,
        )
        if dup:
            raise DuplicateTransaction("This looks like a transaction you already saved.")
    conf = float(confidence if confidence is not None else 0)
    status = "confirmed" if conf >= REVIEW_THRESHOLD else "needs_review"
    row = db.one(
        "INSERT INTO transactions (user_id, amount, txn_type, merchant_id, txn_date, account_last4, "
        "ner_confidence, status) VALUES (:u, :a, :t, :m, :d, :l, :c, :s) RETURNING id",
        u=user_id, a=float(amount), t=txn_type, m=merchant_id,
        d=txn_date, l=last4, c=conf, s=status,
    )
    return {"id": row["id"], "status": status, "category": merchant["category"] if merchant else None}


def add_note(db, user_id, transaction_id, text, classifier=None):
    text = (text or "").strip()
    if not text or len(text) > 280:
        raise ValueError("note must be 1 to 280 characters")
    owner = db.one("SELECT user_id FROM transactions WHERE id = :t", t=transaction_id)
    if owner is None:
        raise LookupError("transaction not found")
    if owner["user_id"] != user_id:
        raise PermissionError("not your transaction")
    result = (classifier or classify_sentiment)(text)
    row = db.one(
        "INSERT INTO notes (transaction_id, text, sentiment, impulse_or_regret, sentiment_confidence) "
        "VALUES (:t, :x, :s, :r, :c) RETURNING id",
        t=transaction_id, x=text, s=result["sentiment"], r=result["impulse_or_regret"], c=result["confidence"],
    )
    return {"id": row["id"], **result}


def customer_dashboard(db, user_id, month):
    start, end = month_bounds(month)
    rows = db.all(
        """
        SELECT coalesce(c.name, 'Other') AS category,
               sum(t.amount) AS spend,
               count(*) AS transactions,
               sum(CASE WHEN EXISTS (SELECT 1 FROM notes n WHERE n.transaction_id = t.id
                                     AND n.impulse_or_regret) THEN t.amount ELSE 0 END) AS regret_spend,
               max(b.monthly_limit) AS budget
        FROM transactions t
        LEFT JOIN merchants m ON m.id = t.merchant_id
        LEFT JOIN categories c ON c.id = m.category_id
        LEFT JOIN budgets b ON b.user_id = t.user_id AND b.category_id = c.id
        WHERE t.user_id = :u AND t.txn_type = 'debit' AND t.txn_date >= :s AND t.txn_date < :e
        GROUP BY coalesce(c.name, 'Other')
        ORDER BY spend DESC
        """,
        u=user_id, s=start, e=end,
    )
    categories = []
    for r in rows:
        categories.append({
            "category": r["category"],
            "spend": round(r["spend"], 2),
            "transactions": r["transactions"],
            "regret_spend_share_pct": round(100 * r["regret_spend"] / r["spend"], 1) if r["spend"] else 0.0,
            "budget": r["budget"],
            "budget_used_pct": round(100 * r["spend"] / r["budget"], 1) if r["budget"] else None,
        })
    return {"month": month, "total_spend": round(sum(c["spend"] for c in categories), 2),
            "categories": categories}


def customer_transactions(db, user_id, month):
    """The customer's own transactions for a month, newest first, with their latest note."""
    start, end = month_bounds(month)
    rows = db.all(
        """
        SELECT t.id, t.txn_date, t.amount, t.txn_type, t.status, coalesce(m.name, 'Unknown') AS merchant,
               coalesce(c.name, 'Other') AS category, n.text AS note, n.sentiment, n.impulse_or_regret
        FROM transactions t
        LEFT JOIN merchants m ON m.id = t.merchant_id
        LEFT JOIN categories c ON c.id = m.category_id
        LEFT JOIN LATERAL (SELECT text, sentiment, impulse_or_regret FROM notes
                           WHERE transaction_id = t.id ORDER BY id DESC LIMIT 1) n ON true
        WHERE t.user_id = :u AND t.txn_date >= :s AND t.txn_date < :e
        ORDER BY t.txn_date DESC, t.id DESC
        """,
        u=user_id, s=start, e=end,
    )
    for r in rows:
        r["date"] = r.pop("txn_date").isoformat()
    return {"month": month, "transactions": rows}


# ---------------------------------------------------------------- analyst tools (anonymised)

_WEEK_SPEND_SQL = """
    SELECT c.name AS category, sum(t.amount) AS total_spend, count(*) AS transactions,
           count(DISTINCT t.user_id) AS users
    FROM transactions t
    JOIN users u ON u.id = t.user_id AND u.role = 'customer'
    JOIN merchants m ON m.id = t.merchant_id
    JOIN categories c ON c.id = m.category_id
    WHERE t.txn_type = 'debit' AND t.status = 'confirmed' AND t.txn_date >= :s AND t.txn_date < :e
    GROUP BY c.name
"""


def _week_spend(db, week):
    start, end = week_bounds(week)
    return start, end, db.all(_WEEK_SPEND_SQL, s=start, e=end)


def spend_summary(db, week, min_group=MIN_GROUP):
    """Total spend per category for one ISO week, across customers; small groups hidden."""
    start, end, rows = _week_spend(db, week)
    shown = [r for r in rows if r["users"] >= min_group]
    categories = sorted(
        ({"category": r["category"], "total_spend": round(r["total_spend"], 2),
          "transactions": r["transactions"], "users": r["users"],
          "avg_spend_per_user": round(r["total_spend"] / r["users"], 2),
          "total_spend_display": inr(r["total_spend"]),
          "avg_spend_per_user_display": inr(r["total_spend"] / r["users"])} for r in shown),
        key=lambda c: -c["total_spend"],
    )
    return {"week": week, "from": start.isoformat(), "to": (end - dt.timedelta(days=1)).isoformat(),
            "min_group": min_group, "categories": categories,
            "hidden_small_groups": len(rows) - len(shown)}


def sentiment_trends(db, week, min_group=MIN_GROUP):
    """Share of negative and impulse/regret notes per category for one ISO week; small groups hidden."""
    start, end = week_bounds(week)
    rows = db.all(
        """
        SELECT c.name AS category, count(n.id) AS notes, count(DISTINCT t.user_id) AS users,
               avg(CASE WHEN n.sentiment = 'negative' THEN 1.0 ELSE 0 END) * 100 AS negative_pct,
               avg(CASE WHEN n.sentiment = 'positive' THEN 1.0 ELSE 0 END) * 100 AS positive_pct,
               avg(CASE WHEN coalesce(n.impulse_or_regret, false) THEN 1.0 ELSE 0 END) * 100 AS regret_pct
        FROM notes n
        JOIN transactions t ON t.id = n.transaction_id
        JOIN users u ON u.id = t.user_id AND u.role = 'customer'
        JOIN merchants m ON m.id = t.merchant_id
        JOIN categories c ON c.id = m.category_id
        WHERE t.txn_date >= :s AND t.txn_date < :e
        GROUP BY c.name
        """,
        s=start, e=end,
    )
    shown = [r for r in rows if r["users"] >= min_group]
    categories = sorted(
        ({"category": r["category"], "notes": r["notes"], "users": r["users"],
          "negative_pct": round(r["negative_pct"], 1), "positive_pct": round(r["positive_pct"], 1),
          "regret_pct": round(r["regret_pct"], 1)} for r in shown),
        key=lambda c: -c["regret_pct"],
    )
    return {"week": week, "min_group": min_group, "categories": categories,
            "hidden_small_groups": len(rows) - len(shown)}


def spend_change(db, week, min_group=MIN_GROUP):
    """Spend per category this week vs the previous week, with % change worked out here, not by the LLM."""
    prev = previous_week(week)
    _, _, now_rows = _week_spend(db, week)
    _, _, prev_rows = _week_spend(db, prev)
    prev_by_cat = {r["category"]: r for r in prev_rows if r["users"] >= min_group}
    categories = []
    for r in now_rows:
        if r["users"] < min_group:
            continue
        p = prev_by_cat.get(r["category"])
        before = round(p["total_spend"], 2) if p else None
        categories.append({
            "category": r["category"],
            "this_week_spend": round(r["total_spend"], 2),
            "previous_week_spend": before,
            "change_pct": round(100 * (r["total_spend"] - before) / before, 1) if before else None,
            "this_week_spend_display": inr(r["total_spend"]),
            "previous_week_spend_display": inr(before) if before is not None else None,
        })
    categories.sort(key=lambda c: -(c["change_pct"] if c["change_pct"] is not None else float("-inf")))
    return {"week": week, "previous_week": prev, "min_group": min_group, "categories": categories}


def review_queue(db, limit=50):
    rows = db.all(
        """
        SELECT t.id, t.amount, t.txn_type, t.txn_date, t.account_last4, t.ner_confidence,
               m.name AS merchant, c.name AS category
        FROM transactions t
        LEFT JOIN merchants m ON m.id = t.merchant_id
        LEFT JOIN categories c ON c.id = m.category_id
        WHERE t.status = 'needs_review'
        ORDER BY t.created_at
        LIMIT :n
        """,
        n=limit,
    )
    for r in rows:
        r["txn_date"] = r["txn_date"].isoformat()
    return {"items": rows}
