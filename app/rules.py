"""Rule-based SMS reading and note scoring.

Used as the baseline in the NLP evaluation, and as the fall-back when the BERT models are not available.
Pure functions with no database access, so the training notebook can import this file as it is.
"""
import datetime as dt
import re

_MONEY = r"(?:rs\.?|inr|₹|rupees?|rupaye|rupay|rupiya)"
_NUM = r"(\d[\d,]*(?:\.\d{1,2})?)"
_AMOUNT = re.compile(rf"{_MONEY}\s*{_NUM}", re.I)                          # Rs.500, ₹ 500, rupees 500
_AMOUNT_AFTER = re.compile(rf"{_NUM}\s*(?:{_MONEY}|/-|bucks)(?![a-z])", re.I)  # 500 rupees, 500 rs, 500/-
# Plain English without a currency word: "spent 120 on chai", "for 650", "paid me back 250".
_AMOUNT_BARE = re.compile(
    r"\b(?:for|of|paid|pay|spent|spend|gave|give|sent|send|got|received|back|transferred|cost|costs|worth|"
    r"bill|lent|returned|earned|won|collected|refunded|borrowed|deposited|withdrew|withdrawn)\s+(?:me\s+)?(?:back\s+)?(?:(?:my|the|our)\s+[A-Za-z]+\s+)?(?:about\s+|around\s+)?(\d[\d,]*(?:\.\d{1,2})?)\b(?![/-]\d)", re.I)
# Hinglish: "Kirana wale ko 300 diye" (the payee comes before "ko").
# "Paid my maid 3000", "gave the plumber ₹500": the payee sits between the verb and the amount.
_VERB_PAYEE = re.compile(r"\b(?:paid|pay|gave|give|sent|send)\s+(?:my|the|our)\s+([A-Za-z][A-Za-z ]{0,20}?)\s+"
                         r"(?:rs\.?\s*|₹\s*|inr\s*|rupees?\s*)?\d", re.I)
# "Spent rs 54500 on personal insurance": with no "to/at/from", what it was spent on.
_ON_WHAT = re.compile(r"\b(?:spent|spend|paid|pay|debited)\b.*?\bon\s+([A-Za-z][A-Za-z&' ]{1,40}?)"
                      r"(?=\s+(?:at|to|for|via|today|yesterday|from|using|through|on)\b|\s*[.,(!]|\s*$)", re.I)
_KO_PAYEE = re.compile(r"^\s*([A-Za-z][A-Za-z ]{0,30}?)\s+(?:wale\s+|wala\s+|wali\s+)?ko\b", re.I)
_ACCOUNT = re.compile(r"\b(?:a/c|ac|acct|account|card)\b\.?\s*(?:no\.?\s*)?[x*]+(\d{3,4})", re.I)
# Plain English: "to my account number 50067677899", "account no 1234": keep the last 4 digits only.
_ACCOUNT_FULL = re.compile(r"\b(?:a/c|ac|acct|account|card)\s*(?:number|num|no\.?)?\s*[:#]?\s*\d*?(\d{4})\b", re.I)
_DATE = re.compile(
    r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}[-/][A-Za-z]{3}[-/]\d{2,4}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{1,2}[A-Za-z]{3}\d{2,4}"
    r"|day before yesterday|yesterday|today|aaj)\b", re.I
)
_VPA = re.compile(r"\b([\w.\-]+@[a-z]+)\b", re.I)
_PAYEE = re.compile(
    r"\b(?:at|to|from|by)\s+([A-Za-z][A-Za-z0-9&.' ]{0,40}?)"
    r"(?=\s+(?:on|via|for|ref|upi|by|today|yesterday|through|using|in|into|as|to|from|and|with)\b|\s*[.,(!]|\s*$)",
    re.I,
)
# "Ramesh sent me 300", "Priya paid me back 500": the payer comes first.
_PAYER = re.compile(r"^\s*([A-Za-z][A-Za-z.' ]{0,30}?)\s+(?:sent|paid|gave|transferred|returned|refunded)\s+me\b",
                    re.I)
# Money that came to me, checked first: "sent me", "paid me", "gave me", "transferred to me", "returned".
_CREDIT_TO_ME = re.compile(
    r"\b(?:sent|paid|gave|transferred|returned|refunded|credited|deposited)\s+(?:to\s+)?me\b|"
    r"\b(?:paid|gave)\s+me\s+back\b", re.I)
# Bank wording plus everyday English and common Hinglish for money going out ...
_DEBIT_WORDS = re.compile(
    r"\b(debited|debit|spent|spend|spending|sent|send|paid|pay|paying|withdrawn|withdrew|withdraw|purchase|purchased|"
    r"bought|buy|gave|give|given|transferred|transfer|lent|lend|donated|donate|ordered|booked|recharged|"
    r"deducted|charged|tipped|kharcha|kharch|diya|diye|bheja|bheje)\b", re.I)
# ... and coming in.
_CREDIT_WORDS = re.compile(
    r"\b(credited|credit|received|receive|receiving|deposited|deposit|got|get|getting|earned|earn|won|"
    r"refund|refunded|cashback|reimbursed|reimbursement|returned|repaid|collected|borrowed|salary|income|"
    r"mila|mile|mili|aaye|aaya)\b", re.I)
_DATE_FORMATS = ("%d-%b-%y", "%d-%b-%Y", "%d/%b/%y", "%d/%b/%Y", "%Y-%m-%d", "%d/%m/%Y",
                 "%d/%m/%y", "%d-%m-%Y", "%d-%m-%y", "%d%b%y", "%d%b%Y")


def rules_extract(sms):
    """Rule-based version: regular expressions for amount, account, date and payee."""
    sms = sms or ""
    amount = _AMOUNT.search(sms) or _AMOUNT_AFTER.search(sms) or _AMOUNT_BARE.search(sms)
    account = _ACCOUNT.search(sms) or _ACCOUNT_FULL.search(sms)
    date = _DATE.search(sms)
    vpa = _VPA.search(sms)
    payer = _PAYER.search(sms)
    ko = _KO_PAYEE.search(sms)
    if vpa:
        payee = None
    elif payer and not _is_pronoun(payer.group(1)):
        payee = payer.group(1).strip()
    elif ko and not _is_pronoun(ko.group(1)):
        payee = ko.group(1).strip()
    elif _VERB_PAYEE.search(sms):
        payee = _VERB_PAYEE.search(sms).group(1).strip()
    else:
        payee = _first_real_payee(sms)
        if payee is None and _ON_WHAT.search(sms):
            payee = _ON_WHAT.search(sms).group(1).strip()
    merchant = vpa.group(1) if vpa else payee
    txn_type = txn_type_of(sms)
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


def txn_type_of(text):
    """"debit" or "credit" from the wording: bank SMS ("debited", "credited") and plain English
    ("I paid", "I got", "Ramesh sent me"). Money coming to me is checked first; with no clue, a debit."""
    if _CREDIT_TO_ME.search(text):
        return "credit"
    debit, credit = _DEBIT_WORDS.search(text), _CREDIT_WORDS.search(text)
    if debit and credit:   # both kinds of word: the one that comes first decides ("debited ...; X credited")
        return "debit" if debit.start() < credit.start() else "credit"
    if credit:
        return "credit"
    return "debit"


def _is_pronoun(word):
    return word.strip().lower() in ("i", "we", "you", "he", "she", "they", "someone", "somebody")


def _first_real_payee(sms):
    for m in _PAYEE.finditer(sms):
        name = re.sub(r"^(?:the|a|an|my|our)\s+", "", m.group(1).strip(" ."), flags=re.I)
        if name and not re.match(r"^(a/?c|ac|acct|account|card|your|my|me|him|her|them|someone|somebody|upi|cash|net ?banking|cheque|neft|imps)\b",
                                  name, re.I):
            return name
    return None


_RELATIVE_DAYS = {"today": 0, "aaj": 0, "yesterday": 1, "day before yesterday": 2}


def resolve_relative_date(word, today=None):
    """'today' / 'yesterday' / 'day before yesterday' (or 'aaj') -> the real date in India time, else None."""
    days = _RELATIVE_DAYS.get((word or "").strip().lower())
    if days is None:
        return None
    today = today or dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).date()
    return today - dt.timedelta(days=days)


def parse_date(raw, today=None):
    """A date from SMS formats, ISO, or "today" / "yesterday" / "day before yesterday" (India time)."""
    if isinstance(raw, dt.date):
        return raw
    word = (raw or "").strip().lower()
    if word == "" or word in _RELATIVE_DAYS:
        return resolve_relative_date(word or "today", today)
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
