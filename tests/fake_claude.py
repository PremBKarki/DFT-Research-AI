"""A local stand-in for the Claude API, so tests are free and work offline.

The last question selects the behaviour, e.g. "refuse" or "bad key".
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ANSWER = ["The band gap is ", "$E_g = E_c - E_v$."]
PAGE_1 = "Sc2C study. Calculations used VASP with a cutoff of 520 eV. " * 6
PAGE_2 = "The formation energy of Sc2C is \u22120.42 eV/atom. " * 6
PAPER = {
    "title": "Sc2C study", "authors": ["A. Author"], "year": 2024, "materials": ["Sc2C"],
    "methods": [{"text": "VASP, 520 eV", "page": 1, "quote": "VASP with a cutoff of 520 eV"}],
    "results": [
        {"material": "Sc2C", "property": "formation energy", "value": "-0.42", "unit": "eV/atom",
         "method": None, "page": 2, "quote": "formation energy of Sc2C is -0.42 eV/atom"},
        {"material": "Sc2C", "property": "band gap", "value": "1.80", "unit": "eV",
         "method": None, "page": 2, "quote": "band gap of Sc2C is 1.80 eV"},
    ],
    "conclusions": [], "open_questions": [],
}
ERRORS = {
    "bad key": (401, "authentication_error", "invalid x-api-key"),
    "no credit": (400, "invalid_request_error", "Your credit balance is too low"),
    "too many": (429, "rate_limit_error", "rate limited"),
    "overloaded": (529, "overloaded_error", "Overloaded"),
}


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _json(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("x-should-retry", "false")
        self.end_headers()
        self.wfile.write(data)

    def _event(self, kind, **data):
        line = f"event: {kind}\ndata: {json.dumps({'type': kind, **data})}\n\n"
        self.wfile.write(line.encode())

    def do_GET(self):
        model = self.path.split("?")[0].rsplit("/", 1)[-1]
        self._json(200, {"type": "model", "id": model, "display_name": "Fake Claude",
                         "created_at": "2026-01-01T00:00:00Z"})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append({"headers": dict(self.headers), "body": body})
        question = body["messages"][-1]["content"]
        if question in ERRORS:
            status, kind, text = ERRORS[question]
            self._json(status, {"type": "error", "error": {"type": kind, "message": text}})
            return
        parts = ANSWER
        if "format" in body.get("output_config", {}):  # a form was requested
            form = PAPER
            if "commands" in json.dumps(body["output_config"]["format"]):
                # Give the plans one after the other; the last one stays.
                plans = self.server.plans
                form = plans.pop(0) if len(plans) > 1 else plans[0]
            parts = [json.dumps(form)] if "cut short" not in question else ['{"title": "A']
        stop = {"refuse": "refusal", "long": "max_tokens"}.get(question, "end_turn")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self._event("message_start", message={
            "id": "msg_1", "type": "message", "role": "assistant", "content": [],
            "model": body["model"], "stop_reason": None, "stop_sequence": None,
            "usage": {"input_tokens": 5, "output_tokens": 1,
                      "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 200},
        })
        self._event("content_block_start", index=0, content_block={"type": "text", "text": ""})
        for text in parts:
            self._event("content_block_delta", index=0, delta={"type": "text_delta", "text": text})
        if question == "disconnect":
            self._event("error", error={"type": "overloaded_error", "message": "Overloaded"})
            return
        self._event("content_block_stop", index=0)
        self._event("message_delta", delta={"stop_reason": stop, "stop_sequence": None},
                    usage={"output_tokens": 42})
        self._event("message_stop")


def start() -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.requests = []
    server.plans = []  # answers of the toolkit planner
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
