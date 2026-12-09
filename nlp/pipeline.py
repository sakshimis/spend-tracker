"""The steps the two notebooks run, kept here so they can be tested outside Colab.

Notebook 1: generate_sms / generate_notes (Groq) -> build_datasets -> check sheets for hand-checking.
Notebook 2: read_checked_sms / read_checked_notes -> train (train.py) -> compare(...) -> results table.
"""
import json
import random
import time

from evaluate import mood_scores, sms_scores, table
from sms_data import (BANKS, MOOD_LABELS, NOTE_BASELINE_PROMPT, NOTE_MEANING, NOTE_PROMPT, NOTE_STYLES, NOTE_TOPICS,
                      SMS_BASELINE_PROMPT, SMS_PROMPT, fields_from_spans, spans_from_fields, template_sms)

SMS_SHEET_HEADER = ["id", "source", "sms", "amount", "merchant", "date", "account", "txn_type", "status"]
NOTE_SHEET_HEADER = ["id", "note", "label", "status"]


# ---------------------------------------------------------------- generation (resumable)

def _done_batches(path):
    if not path.exists():
        return set()
    return {json.loads(line)["batch"] for line in path.read_text().splitlines() if line.strip()}


def generate_sms(groq, raw_path, calls=25, per_call=20, log=print):
    done = _done_batches(raw_path)
    for b in range(calls):
        if b in done:
            continue
        bank = BANKS[b % len(BANKS)][0]
        try:
            data, _ = groq.json(SMS_PROMPT.format(n=per_call, bank=bank), max_tokens=5000)
        except Exception as exc:  # noqa: BLE001 - keep going; rerunning the cell retries failed batches
            log(f"SMS batch {b + 1}/{calls} failed: {exc}")
            continue
        with raw_path.open("a") as fh:
            fh.write(json.dumps({"batch": b, "bank": bank, "messages": data.get("messages", [])}) + "\n")
        log(f"SMS batch {b + 1}/{calls} done ({groq.tokens_used:,} tokens used so far)")


def note_jobs():
    """4 labels x 3 styles x 4 topics = 48 calls; topics rotate so all six appear."""
    jobs = []
    for li, label in enumerate(MOOD_LABELS):
        for si, style in enumerate(NOTE_STYLES):
            for k in range(4):
                jobs.append((label, style, NOTE_TOPICS[(li + si + k) % len(NOTE_TOPICS)]))
    return jobs


def generate_notes(groq, raw_path, per_call=25, log=print):
    done = _done_batches(raw_path)
    jobs = note_jobs()
    for b, (label, style, topic) in enumerate(jobs):
        if b in done:
            continue
        prompt = NOTE_PROMPT.format(n=per_call, topic=topic, meaning=NOTE_MEANING[label], style=NOTE_STYLES[style])
        try:
            data, _ = groq.json(prompt, max_tokens=2500)
        except Exception as exc:  # noqa: BLE001
            log(f"notes batch {b + 1}/{len(jobs)} failed: {exc}")
            continue
        with raw_path.open("a") as fh:
            fh.write(json.dumps({"batch": b, "label": label, "style": style, "topic": topic,
                                 "notes": data.get("notes", [])}) + "\n")
        log(f"notes batch {b + 1}/{len(jobs)} done ({groq.tokens_used:,} tokens used so far)")


# ---------------------------------------------------------------- parsing and splits

def parse_groq_sms(raw_path):
    """Keep messages whose copied fields really appear in the text. Returns (rows, rejected_count)."""
    rows, seen, rejected = [], set(), 0
    if not raw_path.exists():
        return rows, rejected
    for line in raw_path.read_text().splitlines():
        batch = json.loads(line)
        for i, m in enumerate(batch["messages"]):
            text = str(m.get("sms") or "").strip() if isinstance(m, dict) else ""
            spans = spans_from_fields(text, m) if text else None
            if not text or spans is None or not any(s[2] == "AMOUNT" for s in spans) or text.lower() in seen:
                rejected += 1
                continue
            seen.add(text.lower())
            kind = m.get("txn_type") if m.get("txn_type") in ("debit", "credit") else "debit"
            rows.append({"id": f"g{batch['batch']}-{i}", "text": text, "spans": spans, "txn_type": kind,
                         "source": "groq"})
    return rows, rejected


def parse_notes(raw_path):
    rows, seen = [], set()
    if not raw_path.exists():
        return rows
    for line in raw_path.read_text().splitlines():
        batch = json.loads(line)
        for i, note in enumerate(batch["notes"]):
            note = str(note).strip()
            if 2 <= len(note) <= 200 and note.lower() not in seen:
                seen.add(note.lower())
                rows.append({"id": f"n{batch['batch']}-{i}", "text": note, "label": batch["label"], "style": batch["style"]})
    return rows


def build_datasets(groq_sms, notes, template_train=1500, template_test=100, groq_test=100, notes_test_per_label=50, seed=42):
    """Test sets: Groq SMS + template SMS in held-out formats; notes balanced across labels. The rest is training data."""
    rng = random.Random(seed)
    groq_sms = groq_sms[:]
    rng.shuffle(groq_sms)
    sms_test = groq_sms[:groq_test] + template_sms(template_test, seed=seed + 1, split="test")
    sms_train = groq_sms[groq_test:] + template_sms(template_train, seed=seed, split="train")
    rng.shuffle(sms_train)
    notes_test, notes_train = [], []
    for label in MOOD_LABELS:
        group = [n for n in notes if n["label"] == label]
        rng.shuffle(group)
        notes_test += group[:notes_test_per_label]
        notes_train += group[notes_test_per_label:]
    rng.shuffle(notes_train)
    return {"sms_train": sms_train, "sms_test": sms_test, "notes_train": notes_train, "notes_test": notes_test}


def sms_sheet_rows(sms_test):
    """Rows for the hand-check sheet; Groq rows first because those need the closest look."""
    rows = [SMS_SHEET_HEADER]
    for r in sorted(sms_test, key=lambda r: r["source"] != "groq"):
        f = fields_from_spans(r["text"], r["spans"])
        rows.append([r["id"], r["source"], r["text"], f["amount"] or "", f["merchant"] or "", f["date"] or "",
                     f["account"] or "", r["txn_type"], ""])
    return rows


def note_sheet_rows(notes_test):
    return [NOTE_SHEET_HEADER] + [[n["id"], n["text"], n["label"], ""] for n in notes_test]


# ---------------------------------------------------------------- reading the checked sheets

def read_checked_sms(values):
    """values: the sheet as a list of rows (first row = header). Returns (test_rows, problems)."""
    header, *body = values
    idx = {h.strip().lower(): i for i, h in enumerate(header)}
    rows, problems = [], []
    for line_no, raw in enumerate(body, start=2):
        cell = lambda k: str(raw[idx[k]]).strip() if idx[k] < len(raw) else ""  # noqa: E731
        if cell("status").lower() == "drop" or not cell("sms"):
            continue
        fields = {k: cell(k) or None for k in ("amount", "merchant", "date", "account")}
        if not fields["amount"]:
            problems.append(f"row {line_no}: amount is empty")
            continue
        if spans_from_fields(cell("sms"), fields) is None:
            problems.append(f"row {line_no}: a field is not written exactly as in the SMS")
            continue
        kind = cell("txn_type").lower()
        rows.append({"id": cell("id"), "source": cell("source"), "text": cell("sms"), "fields": fields,
                     "txn_type": kind if kind in ("debit", "credit") else "debit"})
    return rows, problems


def read_checked_notes(values):
    header, *body = values
    idx = {h.strip().lower(): i for i, h in enumerate(header)}
    rows, problems = [], []
    for line_no, raw in enumerate(body, start=2):
        cell = lambda k: str(raw[idx[k]]).strip() if idx[k] < len(raw) else ""  # noqa: E731
        if cell("status").lower() == "drop" or not cell("note"):
            continue
        label = cell("label").lower()
        if label not in MOOD_LABELS:
            problems.append(f"row {line_no}: label must be one of {', '.join(MOOD_LABELS)}")
            continue
        rows.append({"id": cell("id"), "text": cell("note"), "label": label})
    return rows, problems


# ---------------------------------------------------------------- comparison

def _timed(fn, items):
    preds, started = [], time.perf_counter()
    for x in items:
        preds.append(fn(x))
    return preds, (time.perf_counter() - started) * 1000 / max(1, len(items))


def rules_sms(rules_extract, text):
    out = rules_extract(text)
    return {"amount": out["amount"], "merchant": out["merchant"], "date": out["date"], "account": out["account_last4"]}


def rules_mood(rules_sentiment, text):
    out = rules_sentiment(text)
    return "regret" if out["impulse_or_regret"] else out["sentiment"]


def groq_sms(groq, text):
    try:
        data, _ = groq.json(SMS_BASELINE_PROMPT.format(sms=text), max_tokens=600, temperature=0, expected_tokens=500)
    except Exception:  # noqa: BLE001 - a failed call counts as an empty answer
        return {"amount": None, "merchant": None, "date": None, "account": None}
    return {k: data.get(k) for k in ("amount", "merchant", "date", "account")}


def groq_mood(groq, text):
    try:
        data, _ = groq.json(NOTE_BASELINE_PROMPT.format(note=text), max_tokens=300, temperature=0, expected_tokens=300)
    except Exception:  # noqa: BLE001
        return "neutral"
    label = str(data.get("label", "")).lower().strip()
    return label if label in MOOD_LABELS else "neutral"


def compare(sms_test, notes_test, systems_sms, systems_mood):
    """systems_*: {"name": fn(text) -> prediction}. Returns (results dict, markdown text)."""
    gold_sms = [r["fields"] for r in sms_test]
    gold_mood = [r["label"] for r in notes_test]
    results = {"sms": {}, "notes": {}}
    for name, fn in systems_sms.items():
        preds, ms = _timed(fn, [r["text"] for r in sms_test])
        results["sms"][name] = {**sms_scores(gold_sms, preds), "ms_per_item": ms}
    for name, fn in systems_mood.items():
        preds, ms = _timed(fn, [r["text"] for r in notes_test])
        s = mood_scores(gold_mood, preds)
        results["notes"][name] = {"accuracy": s["accuracy"], "macro_f1": s["macro_f1"], "ms_per_item": ms,
                                  "f1_per_class": s["f1_per_class"], "confusion": s["confusion"]}
    md = (f"### SMS reading ({len(sms_test)} hand-checked messages)\n\n" + table(results["sms"]) +
          f"\n\n### Note mood ({len(notes_test)} hand-checked notes)\n\n" + table(results["notes"]))
    return results, md
