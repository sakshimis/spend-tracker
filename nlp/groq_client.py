"""Small Groq client (OpenAI-compatible HTTP API) that respects the free-tier limits.

Free tier (per model): 30 requests/min, 8,000 tokens/min, 1,000 requests/day, 200,000 tokens/day.
Calls are spaced out to stay under the per-minute limits and retried after a 429.
"""
import json
import time

import requests

URL = "https://api.groq.com/openai/v1/chat/completions"


class Groq:
    def __init__(self, api_key, model="openai/gpt-oss-20b", tokens_per_min=7000, requests_per_min=28,
                 session=None, sleep=time.sleep, clock=time.monotonic):
        self.api_key, self.model = api_key, model
        self.tpm, self.rpm = tokens_per_min, requests_per_min
        self.http = session or requests.Session()
        self.sleep, self.clock = sleep, clock
        self.recent = []            # (time, tokens) for the last minute
        self.tokens_used = 0

    def _wait_for_room(self, expected_tokens):
        while True:
            now = self.clock()
            self.recent = [(t, n) for t, n in self.recent if now - t < 60]
            if len(self.recent) < self.rpm and sum(n for _, n in self.recent) + expected_tokens <= self.tpm:
                return
            self.sleep(max(0.5, 60 - (now - self.recent[0][0])))

    def json(self, prompt, max_tokens=2000, temperature=1.0, expected_tokens=None):
        """Send one prompt, return (parsed_json, seconds_taken). Raises after repeated failures."""
        expected = expected_tokens or (len(prompt) // 3 + max_tokens // 2)
        body = {"model": self.model, "messages": [{"role": "user", "content": prompt}],
                "temperature": temperature, "max_completion_tokens": max_tokens,
                "response_format": {"type": "json_object"}}
        if "gpt-oss" in self.model:
            body["reasoning_effort"] = "low"
        last_error = None
        for attempt in range(6):
            self._wait_for_room(expected)
            started = self.clock()
            res = self.http.post(URL, json=body, timeout=120,
                                 headers={"Authorization": f"Bearer {self.api_key}"})
            took = self.clock() - started
            if res.status_code == 429:
                wait = float(res.headers.get("retry-after") or 10)
                self.recent.append((self.clock(), expected))
                self.sleep(min(wait + 1, 120))
                last_error = "rate limited"
                continue
            if res.status_code >= 500:
                self.sleep(5 * (attempt + 1))
                last_error = f"server error {res.status_code}"
                continue
            if res.status_code != 200:
                raise RuntimeError(f"Groq error {res.status_code}: {res.text[:300]}")
            data = res.json()
            used = data.get("usage", {}).get("total_tokens", expected)
            self.recent.append((self.clock(), used))
            self.tokens_used += used
            try:
                return json.loads(data["choices"][0]["message"]["content"]), took
            except (KeyError, ValueError, TypeError) as exc:
                last_error = f"bad JSON: {exc}"
                continue
        raise RuntimeError(f"Groq call failed after retries: {last_error}")
