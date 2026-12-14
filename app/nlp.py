"""The two fine-tuned DistilBERT models, run with ONNX Runtime (no PyTorch in Lambda).

  ner   reads a bank/UPI SMS and tags AMOUNT, MERCHANT, DATE and ACCOUNT (token classification, BIO tags)
  mood  labels a transaction note positive / neutral / negative / regret (sequence classification)

Where the models come from:
  NLP_MODEL_DIR   a local folder with ner/ and mood/ (tests, local runs)
  NLP_MODEL_REPO  a Hugging Face model repo, e.g. "sakshimis/spend-tracker-nlp"; files are downloaded once
                  per Lambda instance into /tmp and reused
Neither set, or a model fails to load: callers fall back to the rule-based functions in tools.py.
"""
import json
import logging
import math
import os
import pathlib
import re
import shutil
import urllib.request

log = logging.getLogger(__name__)

CACHE = pathlib.Path(os.environ.get("NLP_CACHE_DIR", "/tmp/nlp-models"))
FILES = ("model.onnx", "tokenizer.json", "labels.json")
MAX_TOKENS = 128
FIELDS = ("AMOUNT", "MERCHANT", "DATE", "ACCOUNT")

_loaded = {}       # name -> (session, tokenizer, labels) or None if it failed


def reset():
    _loaded.clear()


def _fetch(url, dest):
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(url, timeout=60) as res, open(tmp, "wb") as fh:  # noqa: S310 - fixed https host
        shutil.copyfileobj(res, fh)
    tmp.rename(dest)


def _model_folder(name):
    local = os.environ.get("NLP_MODEL_DIR")
    if local:
        return pathlib.Path(local) / name
    repo = os.environ.get("NLP_MODEL_REPO")
    if not repo:
        return None
    folder = CACHE / repo.replace("/", "__") / name
    folder.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        target = folder / f
        if not target.exists():
            _fetch(f"https://huggingface.co/{repo}/resolve/main/{name}/{f}", target)
    return folder


def _load(name):
    if name in _loaded:
        return _loaded[name]
    try:
        folder = _model_folder(name)
        if folder is None:
            _loaded[name] = None
            return None
        import onnxruntime as ort
        from tokenizers import Tokenizer
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        session = ort.InferenceSession(str(folder / "model.onnx"), opts, providers=["CPUExecutionProvider"])
        tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        tokenizer.enable_truncation(MAX_TOKENS)
        tokenizer.no_padding()
        labels = json.loads((folder / "labels.json").read_text())
        _loaded[name] = (session, tokenizer, labels)
    except Exception:  # noqa: BLE001 - a missing or broken model must never break the app
        log.exception("could not load the %s model; using rules instead", name)
        _loaded[name] = None
    return _loaded[name]


def available(name):
    return _load(name) is not None


def _run(name, text):
    session, tokenizer, labels = _load(name)
    import numpy as np
    enc = tokenizer.encode(text)
    feeds = {"input_ids": np.array([enc.ids], dtype=np.int64),
             "attention_mask": np.array([enc.attention_mask], dtype=np.int64)}
    wanted = {i.name for i in session.get_inputs()}
    logits = session.run(None, {k: v for k, v in feeds.items() if k in wanted})[0][0]
    return enc, logits, labels


def _softmax(row):
    m = max(row)
    exps = [math.exp(x - m) for x in row]
    s = sum(exps)
    return [e / s for e in exps]


# ---------------------------------------------------------------- NER decoding

def decode_fields(text, offsets, tags, probs):
    """Join B-/I- tags into character spans; keep the most confident span per field.
    Returns {FIELD: (span_text, mean_probability)}."""
    spans = []          # [label, start, end, [probs]]
    current = None
    for (start, end), tag, p in zip(offsets, tags, probs):
        if start == end:            # special tokens like [CLS] have empty offsets
            current = None
            continue
        if tag == "O":
            current = None
            continue
        kind, label = tag.split("-", 1)
        if kind == "I" and current is not None and current[0] == label:
            current[2] = end
            current[3].append(p)
        else:
            current = [label, start, end, [p]]
            spans.append(current)
    merged = []   # "SUDARSANA" (B) + "BEHER" (B) separated only by spaces -> one name
    for span in spans:
        prev = merged[-1] if merged else None
        if prev and prev[0] == span[0] and not text[prev[2]:span[1]].strip():
            prev[2] = span[2]
            prev[3] = prev[3] + span[3]
        else:
            merged.append(list(span))
    best = {}
    for label, start, end, ps in merged:
        start, end = _whole_words(text, start, end)
        score = sum(ps) / len(ps)
        if label not in best or score > best[label][1]:
            best[label] = (text[start:end].strip(" .,;:-"), score)
    return best


def _whole_words(text, start, end):
    """Widen a span to whole words: a tag that starts inside "SANJUKTA" still returns the full name."""
    while start > 0 and text[start - 1].isalnum():
        start -= 1
    while end < len(text) and text[end].isalnum():
        end += 1
    return start, end


def to_amount(raw):
    m = re.search(r"\d[\d,]*(?:\.\d+)?", raw or "")
    return float(m.group(0).replace(",", "")) if m else None


def to_last4(raw):
    digits = re.findall(r"\d", raw or "")
    return "".join(digits[-4:]) if len(digits) >= 3 else None


def read_sms(sms):
    """Fields found by the NER model: {"amount", "merchant", "date", "account_last4", "scores"}."""
    enc, logits, labels = _run("ner", sms)
    tags, probs = [], []
    for row in logits:
        p = _softmax([float(x) for x in row])
        i = max(range(len(p)), key=p.__getitem__)
        tags.append(labels[i])
        probs.append(p[i])
    found = decode_fields(sms, enc.offsets, tags, probs)
    out = {
        "amount": to_amount(found["AMOUNT"][0]) if "AMOUNT" in found else None,
        "merchant": found["MERCHANT"][0] or None if "MERCHANT" in found else None,
        "date": found["DATE"][0] or None if "DATE" in found else None,
        "account_last4": to_last4(found["ACCOUNT"][0]) if "ACCOUNT" in found else None,
    }
    keys = {"AMOUNT": "amount", "MERCHANT": "merchant", "DATE": "date", "ACCOUNT": "account_last4"}
    out["scores"] = {keys[f]: round(found[f][1], 3) for f in FIELDS if f in found and out[keys[f]] is not None}
    return out


def read_mood(text):
    """{"label", "confidence"} from the mood model."""
    _, logits, labels = _run("mood", text)
    p = _softmax([float(x) for x in logits])
    i = max(range(len(p)), key=p.__getitem__)
    return {"label": labels[i], "confidence": round(p[i], 3)}
