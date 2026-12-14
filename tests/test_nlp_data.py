"""Training-data helpers, scoring and the Groq client used by the Colab notebooks."""
import pytest

from nlp import evaluate, groq_client, sms_data


# ---------------- template SMS ----------------

def test_render_records_exact_spans():
    text, spans = sms_data.render("Paid {AMOUNT} to {MERCHANT} ref {ref}", {"AMOUNT": "Rs 50", "MERCHANT": "Zomato", "ref": 9})
    assert text == "Paid Rs 50 to Zomato ref 9"
    assert [(text[a:b], f) for a, b, f in spans] == [("Rs 50", "AMOUNT"), ("Zomato", "MERCHANT")]


def test_template_messages_have_correct_labels():
    for row in sms_data.template_sms(300, seed=1):
        labelled = {f: row["text"][a:b] for a, b, f in row["spans"]}
        assert "AMOUNT" in labelled and "ACCOUNT" in labelled and "MERCHANT" in labelled
        assert evaluate.norm_amount(labelled["AMOUNT"]) is not None
        assert evaluate.norm_account(labelled["ACCOUNT"]) is not None
        if "DATE" in labelled:
            short = len(labelled["DATE"]) == 5   # card alerts print day-month with no year: "04-11"
            assert short or isinstance(evaluate.norm_date(labelled["DATE"]), tuple), labelled["DATE"]


def test_held_out_formats_never_appear_in_training():
    train = {r["format"] for r in sms_data.template_sms(500, seed=2, split="train")}
    test = {r["format"] for r in sms_data.template_sms(100, seed=3, split="test")}
    assert train and test and not (train & test)


def test_template_data_is_reproducible():
    assert sms_data.template_sms(5, seed=7) == sms_data.template_sms(5, seed=7)


# ---------------- spans from Groq's copied substrings ----------------

def test_spans_from_fields_finds_each_value():
    text = "INR 250.00 sent to rahul@okaxis from A/c XX9876 on 05-11-26"
    spans = sms_data.spans_from_fields(text, {"amount": "INR 250.00", "merchant": "rahul@okaxis",
                                              "date": "05-11-26", "account": "XX9876"})
    assert sms_data.fields_from_spans(text, spans) == {"amount": "INR 250.00", "merchant": "rahul@okaxis",
                                                       "date": "05-11-26", "account": "XX9876"}


def test_spans_from_fields_rejects_invented_values_and_allows_nulls():
    text = "Rs 99 paid to Swiggy"
    assert sms_data.spans_from_fields(text, {"amount": "Rs 99", "merchant": "Zomato"}) is None
    assert sms_data.spans_from_fields(text, {"amount": "Rs 99", "merchant": "swiggy", "date": None,
                                             "account": "null"}) == [(0, 5, "AMOUNT"), (14, 20, "MERCHANT")]


def test_token_tags_b_then_i_and_ignore_specials():
    # "Rs 500 to Swiggy": [CLS] rs 500 to swiggy [SEP]
    offsets = [(0, 0), (0, 2), (3, 6), (7, 9), (10, 16), (0, 0)]
    spans = [(0, 6, "AMOUNT"), (10, 16, "MERCHANT")]
    assert sms_data.token_tags(offsets, spans) == [None, "B-AMOUNT", "I-AMOUNT", "O", "B-MERCHANT", None]


def test_label_lists():
    assert sms_data.NER_LABELS[0] == "O" and len(sms_data.NER_LABELS) == 9
    assert sms_data.MOOD_LABELS == ["positive", "neutral", "negative", "regret"]


# ---------------- scoring ----------------

@pytest.mark.parametrize("a,b", [("09-Dec-26", "09/12/2026"), ("2026-12-09", "09.12.26"), ("9 Dec 2026", "09DEC26")])
def test_dates_in_different_formats_match(a, b):
    assert evaluate.norm_date(a) == evaluate.norm_date(b)


def test_sms_scores():
    gold = [{"amount": "Rs.1,250.00", "merchant": "Swiggy", "date": "09-12-26", "account": "XX1234"},
            {"amount": "Rs 50", "merchant": "Ola", "date": None, "account": "XX0001"}]
    pred = [{"amount": 1250.0, "merchant": "swiggy", "date": "09/12/2026", "account": "1234"},
            {"amount": "Rs 50", "merchant": "Uber", "date": "01-01-26", "account": None}]
    s = evaluate.sms_scores(gold, pred)
    assert s["amount_accuracy"] == 1.0 and s["merchant_accuracy"] == 0.5 and s["date_accuracy"] == 0.5
    assert s["all_fields_correct"] == 0.5
    # tp: 4 + 1 = 5; fp: Uber, date = 2; fn: Ola, account = 2
    assert s["precision"] == pytest.approx(5 / 7) and s["recall"] == pytest.approx(5 / 7)


def test_mood_scores():
    s = evaluate.mood_scores(["positive", "regret", "neutral", "negative"], ["positive", "negative", "neutral", "negative"])
    assert s["accuracy"] == 0.75
    assert s["f1_per_class"]["regret"] == 0.0 and s["f1_per_class"]["positive"] == 1.0
    assert s["confusion"]["regret"]["negative"] == 1


def test_results_table():
    md = evaluate.table({"Rules": {"accuracy": 0.5, "ms_per_item": 0.1}, "BERT": {"accuracy": 0.9, "ms_per_item": 4.2}})
    assert "| BERT | 90.0% | 4.20 |" in md and "| Rules | 50.0% | 0.10 |" in md


# ---------------- Groq client ----------------

class FakeResponse:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self._body, self.headers, self.text = status, body, headers or {}, str(body)

    def json(self):
        return self._body


class FakeSession:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def post(self, url, json, timeout, headers):
        self.calls.append(json)
        return self.responses.pop(0)


def ok(content, tokens=100):
    return FakeResponse(200, {"choices": [{"message": {"content": content}}], "usage": {"total_tokens": tokens}})


def test_groq_retries_after_rate_limit_and_parses_json():
    slept = []
    s = FakeSession([FakeResponse(429, headers={"retry-after": "2"}), ok('{"label": "regret"}')])
    g = groq_client.Groq("k", session=s, sleep=slept.append)
    out, _ = g.json("classify")
    assert out == {"label": "regret"} and slept == [3.0]
    assert s.calls[0]["reasoning_effort"] == "low" and s.calls[0]["response_format"] == {"type": "json_object"}


def test_groq_waits_when_the_minute_budget_is_used():
    now = [0.0]
    slept = []

    def sleep(sec):
        slept.append(sec)
        now[0] += sec

    s = FakeSession([ok("{}", tokens=6000), ok("{}", tokens=10)])
    g = groq_client.Groq("k", session=s, sleep=sleep, clock=lambda: now[0], tokens_per_min=7000)
    g.json("a", expected_tokens=6000)
    g.json("b", expected_tokens=3000)
    assert slept and sum(slept) >= 59


def test_groq_gives_up_on_bad_requests():
    g = groq_client.Groq("k", session=FakeSession([FakeResponse(400, {"error": "bad"})]), sleep=lambda s: None)
    with pytest.raises(RuntimeError):
        g.json("x")


def test_new_layouts_have_exact_labels():
    """Layouts added after the real-SMS test: payee before "credited", masked VPAs, no-date auto-debits."""
    rows = sms_data.template_sms(3000, seed=3)
    seen = set()
    for r in rows:
        f = sms_data.fields_from_spans(r["text"], r["spans"])
        if r["format"] in ("debit-10", "debit-11", "debit-12", "debit-13", "credit-6", "credit-7"):
            seen.add(r["format"])
            assert f["merchant"] and f["amount"] and f["account"]
            assert r["text"].count(f["merchant"]) >= 1
        if r["format"] == "debit-12":
            assert f["date"] is None
    assert seen == {"debit-10", "debit-11", "debit-12", "debit-13", "credit-6", "credit-7"}
