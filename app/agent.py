"""Analyst Insight Agent: Amazon Bedrock (Converse API) with tool calling.

The model decides which data tools to call; the tools run SQL and do every
calculation; the model only writes the words. Answers are cached in llm_cache
so the same question is never sent twice.
"""
import hashlib
import json
import os

from app import tools
from app.db import json_default
from app.weeks import week_bounds

MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "in.anthropic.claude-haiku-4-5-20251001-v1:0")
PROMPT_VERSION = "v2"   # change this when the prompt changes, so old cached answers are not reused

SYSTEM_PROMPT = (
    "You are an analyst assistant at an Indian bank. Write a weekly spending-trend summary for "
    "bank analysts in about 120 words: 3 to 5 short bullet points, then one line on what to watch next week. "
    "Use the tools for every number and quote amounts exactly as the *_display values show them (Indian rupees, ₹). "
    "Never invent or estimate figures, and never calculate percentages yourself; spend_change gives the changes. "
    "Data is anonymised and grouped; do not speculate about individuals, and do not invent reasons for trends. "
    "If a tool returns no categories, say there was not enough data."
)

WEEK_INPUT = {"json": {
    "type": "object",
    "properties": {"week": {"type": "string", "description": "ISO week, for example 2026-W48"}},
    "required": ["week"],
}}

TOOL_SPECS = [
    {"toolSpec": {"name": "spend_summary",
                  "description": "Total debit spend, transaction count and number of customers per spending "
                                 "category for one ISO week. Only groups of 20 or more customers are included.",
                  "inputSchema": WEEK_INPUT}},
    {"toolSpec": {"name": "sentiment_trends",
                  "description": "For one ISO week, per category: number of customer notes and the percentage "
                                 "that are negative, positive, and flagged as impulse or regret spending.",
                  "inputSchema": WEEK_INPUT}},
    {"toolSpec": {"name": "spend_change",
                  "description": "Per category spend for the given ISO week and the week before, "
                                 "with the percentage change already calculated.",
                  "inputSchema": WEEK_INPUT}},
]

# The only functions the model may run. It can pass a week, nothing else (it cannot change min_group).
_TOOL_FUNCS = {
    "spend_summary": tools.spend_summary,
    "sentiment_trends": tools.sentiment_trends,
    "spend_change": tools.spend_change,
}


def _cache_key(week):
    return hashlib.sha256(f"weekly_summary|{PROMPT_VERSION}|{MODEL_ID}|{week}".encode()).hexdigest()


def _run_tool(db, name, tool_input):
    func = _TOOL_FUNCS.get(name)
    if func is None:
        raise KeyError(f"unknown tool {name}")
    return func(db, week=str(tool_input.get("week", "")))


def run_agent(bedrock, system_text, tool_specs, call_tool, user_text, max_turns=6, max_tokens=600):
    """Generic Bedrock Converse tool-calling loop. Returns (answer_text, tool_calls).

    call_tool(name, input) runs one tool and returns a JSON-able dict; KeyError, ValueError
    or TypeError from it are sent back to the model as a tool error so it can correct itself.
    """
    messages = [{"role": "user", "content": [{"text": user_text}]}]
    tool_calls = []
    for _ in range(max_turns):
        response = bedrock.converse(
            modelId=MODEL_ID,
            system=[{"text": system_text}],
            messages=messages,
            toolConfig={"tools": tool_specs},
            inferenceConfig={"maxTokens": max_tokens, "temperature": 0.2},
        )
        message = response["output"]["message"]
        messages.append(message)
        if response.get("stopReason") != "tool_use":
            text = "\n".join(b["text"] for b in message["content"] if "text" in b).strip()
            return text, tool_calls

        results = []
        for block in message["content"]:
            if "toolUse" not in block:
                continue
            use = block["toolUse"]
            call = {"name": use["name"], "input": use.get("input", {})}
            try:
                output = call_tool(use["name"], use.get("input", {}) or {})
                call["output"] = output
                results.append({"toolResult": {
                    "toolUseId": use["toolUseId"],
                    "content": [{"json": json.loads(json.dumps(output, default=json_default))}],
                }})
            except (KeyError, ValueError, TypeError) as exc:
                message_text = exc.args[0] if exc.args else str(exc)
                call["error"] = str(message_text)
                results.append({"toolResult": {
                    "toolUseId": use["toolUseId"], "status": "error",
                    "content": [{"text": f"Error: {message_text}"}],
                }})
            tool_calls.append(call)
        messages.append({"role": "user", "content": results})

    raise RuntimeError("The agent did not finish within the turn limit")


def weekly_summary(db, week, bedrock, max_turns=6):
    """Return {"week", "summary", "tool_calls", "cached"} for one ISO week."""
    week_bounds(week)  # raises ValueError for a bad week before any cost is incurred
    key = _cache_key(week)
    hit = db.get_cache(key)
    if hit:
        return {**json.loads(hit), "cached": True}
    text, tool_calls = run_agent(
        bedrock, SYSTEM_PROMPT, TOOL_SPECS, lambda name, inp: _run_tool(db, name, inp),
        f"Write the summary for ISO week {week}.", max_turns=max_turns,
    )
    result = {"week": week, "summary": text, "tool_calls": tool_calls}
    db.set_cache(key, json.dumps(result, default=json_default))
    return {**result, "cached": False}
