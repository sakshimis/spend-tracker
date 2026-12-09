"""Fine-tune DistilBERT for the two tasks, then export each model to ONNX with int8 weights.

A plain PyTorch loop is used instead of the Trainer class so the code does not depend on
which transformers version Colab happens to have.
"""
import json
import pathlib
import random
import time

import torch
from torch.utils.data import DataLoader

from sms_data import MOOD_LABELS, NER_LABELS, token_tags

MAX_LEN = 128


# ---------------------------------------------------------------- datasets

def ner_examples(rows, tokenizer):
    label_id = {l: i for i, l in enumerate(NER_LABELS)}
    out = []
    for r in rows:
        enc = tokenizer(r["text"], truncation=True, max_length=MAX_LEN, return_offsets_mapping=True)
        tags = token_tags(enc["offset_mapping"], [tuple(s) for s in r["spans"]])
        out.append({"input_ids": enc["input_ids"], "attention_mask": enc["attention_mask"],
                    "labels": [-100 if t is None else label_id[t] for t in tags]})
    return out


def mood_examples(rows, tokenizer):
    label_id = {l: i for i, l in enumerate(MOOD_LABELS)}
    out = []
    for r in rows:
        enc = tokenizer(r["text"], truncation=True, max_length=MAX_LEN)
        out.append({"input_ids": enc["input_ids"], "attention_mask": enc["attention_mask"], "labels": label_id[r["label"]]})
    return out


def _collate(batch, pad_id):
    width = max(len(b["input_ids"]) for b in batch)
    ids = torch.full((len(batch), width), pad_id, dtype=torch.long)
    mask = torch.zeros((len(batch), width), dtype=torch.long)
    token_level = isinstance(batch[0]["labels"], list)
    labels = torch.full((len(batch), width), -100, dtype=torch.long) if token_level else torch.zeros(len(batch), dtype=torch.long)
    for i, b in enumerate(batch):
        n = len(b["input_ids"])
        ids[i, :n] = torch.tensor(b["input_ids"])
        mask[i, :n] = 1
        if token_level:
            labels[i, :n] = torch.tensor(b["labels"])
        else:
            labels[i] = b["labels"]
    return {"input_ids": ids, "attention_mask": mask, "labels": labels}


# ---------------------------------------------------------------- training

def fine_tune(model, tokenizer, train, val, epochs=4, batch_size=32, lr=5e-5, seed=42, log=print):
    """Train with AdamW and a linear warm-up/decay schedule; keep the weights with the best validation loss."""
    from transformers import get_linear_schedule_with_warmup
    random.seed(seed)
    torch.manual_seed(seed)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model.to(device)
    collate = lambda b: _collate(b, tokenizer.pad_token_id)  # noqa: E731
    train_dl = DataLoader(train, batch_size=batch_size, shuffle=True, collate_fn=collate)
    val_dl = DataLoader(val, batch_size=64, collate_fn=collate)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=0.01)
    steps = epochs * len(train_dl)
    sched = get_linear_schedule_with_warmup(opt, int(0.1 * steps), steps)
    best, best_state = float("inf"), None
    for epoch in range(1, epochs + 1):
        model.train()
        started, total = time.time(), 0.0
        for batch in train_dl:
            batch = {k: v.to(device) for k, v in batch.items()}
            loss = model(**batch).loss
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
            opt.zero_grad()
            total += loss.item()
        model.eval()
        val_loss = 0.0
        with torch.no_grad():
            for batch in val_dl:
                batch = {k: v.to(device) for k, v in batch.items()}
                val_loss += model(**batch).loss.item()
        val_loss /= max(1, len(val_dl))
        log(f"epoch {epoch}: train loss {total / max(1, len(train_dl)):.4f}, validation loss {val_loss:.4f} "
            f"({time.time() - started:.0f}s)")
        if val_loss < best:
            best, best_state = val_loss, {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    model.load_state_dict(best_state)
    model.to("cpu").eval()
    return model


# ---------------------------------------------------------------- export

class _LogitsOnly(torch.nn.Module):
    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, input_ids, attention_mask):
        return self.model(input_ids=input_ids, attention_mask=attention_mask).logits


def export_onnx(model, tokenizer, labels, out_dir, token_level):
    """Write model.onnx (int8 weights), tokenizer.json and labels.json; check the file loads in
    ONNX Runtime and gives the same answer as PyTorch. Returns the size in MB."""
    import onnx
    import onnxruntime as ort
    from onnxruntime.quantization import QuantType, quantize_dynamic

    out = pathlib.Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    fp32 = out / "model-fp32.onnx"
    sample = tokenizer("Rs 500 debited from A/c XX1234 on 09-12-26 to swiggy@ybl", return_tensors="pt")
    args = (sample["input_ids"], sample["attention_mask"])
    axes = {"input_ids": {0: "batch", 1: "tokens"}, "attention_mask": {0: "batch", 1: "tokens"},
            "logits": {0: "batch", 1: "tokens"} if token_level else {0: "batch"}}
    kwargs = dict(input_names=["input_ids", "attention_mask"], output_names=["logits"], dynamic_axes=axes,
                  opset_version=17, do_constant_folding=True)
    try:
        torch.onnx.export(_LogitsOnly(model), args, str(fp32), dynamo=False, **kwargs)
    except TypeError:                       # older PyTorch without the dynamo argument
        torch.onnx.export(_LogitsOnly(model), args, str(fp32), **kwargs)
    m = onnx.load(str(fp32))
    if m.ir_version > 8:                    # the Lambda's ONNX Runtime 1.19 reads IR version 10 at most
        m.ir_version = 8
        onnx.save(m, str(fp32))
    quantize_dynamic(str(fp32), str(out / "model.onnx"), weight_type=QuantType.QInt8)
    fp32.unlink()
    q = onnx.load(str(out / "model.onnx"))
    if q.ir_version > 9:                    # newer quantizers write a newer IR version; keep it readable by 1.19
        q.ir_version = 9
        onnx.save(q, str(out / "model.onnx"))
    tokenizer.backend_tokenizer.save(str(out / "tokenizer.json"))
    (out / "labels.json").write_text(json.dumps(labels))

    sess = ort.InferenceSession(str(out / "model.onnx"), providers=["CPUExecutionProvider"])
    got = sess.run(None, {"input_ids": sample["input_ids"].numpy(), "attention_mask": sample["attention_mask"].numpy()})[0]
    with torch.no_grad():
        want = _LogitsOnly(model)(*args).numpy()
    agree = (got.argmax(-1) == want.argmax(-1)).mean()
    size = (out / "model.onnx").stat().st_size / 1e6
    print(f"{out.name}: {size:.1f} MB, int8 vs float predictions agree on {agree * 100:.0f}% of the sample")
    return size


def load_base(kind, base="distilbert-base-uncased"):
    from transformers import AutoModelForSequenceClassification, AutoModelForTokenClassification, AutoTokenizer
    tok = AutoTokenizer.from_pretrained(base)
    labels = NER_LABELS if kind == "ner" else MOOD_LABELS
    cls = AutoModelForTokenClassification if kind == "ner" else AutoModelForSequenceClassification
    model = cls.from_pretrained(base, num_labels=len(labels), id2label=dict(enumerate(labels)),
                                label2id={l: i for i, l in enumerate(labels)})
    return model, tok
