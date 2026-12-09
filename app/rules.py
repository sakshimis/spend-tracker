"""Rule-based SMS reading and note scoring.

Used as the baseline in the NLP evaluation, and as the fall-back when the BERT models are not available.
Pure functions with no database access, so the training notebook can import this file as it is.
"""
import datetime as dt
import re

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


def rules_extract(sms):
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


_REGRET = ("didn't need", "did not need", "dont need", "don't need", "regret", "waste", "impulse",
           "shouldn't have", "should not have", "unnecessary", "bekaar", "faltu", "overspent",
           "not worth", "kyun liya")
_NEGATIVE = ("bad", "terrible", "overpriced", "expensive", "worst", "awful", "disappointed", "cold food")
_POSITIVE = ("great", "worth it", "love", "happy", "good", "awesome", "amazing", "enjoyed",
             "mast", "badhiya", "accha", "delicious", "nice")


def rules_sentiment(text):
    """Keyword version of classify_sentiment."""
    t = (text or "").lower()
    if any(k in t for k in _REGRET):
        return {"sentiment": "negative", "impulse_or_regret": True, "confidence": 0.6, "method": "rules"}
    if any(re.search(rf"\b{re.escape(k)}\b", t) for k in _NEGATIVE):
        return {"sentiment": "negative", "impulse_or_regret": False, "confidence": 0.6, "method": "rules"}
    if any(re.search(rf"\b{re.escape(k)}\b", t) for k in _POSITIVE):
        return {"sentiment": "positive", "impulse_or_regret": False, "confidence": 0.6, "method": "rules"}
    return {"sentiment": "neutral", "impulse_or_regret": False, "confidence": 0.5, "method": "rules"}
