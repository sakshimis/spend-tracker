import json

import pytest

from app import agent


class FakeBedrock:
    """Plays back scripted Converse responses and records every request."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def converse(self, **kwargs):
        self.requests.append(json.loads(json.dumps(kwargs, default=str)))
        return self.responses.pop(0)


def tool_use(*calls):
    return {
        "stopReason": "tool_use",
        "output": {"message": {"role": "assistant", "content": [
            {"toolUse": {"toolUseId": f"t{i}", "name": name, "input": inp}}
            for i, (name, inp) in enumerate(calls)
        ]}},
    }


def final(text):
    return {"stopReason": "end_turn",
            "output": {"message": {"role": "assistant", "content": [{"text": text}]}}}


W48 = "2026-W48"


def test_agent_calls_tools_and_returns_summary(crowd):
    br = FakeBedrock([
        tool_use(("spend_summary", {"week": W48}), ("sentiment_trends", {"week": W48})),
        final("Food delivery spend was Rs 10,000; 40% of notes were regret."),
    ])
    out = agent.weekly_summary(crowd, W48, bedrock=br)
    assert out["summary"].startswith("Food delivery")
    assert out["cached"] is False
    assert [c["name"] for c in out["tool_calls"]] == ["spend_summary", "sentiment_trends"]
    # The tool results sent back to the model contain the real numbers.
    second_request = br.requests[1]
    results = second_request["messages"][-1]["content"]
    payload = json.dumps(results)
    assert "10000.0" in payload and "40.0" in payload


def test_agent_sends_tool_specs_and_system_prompt(crowd):
    br = FakeBedrock([final("ok")])
    agent.weekly_summary(crowd, W48, bedrock=br)
    req = br.requests[0]
    names = {t["toolSpec"]["name"] for t in req["toolConfig"]["tools"]}
    assert names == {"spend_summary", "sentiment_trends", "spend_change"}
    assert "never invent" in req["system"][0]["text"].lower()
    assert req["modelId"] == agent.MODEL_ID


def test_second_call_comes_from_cache_without_calling_bedrock(crowd):
    agent.weekly_summary(crowd, W48, bedrock=FakeBedrock([final("first answer")]))
    br = FakeBedrock([])  # would raise IndexError if called
    out = agent.weekly_summary(crowd, W48, bedrock=br)
    assert out["summary"] == "first answer"
    assert out["cached"] is True
    assert br.requests == []


def test_unknown_tool_is_reported_back_not_executed(crowd):
    br = FakeBedrock([
        tool_use(("drop_tables", {"week": W48})),
        final("done"),
    ])
    out = agent.weekly_summary(crowd, W48, bedrock=br)
    result = br.requests[1]["messages"][-1]["content"][0]["toolResult"]
    assert result["status"] == "error"
    assert out["tool_calls"][0]["error"]


def test_model_cannot_lower_the_group_size(crowd):
    br = FakeBedrock([
        tool_use(("spend_summary", {"week": W48, "min_group": 1})),
        final("done"),
    ])
    out = agent.weekly_summary(crowd, W48, bedrock=br)
    cats = {c["category"] for c in out["tool_calls"][0]["output"]["categories"]}
    assert "Shopping" not in cats


def test_runaway_loop_stops(crowd):
    br = FakeBedrock([tool_use(("spend_summary", {"week": W48}))] * 10)
    with pytest.raises(RuntimeError):
        agent.weekly_summary(crowd, W48, bedrock=br, max_turns=3)
    assert len(br.requests) == 3


def test_bad_week_rejected_before_calling_bedrock(crowd):
    with pytest.raises(ValueError):
        agent.weekly_summary(crowd, "last week", bedrock=FakeBedrock([]))
