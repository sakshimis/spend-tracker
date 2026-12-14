"""Training data for the two models.

SMS: template messages with exact labels by construction, plus Groq-written messages labelled by Groq.
Notes: written and labelled by Groq. Labels are character spans, so any tokenizer can use them.

Fields: AMOUNT (transaction amount with currency), MERCHANT (payee/payer name or UPI id),
DATE (as written), ACCOUNT (masked account or card number).
"""
import random
import re

FIELDS = ("AMOUNT", "MERCHANT", "DATE", "ACCOUNT")
NER_LABELS = ["O"] + [f"{p}-{f}" for f in FIELDS for p in ("B", "I")]
MOOD_LABELS = ["positive", "neutral", "negative", "regret"]

BANKS = [("HDFC Bank", "HDFCBK"), ("ICICI Bank", "ICICIB"), ("SBI", "SBIINB"), ("Axis Bank", "AXISBK"),
         ("Kotak Bank", "KOTAKB"), ("PNB", "PNBSMS"), ("Bank of Baroda", "BOBTXN"), ("Yes Bank", "YESBNK"),
         ("IDFC FIRST Bank", "IDFCFB"), ("Canara Bank", "CANBNK"), ("Union Bank", "UNIONB"), ("IndusInd Bank", "INDUSB")]

SHOPS = ["Swiggy", "Zomato", "Dominos", "Blinkit", "Zepto", "BigBasket", "DMart", "Uber", "Ola", "IRCTC",
         "Amazon", "Flipkart", "Myntra", "Ajio", "Nykaa", "BookMyShow", "PVR Cinemas", "Netflix", "Spotify",
         "Airtel", "Jio", "Tata Power", "BESCOM", "Indian Oil", "HP Petrol Pump", "Bharat Petroleum", "Apollo Pharmacy",
         "MedPlus", "Croma", "Reliance Digital", "Decathlon", "Starbucks", "Cafe Coffee Day", "Haldirams",
         "Sharma Kirana Store", "Gupta General Store", "Shree Balaji Medicals", "Annapurna Dhaba", "Lenskart",
         "MakeMyTrip", "Rapido", "Cult Fit", "Urban Company", "Pizza Hut", "KFC", "McDonalds", "Chai Point"]
PEOPLE = ["Rahul Sharma", "Priya Verma", "Amit Kumar", "Sneha Patel", "Vikram Singh", "Anjali Gupta", "Rohan Mehta",
          "Kavya Nair", "Arjun Reddy", "Pooja Iyer", "Sanjay Yadav", "Neha Joshi", "RAMESH K", "SURESH BABU",
          "Mohammed Irfan", "Fatima Shaikh", "Harpreet Kaur", "Deepak Chauhan"]
FIRST = ["Ramesh", "Sunita", "Bikash", "Lipika", "Debasis", "Mamata", "Prakash", "Swati", "Kiran", "Manoj", "Rekha",
         "Santosh", "Bhagyashree", "Chandan", "Ganesh", "Jyotsna", "Pradeep", "Sarojini", "Tapan", "Usha", "Venkatesh",
         "Lakshmi", "Murugan", "Senthil", "Anitha", "Subrata", "Moumita", "Rajib", "Farhan", "Nasreen", "Gurpreet",
         "Balwinder", "Hemant", "Kamala", "Nilesh", "Ashwini", "Sudhir", "Pratima", "Ajay", "Bharati"]
LAST = ["Mohanty", "Behera", "Nayak", "Sahoo", "Mishra", "Panda", "Das", "Rout", "Swain", "Pradhan", "Jena", "Biswal",
        "Chatterjee", "Banerjee", "Ghosh", "Pillai", "Menon", "Krishnan", "Subramanian", "Naidu", "Rao", "Patil",
        "Deshmukh", "Kulkarni", "Jadhav", "Sandhu", "Gill", "Khan", "Ansari", "Qureshi", "Tiwari", "Pandey", "Dubey",
        "Agarwal", "Bansal", "Saxena", "Thakur", "Rawat", "Negi", "Bora"]
BIZ_HEAD = ["Sri", "New", "Maa", "Jai", "Shree", "Royal", "City", "Om", "Laxmi", "Ganesh", "Sai", "Durga", "Annapurna",
            "Krishna", "Bharat", "Super", "Fresh", "Golden"]
BIZ_TAIL = ["Traders", "Medical Hall", "Kirana", "Sweets", "Hotel", "Enterprises", "Fuel Station", "Tiffin Centre",
            "Mobile Shop", "Stores", "Bakery", "Pharmacy", "Fruits", "Dhaba", "Electricals", "Tea Stall", "Garments",
            "Restaurant", "Agencies", "Supermarket"]
BILLERS = ["BAJAJ FINANCE LTD", "HDB FINANCIAL SERVICES", "TATA CAPITAL", "LIC OF INDIA", "ICICI PRUDENTIAL",
           "AXIS MUTUAL FUND", "SBI CARDS", "HDFC LIFE", "MUTHOOT FINANCE", "ADITYA BIRLA CAPITAL"]
HANDLES = ["ybl", "okaxis", "okhdfcbank", "oksbi", "okicici", "paytm", "apl", "ibl", "axl", "upi", "hdfcbank", "icici"]
ATMS = ["ATM HDFC0001234", "ICICI ATM ANDHERI", "SBI ATM KORAMANGALA", "ATM S1AW0456", "AXIS ATM SECTOR 18"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# {FIELD} placeholders are labelled; {bank}, {short}, {ref}, {bal}, {time}, {phone}, {last4} are not.
DEBIT = [
    "Dear Customer, {AMOUNT} has been debited from your A/c {ACCOUNT} on {DATE} to VPA {MERCHANT} (UPI Ref No {ref}). If not done by you, call {phone}. -{short}",
    "{AMOUNT} spent on {bank} Card {ACCOUNT} at {MERCHANT} on {DATE}. Avl Lmt: {bal}. Not you? SMS BLOCK {last4} to {phone}",
    "Sent {AMOUNT} from {bank} A/C {ACCOUNT} To {MERCHANT} On {DATE} Ref {ref} Not You? Call {phone}/SMS BLOCK UPI to {phone}",
    "Your A/c {ACCOUNT} is debited for {AMOUNT} on {DATE} {time} and credited to {MERCHANT} (UPI Ref no {ref}). Avl Bal {bal}",
    "{AMOUNT} withdrawn from A/c {ACCOUNT} on {DATE} at {MERCHANT}. Avl Bal {bal} -{short}",
    "Txn of {AMOUNT} done on {bank} Credit Card {ACCOUNT} at {MERCHANT} on {DATE}. Total avl limit {bal}.",
    "{short}: Paid {AMOUNT} to {MERCHANT} from A/c {ACCOUNT} on {DATE}. UPI:{ref}",
    "{AMOUNT} paid to {MERCHANT} via UPI from {bank} a/c {ACCOUNT}. Ref {ref}. Not you? Call {phone}",
    "Alert: You have spent {AMOUNT} on your {bank} Debit Card {ACCOUNT} at {MERCHANT} on {DATE} {time}.",
    "A/c {ACCOUNT} debited by {AMOUNT} on {DATE} trf to {MERCHANT} Refno {ref}. If not u? call {phone}-{short}",
    # added after the real-SMS test: payee just before "credited", payee masked, no-date auto-debits, card UPI txns
    "{bank} Acct {ACCOUNT} debited for {AMOUNT} on {DATE}; {MERCHANT} credited. UPI:{ref}. Call {phone} for dispute. SMS BLOCK {last4} to {phone}.",
    "{bank} Acct {ACCOUNT} debited for {AMOUNT} on {DATE}; {MERCHANT} credited. UPI:{ref}.",
    "PAYMENT ALERT! \n{AMOUNT} deducted from {bank} A/C No {ACCOUNT} towards {MERCHANT} UMRN: {umrn}",
    "Txn {AMOUNT}\nOn {bank} Card {ACCOUNT}\nAt {MERCHANT} \nby UPI {ref}\nOn {DATE}\nNot You?\nCall {phone}/SMS BLOCK CC {last4} to {phone}",
]
CREDIT = [
    "Dear Customer, your A/c {ACCOUNT} has been credited with {AMOUNT} on {DATE} by {MERCHANT}. Avl Bal: {bal}",
    "{AMOUNT} credited to your A/c {ACCOUNT} on {DATE} from VPA {MERCHANT} (UPI Ref {ref}) -{short}",
    "Received {AMOUNT} in your {bank} account {ACCOUNT} from {MERCHANT} on {DATE}.",
    "IMPS: Your a/c {ACCOUNT} credited by {AMOUNT} on {DATE} by a/c linked to {MERCHANT}. Ref {ref}",
    "{short}: A/c {ACCOUNT} Credited INR with {AMOUNT} on {DATE} {time} by {MERCHANT}. Avl bal {bal}",
    "Money received! {AMOUNT} from {MERCHANT} credited to {bank} a/c {ACCOUNT}. UPI Ref {ref}",
    "Dear Customer, Acct {ACCOUNT} is credited with {AMOUNT} on {DATE} from {MERCHANT}. UPI:{ref}-{bank}.",
    "Credit Alert!\n{AMOUNT} credited to {bank} A/c {ACCOUNT} on {DATE} from VPA {MERCHANT} (UPI {ref})",
]
# Formats kept out of training so the test set includes layouts the model has never seen.
TEST_ONLY = {("debit", 8), ("debit", 9), ("credit", 5)}


def indian_number(n):
    whole, frac = f"{n:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join(groups + [tail]) + "." + frac


def _amount(rng):
    value = round(rng.choice([rng.uniform(10, 999), rng.uniform(100, 5000), rng.uniform(1000, 90000)]), rng.choice([0, 2]))
    num = indian_number(value)
    if rng.random() < 0.3:
        num = num.replace(",", "")
    if num.endswith(".00") and rng.random() < 0.4:
        num = num[:-3]
    style = rng.choice(["Rs.{}", "Rs {}", "INR {}", "INR{}", "₹{}", "Rs.{}/-", "RS.{}", "inr {}"])
    return style.format(num)


def _account(rng):
    d = f"{rng.randint(0, 9999):04d}" if rng.random() < 0.8 else f"{rng.randint(100, 999)}"
    return rng.choice(["XX{}", "XXXX{}", "**{}", "x{}", "XXXXXXXX{}", "*{}", "ending {}"]).format(d)


def _date(rng):
    d, m, y = rng.randint(1, 28), rng.randint(1, 12), rng.choice([2025, 2026])
    mon = MONTHS[m - 1]
    return rng.choice([
        f"{d:02d}-{m:02d}-{y % 100:02d}", f"{d:02d}/{m:02d}/{y}", f"{d:02d}-{mon}-{y % 100:02d}",
        f"{d:02d}{mon}{y % 100:02d}", f"{y}-{m:02d}-{d:02d}", f"{d:02d}-{mon.upper()}-{y}",
        f"{d:02d}.{m:02d}.{y % 100:02d}", f"{d} {mon} {y}", f"{d:02d}/{m:02d}/{y % 100:02d}",
        f"{d:02d}-{m:02d}",
    ])


def _merchant_kind(template):
    if "withdrawn" in template:
        return "atm"
    if "UMRN" in template:
        return "biller"
    if "Credit Alert!" in template or "by UPI {ref}" in template:
        return "masked"
    if "{MERCHANT} credited. UPI" in template or "from {MERCHANT}. UPI:" in template:
        return "name"
    return "any"


def _person(rng):
    name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
    r = rng.random()
    if r < 0.15:
        name = f"{rng.choice(FIRST)[0]} {name}"                      # an initial first: "P Ramesh Mohanty"
    elif r < 0.25:
        name = f"{rng.choice(['Mr', 'Mrs', 'Ms'])} {name}"
    elif r < 0.35:
        name = f"{rng.choice(FIRST)} {rng.choice(['Kumar', 'Chandra', 'Prasad', 'Ranjan'])} {rng.choice(LAST)}"
    return name


def _business(rng):
    return f"{rng.choice(BIZ_HEAD)} {rng.choice(BIZ_TAIL)}" if rng.random() < 0.7 else rng.choice(SHOPS)


def _bank_name(rng):
    """A payee as a bank prints it: often upper case and cut to 15 characters ("LAXMI PRIYA BAR")."""
    who = _person(rng) if rng.random() < 0.65 else _business(rng)
    if rng.random() < 0.5:
        who = who.upper()
    if rng.random() < 0.4 and len(who) > 15:
        who = who[:15].rstrip()
    return who


def _masked_vpa(rng):
    who = rng.choice([f"{rng.randint(0, 9999):04d}", f"{rng.randint(10, 99)}-{rng.randint(1, 9)}",
                      re.sub(r"[^a-z0-9]", "", rng.choice(FIRST + LAST).lower())[-4:], f"{rng.randint(100, 999)}"])
    return f"*{who}@{rng.choice(HANDLES)}"


def _merchant(rng, kind):
    if kind == "atm":
        return rng.choice(ATMS)
    if kind == "name":
        return _bank_name(rng)
    if kind == "masked":
        return _masked_vpa(rng) if rng.random() < 0.8 else f"{re.sub(r'[^a-z0-9]', '', _person(rng).lower())[:10]}@{rng.choice(HANDLES)}"
    if kind == "biller":
        return rng.choice(BILLERS)
    who = rng.choice(SHOPS + PEOPLE)
    if rng.random() < 0.5:
        base = re.sub(r"[^a-z0-9]", "", who.lower())[:12] or "pay"
        if rng.random() < 0.3:
            base = f"{rng.randint(6000000000, 9999999999)}"
        return f"{base}@{rng.choice(HANDLES)}"
    return who.upper() if rng.random() < 0.3 else who


def render(template, values):
    """Fill a template; return (text, spans) where spans are (start, end, FIELD)."""
    out, spans, pos = [], [], 0
    for piece in re.split(r"(\{[A-Za-z0-9]+\})", template):
        if piece.startswith("{") and piece.endswith("}"):
            key = piece[1:-1]
            val = str(values[key])
            if key in FIELDS:
                spans.append((pos, pos + len(val), key))
            out.append(val)
            pos += len(val)
        else:
            out.append(piece)
            pos += len(piece)
    return "".join(out), spans


def template_sms(n, seed=0, split="train"):
    """n template messages. split="train" avoids TEST_ONLY formats; split="test" uses only them."""
    rng = random.Random(seed)
    pool = [(t, kind, i) for kind, ts in (("debit", DEBIT), ("credit", CREDIT)) for i, t in enumerate(ts)]
    if split == "train":
        pool = [p for p in pool if (p[1], p[2]) not in TEST_ONLY]
    else:
        pool = [p for p in pool if (p[1], p[2]) in TEST_ONLY]
    rows = []
    for k in range(n):
        template, kind, idx = rng.choice(pool)
        bank, short = rng.choice(BANKS)
        acct = _account(rng)
        values = {"AMOUNT": _amount(rng), "ACCOUNT": acct, "DATE": _date(rng),
                  "MERCHANT": _merchant(rng, _merchant_kind(template)),
                  "umrn": f"{short[:4]}{rng.randint(10 ** 15, 10 ** 16 - 1)}",
                  "bank": bank, "short": short, "ref": rng.randint(10 ** 11, 10 ** 12 - 1),
                  "bal": _amount(rng), "time": f"{rng.randint(0, 23):02d}:{rng.randint(0, 59):02d}",
                  "phone": rng.choice(["18002586161", "1800-425-3800", "18001035577", "022-61606161"]),
                  "last4": re.sub(r"\D", "", acct)[-4:]}
        text, spans = render(template, values)
        if rng.random() < 0.1:
            text = text.upper()
        rows.append({"id": f"t{split[:2]}{seed}-{k}", "text": text, "spans": spans, "txn_type": kind,
                     "source": "template", "format": f"{kind}-{idx}"})
    return rows


# ---------------------------------------------------------------- spans from field strings

def spans_from_fields(text, fields):
    """Turn {"amount": "Rs 500", "merchant": ..., "date": ..., "account": ...} (exact substrings or None)
    into spans. Returns None if a given value is not found in the text."""
    spans = []
    for key, label in (("amount", "AMOUNT"), ("merchant", "MERCHANT"), ("date", "DATE"), ("account", "ACCOUNT")):
        value = (fields.get(key) or "").strip()
        if not value or value.lower() in ("null", "none", "n/a"):
            continue
        start = text.find(value)
        if start < 0:
            start = text.lower().find(value.lower())
        if start < 0:
            return None
        spans.append((start, start + len(value), label))
    spans.sort()
    for a, b in zip(spans, spans[1:]):
        if a[1] > b[0]:
            return None          # overlapping fields: the labels are not usable
    return spans


def fields_from_spans(text, spans):
    out = {"amount": None, "merchant": None, "date": None, "account": None}
    for start, end, label in spans:
        out[label.lower()] = text[start:end]
    return out


# ---------------------------------------------------------------- token labels

def token_tags(offsets, spans):
    """Tag every real token by the span it falls in: B- for the first token of a span, I- after it.
    Special tokens (empty offsets) get None so the loss ignores them."""
    tags, prev_span = [], None
    for start, end in offsets:
        if start == end:
            tags.append(None)
            prev_span = None
            continue
        hit = next((s for s in spans if s[0] <= start < s[1]), None)
        if hit is None:
            tags.append("O")
            prev_span = None
        else:
            tags.append(("I-" if hit == prev_span else "B-") + hit[2])
            prev_span = hit
    return tags


# ---------------------------------------------------------------- Groq prompts

SMS_PROMPT = """Write {n} different, realistic transaction SMS messages that {bank} sends to customers in India.
Mix: UPI payments to shops and to people, debit card and credit card spends, ATM withdrawals, NEFT/IMPS and UPI money
received, bill payments. Vary wording, length, abbreviations and capitalisation the way real bank SMS do. Some
messages show the available balance or limit, some have no date, some give the time. Use made-up but realistic
amounts, masked account/card numbers (like XX1234), UPI ids and merchant or person names.

For each message also copy these parts EXACTLY as they appear in it (same characters, same case), or null:
- amount: the transaction amount including the currency text (e.g. "Rs.1,250.00"), never the balance
- merchant: who was paid or who paid (shop name, person name, UPI id or ATM)
- date: the transaction date as written
- account: the masked account or card number as written (e.g. "XX1234", "**5678")
- txn_type: "debit" or "credit"

Reply with JSON only: {{"messages": [{{"sms": "...", "amount": "...", "merchant": "...", "date": "...", "account": "...", "txn_type": "debit"}}]}}"""

NOTE_STYLES = {
    "english": "in plain everyday English",
    "hinglish": "in Hinglish (Hindi words written in English letters, mixed with English), like 'bekaar tha yaar'",
    "casual": "in very casual texting style: lowercase, short forms, a typo or two, maybe an emoji",
}
NOTE_MEANING = {
    "positive": "happy or satisfied with the purchase: it was good, worth it, enjoyed it",
    "neutral": "purely factual with no feeling at all, like a label for the payment ('monthly rent', 'groceries for the week')",
    "negative": "unhappy with the product, price or service (bad quality, late, overpriced) but NOT saying they regret buying",
    "regret": "regretting the spend itself: impulse buy, didn't need it, waste of money, shouldn't have bought it",
}
NOTE_TOPICS = ["food delivery and restaurants", "groceries and household", "shopping, clothes and gadgets",
               "travel, cabs and fuel", "bills, subscriptions and recharges", "movies, outings and gifts"]
NOTE_PROMPT = """Write {n} different short notes (3 to 15 words each) that people in India add to a {topic} payment in
a spending-tracker app. Every note must clearly be {meaning}. Write them {style}. Vary the shops, items and situations.
Reply with JSON only: {{"notes": ["...", "..."]}}"""

SMS_BASELINE_PROMPT = """From this Indian bank SMS, copy these parts exactly as written, or null if missing:
amount (the transaction amount with currency text, not the balance), merchant (who was paid or who paid: shop,
person, UPI id or ATM), date (transaction date), account (masked account or card number).
Reply with JSON only: {{"amount": ..., "merchant": ..., "date": ..., "account": ...}}

SMS: {sms}"""

NOTE_BASELINE_PROMPT = """Classify this note a person wrote about a payment into exactly one label:
positive = happy or satisfied with it; neutral = factual, no feeling; negative = unhappy with the product, price or
service; regret = regrets spending at all (impulse, didn't need it, waste).
Reply with JSON only: {{"label": "positive|neutral|negative|regret"}}

Note: {note}"""
