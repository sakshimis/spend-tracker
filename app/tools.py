"""The tools. Every number shown to a user or to the LLM comes from here.

extract_entities and classify_sentiment use the fine-tuned DistilBERT models (app/nlp.py) and fall back
to the rules in app/rules.py when a model is not available.
"""
import datetime as dt
import logging
import os
import re

from app import nlp
from app.rules import parse_date, resolve_relative_date, rules_extract as _rules_extract, rules_sentiment as _rules_sentiment  # noqa: F401
from app.money import inr
from app.weeks import month_bounds, previous_week, week_bounds

log = logging.getLogger(__name__)

MIN_GROUP = int(os.environ.get("MIN_GROUP", "20"))      # anonymity: smallest group an analyst may see
REVIEW_THRESHOLD = 0.7                                   # below this, a transaction goes to the admin queue

# ---------------------------------------------------------------- extraction

def extract_entities(sms):
    """Pull amount, merchant, date and account from a bank/UPI SMS.

    Uses the fine-tuned DistilBERT NER model when it is available (see app/nlp.py). Any field the model
    misses is filled in by the rules, and the result says which was used. Without a model: rules only."""
    rules = _rules_extract(sms)
    if not nlp.available("ner"):
        return _with_real_date(rules, rules)
    try:
        bert = nlp.read_sms(sms or "")
    except Exception:  # noqa: BLE001 - never fail the request because of the model
        log.exception("NER model failed; using rules")
        return _with_real_date(rules, rules)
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
    return _with_real_date(out, rules)


def _with_real_date(out, rules):
    """Typed text such as "paid 200 to Ramesh yesterday": the model was trained on bank SMS dates only, so when
    the rules find today / yesterday / day before yesterday they decide the date, and it is shown as a real
    date (14-12-2026) straight away. date_text keeps the words so the app can still highlight them."""
    day = resolve_relative_date(rules.get("date"))
    if day is None:
        return out
    return {**out, "date": day.strftime("%d-%m-%Y"), "date_text": rules["date"]}


# ---------------------------------------------------------------- sentiment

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


# ---------------------------------------------------------------- merchants

_CATEGORY_KEYWORDS = [   # checked in this order; the first category with a matching word wins
    ("Cash Withdrawal", ("atm", "cash withdrawal", "cash wdl", "nfs")),
    ("Income", ("salary", "payroll", "stipend", "wages", "bonus", "interest credit")),
    ("EMI and Loans", ("emi", "loan", "finance ltd", "financial services", "capital", "credit card payment", "nach")),
    ("Insurance", ("insurance", "lic", "policy", "premium", "assurance")),
    ("Investments", ("mutual fund", "sip", "zerodha", "groww", "upstox", "stocks", "demat", "nps", "ppf")),
    ("Rent and Housing", ("rent", "landlord", "society", "maintenance", "pg", "hostel", "apartment", "flat no")),
    ("Education", ("school", "college", "university", "tuition", "coaching", "academy", "classes", "fees",
                   "course", "institute", "exam")),
    ("Health", ("medical", "pharma", "chemist", "clinic", "hospital", "pharmacy", "diagnostic", "lab",
                "dental", "doctor", "medicos", "medicals")),
    ("Groceries", ("kirana", "grocery", "groceries", "supermarket", "mart", "provision", "dairy", "vegetable",
                   "vegetables", "veggies", "fruits", "fruit", "milk", "general store", "departmental", "fresh", "meat",
                   "chicken", "fish", "eggs", "bread", "atta", "ration")),
    ("Food Delivery", ("restaurant", "cafe", "food", "foods", "pizza", "biryani", "dhaba", "kitchen", "bakery", "sweets",
                       "tea", "chai", "coffee", "juice", "cold drink", "drinks", "snacks", "canteen", "mess",
                       "tiffin", "burger", "momos", "hotel", "lassi", "ice cream", "chaat")),
    ("Fitness", ("gym", "gyms", "fitness", "yoga", "cult", "sports club")),
    ("Personal Care", ("salon", "parlour", "parlor", "spa", "barber", "beauty", "grooming", "haircut")),
    ("Home Services", ("electrician", "plumber", "laundry", "dry clean", "maid", "carpenter", "pest", "repair",
                       "urban company")),
    ("Fuel", ("petrol", "fuel", "diesel", "pump", "filling", "cng")),
    ("Bills and Utilities", ("electricity", "recharge", "broadband", "gas", "water", "bill", "telecom", "power",
                             "bills", "postpaid", "prepaid", "dth", "wifi", "fibernet", "cylinder", "lpg")),
    ("Travel", ("cab", "cabs", "taxi", "travels", "rail", "airline", "airways", "metro", "bus", "tours", "auto",
                "rickshaw", "parking", "toll", "fastag", "flight", "train", "uber", "ola", "rapido")),
    ("Entertainment", ("cinema", "movie", "pvr", "inox", "games", "theatre", "concert", "event", "subscription",
                       "ott", "music")),
    ("Shopping", ("fashion", "retail", "mall", "garments", "electronics", "footwear", "clothing", "store",
                  "shop", "boutique", "stationery", "gift", "toys", "furniture")),
]

# Masked or phone-number UPI ids (*0429@okicici, 9876543210@ybl) and common first names are payments to
# people: "Transfers" rather than "Other".
_MASKED_OR_PHONE_VPA = re.compile(r"^(\*[\w.\-]*|\d{10})(@[\w.]+)?$")
_FIRST_NAMES = frozenset("""
aarav aditi aditya ajay akash amit amita anand anil anita anjali ankit anupam arjun arun asha ashok bhavna
bikash chandan deepa deepak dinesh divya gaurav geeta gopal hari harish hemant jyoti kamal karan kavita kiran
krishna kumar lakshmi lalit madhu mahesh manish manju manoj meena mohan mukesh nandini naresh neha nikhil
nisha pankaj pooja prakash pramod prasad pratik prem priya rahul raj rajesh raju rakesh ram ramesh rani ravi
rekha ritu rohit sachin sagar sandeep sanjay santosh sarita satish seema shalini shankar sharad shivam shweta
sneha sonia subhash suman sunil sunita suresh swati tarun usha vijay vikas vinod vishal yogesh mr mrs ms smt shri
""".split())


def _has_word(text, word):
    """Short keywords must be whole words ("emi" is not in "premium"); longer ones may sit inside a name."""
    word = word.strip()
    if len(word) <= 4:
        return re.search(rf"\b{re.escape(word)}\b", text) is not None
    return word in text


def _looks_like_person(name):
    words = [w for w in re.split(r"[\s.]+", name.strip().lower()) if w]
    return 1 <= len(words) <= 4 and all(w.isalpha() for w in words) and words[0] in _FIRST_NAMES


def category_for_name(raw):
    """Category for a new payee by keyword, or a person-to-person transfer; ("Other", "default") if unknown."""
    raw = (raw or "").strip()
    name = raw.split("@")[0] if "@" in raw else raw
    lowered = name.lower()
    for cat, words in _CATEGORY_KEYWORDS:
        if any(_has_word(lowered, w) for w in words):
            return cat, "rule"
    if _MASKED_OR_PHONE_VPA.match(raw) or _looks_like_person(name):
        return "Transfers", "rule"
    return "Other", "default"


def recategorize_others(db):
    """Re-run the category rules on payees still filed under Other (for example after new categories)."""
    moved = []
    for m in db.all("SELECT m.id, m.name, m.upi_vpa FROM merchants m JOIN categories c ON c.id = m.category_id "
                    "WHERE c.name = 'Other'"):
        cat, _ = category_for_name(m["upi_vpa"] or m["name"])
        if cat == "Other":
            cat, _ = category_for_name(m["name"])
        if cat != "Other":
            db.run("UPDATE merchants SET category_id = (SELECT id FROM categories WHERE name = :c) WHERE id = :i",
                   c=cat, i=m["id"])
            moved.append({"merchant": m["name"], "category": cat})
    return moved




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
    category, source = category_for_name(raw)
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
    if last4 in ("", None):
        last4 = None
    elif not re.fullmatch(r"\d{3,4}", str(last4)):
        raise ValueError("account_last4 must be the last 3 or 4 digits")
    merchant = categorize_merchant(db, fields["merchant"]) if fields.get("merchant") else None
    merchant_id = merchant["merchant_id"] if merchant else None
    category, category_id = (merchant["category"] if merchant else None), None
    chosen = (fields.get("category") or "").strip()
    if chosen and chosen != category:   # the customer picked another category in the dropdown
        row = db.one("SELECT id, name FROM categories WHERE lower(name) = lower(:c)", c=chosen)
        if not row:
            raise ValueError(f"unknown category {chosen!r}")
        category, category_id = row["name"], row["id"]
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
        "ner_confidence, status, category_id) VALUES (:u, :a, :t, :m, :d, :l, :c, :s, :k) RETURNING id",
        u=user_id, a=float(amount), t=txn_type, m=merchant_id,
        d=txn_date, l=last4, c=conf, s=status, k=category_id,
    )
    return {"id": row["id"], "status": status, "category": category or "Other"}


def list_categories(db):
    return [r["name"] for r in db.all("SELECT name FROM categories ORDER BY name = 'Other', name")]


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
        LEFT JOIN categories c ON c.id = coalesce(t.category_id, m.category_id)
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
        LEFT JOIN categories c ON c.id = coalesce(t.category_id, m.category_id)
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
    LEFT JOIN merchants m ON m.id = t.merchant_id
    JOIN categories c ON c.id = coalesce(t.category_id, m.category_id)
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
        LEFT JOIN merchants m ON m.id = t.merchant_id
        JOIN categories c ON c.id = coalesce(t.category_id, m.category_id)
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
        LEFT JOIN categories c ON c.id = coalesce(t.category_id, m.category_id)
        WHERE t.status = 'needs_review'
        ORDER BY t.created_at
        LIMIT :n
        """,
        n=limit,
    )
    for r in rows:
        r["txn_date"] = r["txn_date"].isoformat()
    return {"items": rows}
