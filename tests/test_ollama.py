"""Free local AI, against a small stand-in for Ollama."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from streamlit.testing.v1 import AppTest

from agents import electronic_agent, literature_agent
from core import config
from core.llm import Completion, LLMError, get_provider
from tests.fake_claude import PAGE_1, PAGE_2, PAPER


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, *parts, status=200):
        self.send_response(status)
        self.end_headers()
        try:
            for part in parts:
                self.wfile.write(json.dumps(part).encode() + b"\n")
        except ConnectionError:
            pass  # the app stopped reading on purpose

    def do_GET(self):
        self._send({"models": [{"name": name} for name in self.server.models]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/show" and body["model"] in self.server.models:
            self._send({"capabilities": self.server.capabilities})
            return
        self.server.requests.append(body)
        if self.path == "/api/pull":
            self.server.models.append(body["model"])
            self._send({"status": "a", "total": 4, "completed": 2}, {"status": "success"})
            return
        if body["model"] not in self.server.models:
            self._send({"error": "model not found"}, status=404)
            return
        question = body["messages"][-1]["content"]
        text = json.dumps(PAPER) if "format" in body else "The gap is 1.8 eV."
        if "answer" in body.get("format", {}).get("properties", {}):
            text = self.server.direct
        end = {"message": {"content": ""}, "done": True, "prompt_eval_count": 9, "eval_count": 5,
               "done_reason": "length" if question == "long" else "stop"}
        if question == "error":
            end = {"error": "out of memory"}
        middle = {"message": {"content": text}, "done": False}
        thinking = [] if "format" in body else self.server.thinking
        parts = [{"message": {"content": text}} for text in thinking]
        if question == "only thinking":
            self._send(*parts, end)
            return
        self._send(*parts, *([middle] if question == "disconnect" else [middle, end]))


@pytest.fixture
def ollama(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.requests, server.models = [], ["qwen3:4b"]
    server.capabilities, server.thinking = ["completion"], []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "qwen3:4b")
    monkeypatch.setenv("OLLAMA_URL", f"http://127.0.0.1:{server.server_port}")
    yield server
    server.shutdown()
    server.server_close()


def _provider():
    return get_provider(config.get_settings())


def _ask(question):
    return list(_provider().stream("Be brief.", [{"role": "user", "content": question}]))


def test_answer_without_a_key(ollama):
    assert _ask("Gap?") == ["The gap is 1.8 eV.", Completion("qwen3:4b", 9, 5, truncated=False)]
    assert ollama.requests[0]["messages"][0] == {"role": "system", "content": "Be brief."}
    assert _ask("long")[-1].truncated
    assert "1.8 eV" in electronic_agent.respond(_provider(), "{}", "Gap?")


def test_thinking_is_not_part_of_the_answer(ollama):
    # The real qwen3:4b writes its thinking into the answer, also with "think": False.
    ollama.capabilities.append("thinking")
    assert _ask("Gap?")[0] == "The gap is 1.8 eV."  # a model that answers directly
    ollama.thinking = ["Okay, 1.7 or", " 1.9?\n</th", "ink>\n", "\n"]
    assert _ask("Gap?") == ["The gap is 1.8 eV.", Completion("qwen3:4b", 9, 5, truncated=False)]
    with pytest.raises(LLMError, match="did not reach an answer"):
        _ask("only thinking")


def test_endless_thinking_is_stopped_and_answered_directly(ollama, monkeypatch):
    monkeypatch.setattr("core.ollama.MAX_THINKING", 3)
    ollama.capabilities.append("thinking")
    ollama.thinking = ["Wait, ", "or ", "maybe ", "not? "]
    ollama.direct = r'{"answer": "Test \\frac{1}{2} and \text{FM}."}'
    text, info = _ask("Gap?")
    assert text == r"Test \frac{1}{2} and \text{FM}." and isinstance(info, Completion)
    assert ["format" in request for request in ollama.requests] == [False, True]
    ollama.direct = '{"answer": " "}'
    with pytest.raises(LLMError, match="did not reach an answer"):
        _ask("Gap?")
    ollama.thinking = ["Short.", "</think>", "Yes."]  # finished in time: kept as it is
    assert "".join(_ask("Gap?")[:-1]) == "Yes.The gap is 1.8 eV."


def test_paper_is_extracted_and_checked(ollama):
    data, _ = literature_agent.analyze(_provider(), [PAGE_1, PAGE_2])
    assert [item["checked"] for item in data["results"]] == [True, False]
    assert ollama.requests[0]["format"]["type"] == "object"


def test_long_text_is_refused_instead_of_cut(ollama):
    _ask("x" * 20_000)
    assert ollama.requests[0]["options"]["num_ctx"] == 16384
    with pytest.raises(LLMError, match="too long"):
        _ask("x" * 60_000)
    assert len(ollama.requests) == 1


@pytest.mark.parametrize(("question", "message"), [("error", "memory"), ("disconnect", "stopped")])
def test_problems_are_explained(ollama, question, message):
    with pytest.raises(LLMError, match=message):
        _ask(question)


def test_missing_program_or_model_is_explained(ollama, monkeypatch):
    assert _provider().check() == "qwen3:4b"
    ollama.models.clear()
    for action in (_provider().check, lambda: _ask("Gap?")):
        with pytest.raises(LLMError, match="not downloaded"):
            action()
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:9")
    with pytest.raises(LLMError, match="not running"):
        _provider().check()


def _settings_page():
    def page():
        from ui.pages import settings

        settings.render()

    return AppTest.from_function(page, default_timeout=30).run()


def test_model_is_downloaded_in_settings(ollama):
    ollama.models.clear()
    app = _settings_page()
    next(b for b in app.button if b.label == "Download model").click()
    app.run()
    assert not app.exception
    assert "qwen3:4b is available" in app.success[0].value


def test_ai_is_chosen_in_settings(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.delenv("LLM_PROVIDER")
    app = _settings_page()
    app.radio[0].set_value("ollama").run()
    assert not app.exception
    assert (tmp_path / ".env").read_text() == "LLM_PROVIDER=ollama\n"
    assert any("No key and no cost" in m.value for m in app.markdown)


def test_switch_on_a_page_changes_the_ai_everywhere(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.delenv("LLM_PROVIDER")

    def page():
        from ui.components import ask_agent

        ask_agent("electronic_agent", {"gap": 1}, "Gap?", "first")
        ask_agent("magnetic_agent", {"moment": 1}, "Moment?", "second")

    app = AppTest.from_function(page, default_timeout=30).run()
    assert "No Claude API key" in app.info[0].value
    app.radio[1].set_value("ollama").run()
    assert not app.exception
    assert [radio.value for radio in app.radio] == ["ollama", "ollama"]
    assert not app.info  # the free AI needs no key
    app.radio[0].set_value("claude").run()
    assert [radio.value for radio in app.radio] == ["claude", "claude"]
