"""Local development server: runs the Lambda handler behind a tiny HTTP server.

For your laptop only. It skips Cognito: the React app (in dev mode) sends the user id
and role in X-Dev-Sub / X-Dev-Role headers. Never deploy this file as the API.

  export DATABASE_URL=postgresql://...      # local Postgres, Neon, Supabase or RDS
  python -m scripts.dev_server              # real Bedrock (needs AWS credentials with Bedrock access)
  python -m scripts.dev_server --offline    # no AI: canned answers, to test the screens without AWS
"""
import argparse
import datetime as dt
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlparse

from app import handler


class OfflineBedrock:
    """Stand-in for Bedrock when there is no AWS access. It is NOT an AI: it always calls one
    tool and reads the numbers back, so the screens and the tool trace can be tested."""

    def converse(self, **kwargs):
        messages = kwargs["messages"]
        tool_names = {t["toolSpec"]["name"] for t in kwargs["toolConfig"]["tools"]}
        if len(messages) == 1:
            today = dt.date.today()
            start = (today - dt.timedelta(days=30)).isoformat()
            if "spend_by_category" in tool_names:
                use = {"name": "spend_by_category", "input": {"start_date": start, "end_date": today.isoformat()}}
            elif "category_spend_all" in tool_names:
                use = {"name": "category_spend_all", "input": {"start_date": start, "end_date": today.isoformat()}}
            else:
                return self._final("Offline demo mode: no AI available.")
            return {"stopReason": "tool_use", "output": {"message": {"role": "assistant", "content": [
                {"toolUse": {"toolUseId": "offline-1", **use}}]}}}
        result = messages[-1]["content"][0]["toolResult"]
        if result.get("status") == "error":
            return self._final("Offline demo mode: the tool returned an error.")
        data = result["content"][0]["json"]
        cats = data.get("categories", [])[:3]
        parts = ", ".join(f"{c['category']} {c.get('total_display', '')}" for c in cats) or "no spending"
        return self._final(f"(Offline demo mode, no AI) In the last 30 days, top categories: {parts}.")

    @staticmethod
    def _final(text):
        return {"stopReason": "end_turn", "output": {"message": {"role": "assistant", "content": [{"text": text}]}}}


_LOCK = threading.Lock()   # one DB connection is shared, so handle one request at a time (as Lambda does)


class DevHandler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "content-type, authorization, x-dev-sub, x-dev-role")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")

    def do_OPTIONS(self):  # noqa: N802
        self.send_response(204)
        self._cors()
        self.end_headers()

    def _handle(self, method):
        url = urlparse(self.path)
        length = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(length).decode() if length else None
        sub = self.headers.get("x-dev-sub")
        role = (self.headers.get("x-dev-role") or "customer").lower()
        claims = {"sub": sub, "email": f"{sub}@example.com"} if sub else None
        if claims and role in ("analyst", "admin"):
            claims["cognito:groups"] = f"[{role}]"
        event = {
            "version": "2.0", "rawPath": url.path,
            "requestContext": {"http": {"method": method, "path": url.path},
                               "authorizer": {"jwt": {"claims": claims}} if claims else {}},
            "headers": {k.lower(): v for k, v in self.headers.items()},
            "queryStringParameters": dict(parse_qsl(url.query)),
            "body": body,
        }
        with _LOCK:
            res = handler.lambda_handler(event, None)
        self.send_response(res["statusCode"])
        self._cors()
        for k, v in res.get("headers", {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(res["body"].encode())

    def do_GET(self):  # noqa: N802
        self._handle("GET")

    def do_POST(self):  # noqa: N802
        self._handle("POST")

    def do_PUT(self):  # noqa: N802
        self._handle("PUT")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8787)
    p.add_argument("--offline", action="store_true", help="no Bedrock; canned answers for testing screens")
    args = p.parse_args()
    if args.offline:
        handler.get_bedrock = lambda: OfflineBedrock()
    print(f"Dev API on http://localhost:{args.port}  ({'offline, no AI' if args.offline else 'real Bedrock'})")
    ThreadingHTTPServer(("0.0.0.0", args.port), DevHandler).serve_forever()


if __name__ == "__main__":
    main()
