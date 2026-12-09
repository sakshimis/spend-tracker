"""Scoring for the comparison table: rules vs Groq zero-shot vs fine-tuned BERT.

SMS fields are compared on their values, so "Rs.1,250.00" and 1250.0 match and "XX1234" and "1234" match.
"""
import re
from collections import Counter

FIELD_KEYS = ("amount", "merchant", "date", "account")
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def norm_amount(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    m = re.search(r"\d[\d,]*(?:\.\d+)?", str(v))
    return round(float(m.group(0).replace(",", "")), 2) if m else None


def norm_account(v):
    digits = re.findall(r"\d", str(v or ""))
    return "".join(digits[-4:]) if len(digits) >= 3 else None


def norm_merchant(v):
    s = re.sub(r"[^a-z0-9@]", "", str(v or "").lower())
    return s or None


def norm_date(v):
    """Day-month-year as a tuple when the text can be read, else the squashed text."""
    s = str(v or "").strip().lower()
    if not s:
        return None
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        return (int(m.group(3)), int(m.group(2)), int(m.group(1)) % 100)
    m = re.search(r"(\d{1,2})[\s\-/.]*([a-z]{3})[a-z]*[\s\-/.,]*(\d{2,4})", s)
    if m and m.group(2) in _MONTHS:
        return (int(m.group(1)), _MONTHS[m.group(2)], int(m.group(3)) % 100)
    m = re.search(r"(\d{1,2})[\-/.](\d{1,2})[\-/.](\d{2,4})", s)
    if m:
        return (int(m.group(1)), int(m.group(2)), int(m.group(3)) % 100)
    return re.sub(r"\s+", "", s)


NORMALISE = {"amount": norm_amount, "merchant": norm_merchant, "date": norm_date, "account": norm_account}


def normalise(fields):
    return {k: NORMALISE[k](fields.get(k)) for k in FIELD_KEYS}


def sms_scores(golds, preds):
    """golds/preds: lists of {"amount", "merchant", "date", "account"} (text or values).
    Per-field accuracy, micro precision/recall/F1 over fields, and share of messages with every field right."""
    tp = fp = fn = 0
    right = Counter()
    all_right = 0
    for g, p in zip(golds, preds):
        g, p = normalise(g), normalise(p)
        ok_all = True
        for k in FIELD_KEYS:
            if g[k] == p[k]:
                right[k] += 1
                if g[k] is not None:
                    tp += 1
            else:
                ok_all = False
                if p[k] is not None:
                    fp += 1
                if g[k] is not None:
                    fn += 1
        all_right += ok_all
    n = len(golds) or 1
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    out = {f"{k}_accuracy": right[k] / n for k in FIELD_KEYS}
    out.update({"precision": precision, "recall": recall, "f1": f1, "all_fields_correct": all_right / n})
    return out


def mood_scores(golds, preds, labels=("positive", "neutral", "negative", "regret")):
    n = len(golds) or 1
    accuracy = sum(g == p for g, p in zip(golds, preds)) / n
    per_class = {}
    for c in labels:
        tp = sum(g == c and p == c for g, p in zip(golds, preds))
        fp = sum(g != c and p == c for g, p in zip(golds, preds))
        fn = sum(g == c and p != c for g, p in zip(golds, preds))
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        per_class[c] = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    confusion = {g: {p: sum(1 for a, b in zip(golds, preds) if a == g and b == p) for p in labels} for g in labels}
    return {"accuracy": accuracy, "macro_f1": sum(per_class.values()) / len(labels),
            "f1_per_class": per_class, "confusion": confusion}


def table(rows):
    """Markdown table from {"system": {...metrics}} with the metrics that all rows share."""
    systems = list(rows)
    keys = [k for k in rows[systems[0]] if all(k in rows[s] for s in systems) and isinstance(rows[systems[0]][k], (int, float))]
    head = "| System | " + " | ".join(k.replace("_", " ") for k in keys) + " |"
    sep = "|---" * (len(keys) + 1) + "|"
    lines = [head, sep]
    for s in systems:
        cells = []
        for k in keys:
            v = rows[s][k]
            cells.append(f"{v:.2f}" if "ms" in k.split("_") else f"{v * 100:.1f}%" if v <= 1 else f"{v:.2f}")
        lines.append(f"| {s} | " + " | ".join(cells) + " |")
    return "\n".join(lines)
