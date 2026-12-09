"""The notebook steps, run with a fake Groq so they are checked before anyone opens Colab."""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "nlp"))

import pipeline  # noqa: E402
from app.rules import rules_extract, rules_sentiment  # noqa: E402


class FakeGroq:
    """Answers the generation prompts with fixed JSON; can be told to fail some calls."""
    def __init__(self, fail_calls=(), start=0):
        self.calls, self.tokens_used, self.fail_calls = start, 0, {start + c for c in fail_calls}

    def json(self, prompt, **kw):
        self.calls += 1
        self.tokens_used += 100
        if self.calls in self.fail_calls:
            raise RuntimeError("boom")
        if "transaction SMS" in prompt:
            return {"messages": [
                {"sms": f"Rs.{self.calls}50.00 debited from A/c XX12{self.calls:02d} on 0{1 + self.calls % 8}-12-26 to swiggy@ybl",
                 "amount": f"Rs.{self.calls}50.00", "merchant": "swiggy@ybl", "date": f"0{1 + self.calls % 8}-12-26",
                 "account": f"XX12{self.calls:02d}", "txn_type": "debit"},
                {"sms": "Rs 10 paid to Ola", "amount": "Rs 10", "merchant": "Uber", "txn_type": "debit"},   # invented value
            ]}, 0.1
        if "short notes" in prompt:
            return {"notes": [f"note {self.calls} a", f"note {self.calls} b"]}, 0.1
        if "From this Indian bank SMS" in prompt:
            return {"amount": "Rs 500", "merchant": "swiggy@ybl", "date": None, "account": "XX1234"}, 0.1
        return {"label": "regret"}, 0.1


def test_sms_generation_resumes_after_failures(tmp_path):
    raw = tmp_path / "sms.jsonl"
    pipeline.generate_sms(FakeGroq(fail_calls={2}), raw, calls=3, log=lambda m: None)
    assert len(raw.read_text().splitlines()) == 2
    g = FakeGroq(start=10)
    pipeline.generate_sms(g, raw, calls=3, log=lambda m: None)
    assert g.calls == 11 and len(raw.read_text().splitlines()) == 3      # only the failed batch is redone
    rows, rejected = pipeline.parse_groq_sms(raw)
    assert len(rows) == 3 and rejected == 3                             # invented "Uber" rows dropped


def test_note_jobs_cover_every_label_style_and_topic():
    jobs = pipeline.note_jobs()
    assert len(jobs) == 48
    assert {j[0] for j in jobs} == set(pipeline.MOOD_LABELS)
    assert len({j[2] for j in jobs}) == 6


def test_notes_generation_and_parsing(tmp_path):
    raw = tmp_path / "notes.jsonl"
    pipeline.generate_notes(FakeGroq(), raw, log=lambda m: None)
    notes = pipeline.parse_notes(raw)
    assert len(notes) == 96 and {n["label"] for n in notes} == set(pipeline.MOOD_LABELS)


def test_splits_and_check_sheets_round_trip(tmp_path):
    raw_sms, raw_notes = tmp_path / "s.jsonl", tmp_path / "n.jsonl"
    pipeline.generate_sms(FakeGroq(), raw_sms, calls=6, log=lambda m: None)
    pipeline.generate_notes(FakeGroq(), raw_notes, log=lambda m: None)
    groq_rows, _ = pipeline.parse_groq_sms(raw_sms)
    data = pipeline.build_datasets(groq_rows, pipeline.parse_notes(raw_notes), template_train=50, template_test=10,
                                   groq_test=3, notes_test_per_label=5)
    assert len(data["sms_test"]) == 13 and len(data["notes_test"]) == 20
    assert not {r["id"] for r in data["sms_test"]} & {r["id"] for r in data["sms_train"]}
    sheet = pipeline.sms_sheet_rows(data["sms_test"])
    assert sheet[0] == pipeline.SMS_SHEET_HEADER and sheet[1][1] == "groq"
    sheet[2][-1] = "drop"                                               # the checker removes one row
    sheet[3][4] = sheet[3][4].upper()                                   # and fixes the case of a merchant
    test_rows, problems = pipeline.read_checked_sms(sheet)
    assert len(test_rows) == 12 and problems == []
    notes_sheet = pipeline.note_sheet_rows(data["notes_test"])
    notes_sheet[1][2] = "Positive"
    notes_sheet[2][2] = "happy"                                         # not a valid label
    note_rows, note_problems = pipeline.read_checked_notes(notes_sheet)
    assert note_rows[0]["label"] == "positive" and len(note_problems) == 1


def test_checked_sheet_reports_fields_not_copied_exactly():
    sheet = [pipeline.SMS_SHEET_HEADER,
             ["x1", "groq", "Rs 99 paid to Swiggy on 01-12-26", "Rs 99", "Zomato", "01-12-26", "", "debit", ""]]
    rows, problems = pipeline.read_checked_sms(sheet)
    assert rows == [] and "row 2" in problems[0]


def test_compare_builds_the_results_table():
    sms_test = [{"text": "Rs 500 debited from A/c XX1234 to swiggy@ybl",
                 "fields": {"amount": "Rs 500", "merchant": "swiggy@ybl", "date": None, "account": "XX1234"}}]
    notes_test = [{"text": "didn't need this", "label": "regret"}, {"text": "monthly rent", "label": "neutral"}]
    g = FakeGroq()
    results, md = pipeline.compare(
        sms_test, notes_test,
        {"Rules": lambda t: pipeline.rules_sms(rules_extract, t), "Groq": lambda t: pipeline.groq_sms(g, t)},
        {"Rules": lambda t: pipeline.rules_mood(rules_sentiment, t), "Groq": lambda t: pipeline.groq_mood(g, t)})
    assert results["sms"]["Groq"]["all_fields_correct"] == 1.0
    assert results["notes"]["Rules"]["accuracy"] == 1.0 and results["notes"]["Groq"]["accuracy"] == 0.5
    assert "| Rules |" in md and "ms per item" in md
    json.dumps(results)                                                  # saved to Drive as JSON
