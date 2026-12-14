"""BERT models at run time (ONNX). Tiny hand-made models stand in for the trained ones, so these tests
check the plumbing: tokenising, running the model, turning tags back into fields, and the fall-back to rules."""
import json

import numpy as np
import onnx
import pytest
from onnx import TensorProto, helper
from tokenizers import Tokenizer, models, normalizers, pre_tokenizers, processors

from app import nlp, tools

NER_LABELS = ["O", "B-AMOUNT", "I-AMOUNT", "B-MERCHANT", "I-MERCHANT", "B-DATE", "I-DATE", "B-ACCOUNT", "I-ACCOUNT"]
MOOD_LABELS = ["positive", "neutral", "negative", "regret"]

VOCAB = ["[PAD]", "[UNK]", "[CLS]", "[SEP]", "rs", ".", "500", "debited", "from", "a", "/", "c", "xx1234",
         "on", "09", "-", "12", "26", "to", "swiggy", "@", "ybl", "didn", "'", "t", "need", "this", "regret",
         "great", "dinner", "paid", "for", "groceries"]
# token -> tag the toy NER model will predict for it
NER_TAGS = {"rs": "B-AMOUNT", ".": "I-AMOUNT", "500": "I-AMOUNT", "xx1234": "B-ACCOUNT", "09": "B-DATE",
            "-": "I-DATE", "12": "I-DATE", "26": "I-DATE", "swiggy": "B-MERCHANT", "@": "I-MERCHANT", "ybl": "I-MERCHANT"}
MOOD_WORDS = {"regret": "regret", "need": "regret", "great": "positive", "paid": "neutral", "groceries": "neutral"}


def _tokenizer():
    tok = Tokenizer(models.WordPiece({w: i for i, w in enumerate(VOCAB)}, unk_token="[UNK]"))
    tok.normalizer = normalizers.BertNormalizer(lowercase=True)
    tok.pre_tokenizer = pre_tokenizers.BertPreTokenizer()
    tok.post_processor = processors.TemplateProcessing(
        single="[CLS] $A [SEP]", special_tokens=[("[CLS]", 2), ("[SEP]", 3)])
    return tok


def _table(labels, mapping, strength=8.0):
    table = np.zeros((len(VOCAB), len(labels)), dtype=np.float32)
    table[:, labels.index("O") if "O" in labels else labels.index("neutral")] = 1.0
    for word, label in mapping.items():
        table[VOCAB.index(word), labels.index(label)] = strength
    return table


def _ner_model():
    """logits[b, t, :] = table[input_ids[b, t]] (attention_mask accepted, unused)."""
    table = _table(NER_LABELS, NER_TAGS)
    nodes = [helper.make_node("Gather", ["W", "input_ids"], ["logits"], axis=0)]
    graph = helper.make_graph(
        nodes, "ner",
        [helper.make_tensor_value_info("input_ids", TensorProto.INT64, ["b", "t"]),
         helper.make_tensor_value_info("attention_mask", TensorProto.INT64, ["b", "t"])],
        [helper.make_tensor_value_info("logits", TensorProto.FLOAT, ["b", "t", len(NER_LABELS)])],
        [helper.make_tensor("W", TensorProto.FLOAT, table.shape, table.flatten())])
    return helper.make_model(graph, opset_imports=[helper.make_opsetid("", 14)], ir_version=8)


def _mood_model():
    """logits[b, :] = sum over tokens of table[input_ids[b, t]]."""
    table = _table(MOOD_LABELS, MOOD_WORDS)
    nodes = [helper.make_node("Gather", ["W", "input_ids"], ["g"], axis=0),
             helper.make_node("ReduceSum", ["g", "axes"], ["logits"], keepdims=0)]
    graph = helper.make_graph(
        nodes, "mood",
        [helper.make_tensor_value_info("input_ids", TensorProto.INT64, ["b", "t"]),
         helper.make_tensor_value_info("attention_mask", TensorProto.INT64, ["b", "t"])],
        [helper.make_tensor_value_info("logits", TensorProto.FLOAT, ["b", len(MOOD_LABELS)])],
        [helper.make_tensor("W", TensorProto.FLOAT, table.shape, table.flatten()),
         helper.make_tensor("axes", TensorProto.INT64, [1], [1])])
    return helper.make_model(graph, opset_imports=[helper.make_opsetid("", 14)], ir_version=8)


@pytest.fixture()
def model_dir(tmp_path, monkeypatch):
    for name, model, labels in (("ner", _ner_model(), NER_LABELS), ("mood", _mood_model(), MOOD_LABELS)):
        d = tmp_path / name
        d.mkdir()
        onnx.save(model, d / "model.onnx")
        _tokenizer().save(str(d / "tokenizer.json"))
        (d / "labels.json").write_text(json.dumps(labels))
    monkeypatch.setenv("NLP_MODEL_DIR", str(tmp_path))
    monkeypatch.delenv("NLP_MODEL_REPO", raising=False)
    nlp.reset()
    yield tmp_path
    nlp.reset()


@pytest.fixture()
def no_models(monkeypatch):
    monkeypatch.delenv("NLP_MODEL_DIR", raising=False)
    monkeypatch.delenv("NLP_MODEL_REPO", raising=False)
    nlp.reset()
    yield
    nlp.reset()


SMS = "Rs.500 debited from A/c XX1234 on 09-12-26 to swiggy@ybl"


# ---------------- decoding tags back into text ----------------

def test_spans_join_b_and_i_tags_and_keep_the_best_per_field():
    text = "Rs 500 and Rs 20"
    offsets = [(0, 0), (0, 2), (3, 6), (7, 10), (11, 13), (14, 16), (0, 0)]
    tags = ["O", "B-AMOUNT", "I-AMOUNT", "O", "B-AMOUNT", "I-AMOUNT", "O"]
    probs = [1, 0.99, 0.98, 1, 0.6, 0.7, 1]
    fields = nlp.decode_fields(text, offsets, tags, probs)
    assert fields["AMOUNT"][0] == "Rs 500"
    assert fields["AMOUNT"][1] == pytest.approx(0.985)


def test_a_stray_i_tag_starts_a_new_span():
    fields = nlp.decode_fields("to zomato", [(0, 2), (3, 9)], ["O", "I-MERCHANT"], [1, 0.8])
    assert fields["MERCHANT"][0] == "zomato"


@pytest.mark.parametrize("raw,expected", [("Rs.1,234.50", 1234.5), ("INR 500", 500.0), ("Rs 99/-", 99.0), ("Rs.", None)])
def test_amount_text_to_number(raw, expected):
    assert nlp.to_amount(raw) == expected


@pytest.mark.parametrize("raw,expected", [("XX1234", "1234"), ("A/c **5678", "5678"), ("x987", "987"), ("card", None)])
def test_account_text_to_last_digits(raw, expected):
    assert nlp.to_last4(raw) == expected


# ---------------- running the models ----------------

def test_bert_reads_an_sms(model_dir):
    out = tools.extract_entities(SMS)
    assert out["method"] == "bert"
    assert out["amount"] == 500.0
    assert out["account_last4"] == "1234"
    assert out["date"] == "09-12-26"
    assert out["merchant"] == "swiggy@ybl"
    assert out["txn_type"] == "debit"
    assert 0.9 < out["confidence"] <= 1.0


def test_bert_scores_a_note(model_dir):
    regret = tools.classify_sentiment("didn't need this, regret")
    assert regret == {**regret, "sentiment": "negative", "impulse_or_regret": True, "method": "bert"}
    assert tools.classify_sentiment("great dinner")["sentiment"] == "positive"
    assert tools.classify_sentiment("paid for groceries")["sentiment"] == "neutral"


def test_missing_fields_are_filled_by_rules_and_marked(model_dir):
    out = tools.extract_entities("INR 750.00 spent on card XX9999 at Dominos on 01-12-26")
    assert out["amount"] == 750.0                 # toy model knows none of these words; rules fill in
    assert out["method"] == "bert+rules"


def test_without_models_the_rules_are_used(no_models):
    assert tools.extract_entities(SMS)["method"] == "rules"
    assert tools.classify_sentiment("regret")["method"] == "rules"


def test_a_broken_model_falls_back_to_rules(model_dir):
    (model_dir / "ner" / "model.onnx").write_bytes(b"not a model")
    nlp.reset()
    assert tools.extract_entities(SMS)["method"] == "rules"
    assert tools.classify_sentiment("great dinner")["method"] == "bert"   # the other model still works


def test_models_are_downloaded_once_from_the_hub(tmp_path, monkeypatch, model_dir):
    calls = []

    def fake_fetch(url, dest):
        calls.append(url)
        rel = url.split("/resolve/main/")[1]
        dest.write_bytes((model_dir / rel).read_bytes())

    monkeypatch.delenv("NLP_MODEL_DIR")
    monkeypatch.setenv("NLP_MODEL_REPO", "someone/spend-tracker-nlp")
    monkeypatch.setattr(nlp, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(nlp, "_fetch", fake_fetch)
    nlp.reset()
    assert tools.extract_entities(SMS)["method"] == "bert"
    assert tools.extract_entities(SMS)["method"] == "bert"
    assert len(calls) == 3 and all(u.startswith("https://huggingface.co/someone/spend-tracker-nlp/resolve/main/ner/") for u in calls)


def test_spans_are_widened_to_whole_words():
    text = "Acct XX556 debited for Rs 50.00 on 04-Dec-24; SANJUKTA PATRA credited."
    start = text.index("JUKTA")
    end = text.index("PATRA") + len("PATRA")
    offsets = [(start, start + 5), (start + 6, end)]
    found = nlp.decode_fields(text, offsets, ["B-MERCHANT", "I-MERCHANT"], [0.9, 0.9])
    assert found["MERCHANT"][0] == "SANJUKTA PATRA"


def test_neighbouring_pieces_of_one_name_are_joined():
    text = "Acct XX556 debited for Rs 25.00 on 16-Sep-25; SUDARSANA BEHER credited."
    a = text.index("SUDARSANA")
    b = text.index("BEHER")
    offsets = [(a, a + 9), (b, b + 5)]
    found = nlp.decode_fields(text, offsets, ["B-MERCHANT", "B-MERCHANT"], [0.6, 0.9])
    assert found["MERCHANT"][0] == "SUDARSANA BEHER"
