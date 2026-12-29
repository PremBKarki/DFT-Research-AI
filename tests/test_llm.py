"""Claude connection and Research Agent, against the simulated server."""

import subprocess
import sys

import pytest

from agents import research_agent
from core import config
from core.agent_manager import load_agent
from core.llm import Completion, LLMError, get_provider
from tests.fake_claude import ANSWER


def _ask(question):
    messages = [{"role": "user", "content": question}]
    return list(research_agent.respond(get_provider(config.get_settings()), messages))


def test_answer_is_streamed_with_usage(claude):
    *text, info = _ask("What is a band gap?")
    assert text == ANSWER
    assert info == Completion("claude-opus-5-6", 1205, 42, truncated=False)

    sent = claude.requests[0]
    assert sent["body"]["system"].startswith(research_agent.SYSTEM_PROMPT)
    assert "Checked background facts" in sent["body"]["system"]  # the question names band gaps
    assert sent["body"]["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in sent["headers"]["anthropic-beta"]


def test_haiku_is_called_without_fallback(claude, monkeypatch):
    monkeypatch.setenv("CLAUDE_MODEL", "claude-haiku-5-5")
    _ask("Hello")
    assert "fallbacks" not in claude.requests[0]["body"]


def test_incomplete_answer_is_marked(claude):
    assert _ask("long")[-1].truncated


@pytest.mark.parametrize(
    ("question", "message"),
    [
        ("bad key", "key was not accepted"),
        ("no credit", "credit balance is too low"),
        ("too many", "Too many requests"),
        ("overloaded", "temporarily unavailable"),
        ("disconnect", "Claude"),
        ("refuse", "declined"),
    ],
)
def test_problems_are_explained(claude, question, message):
    with pytest.raises(LLMError, match=message):
        _ask(question)


def test_no_connection_is_explained(claude, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")
    provider = get_provider(config.get_settings())
    provider._client = provider._client.with_options(max_retries=0)
    with pytest.raises(LLMError, match="internet connection"):
        provider.check()


def test_missing_key_and_unknown_provider(monkeypatch):
    with pytest.raises(LLMError, match="No Claude API key"):
        get_provider(config.get_settings())
    monkeypatch.setenv("LLM_PROVIDER", "other")
    with pytest.raises(LLMError, match="not supported"):
        get_provider(config.get_settings())


def test_env_file_changes_apply_without_restart(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    (tmp_path / ".env").write_text("ANTHROPIC_API_KEY=\n")
    assert not config.get_settings().has_api_key
    (tmp_path / ".env").write_text("ANTHROPIC_API_KEY=new\n")
    assert config.get_settings().has_api_key


def test_only_agents_of_the_catalogue_are_loaded():
    assert load_agent("research_agent") is research_agent
    with pytest.raises(ValueError):
        load_agent("base")


def test_pages_do_not_wait_for_the_claude_package():
    code = ("import sys; from core.llm import get_provider; from core.config import Settings; "
            "get_provider(Settings(None, 'INFO', 'key')); sys.exit('anthropic' in sys.modules)")
    assert subprocess.run([sys.executable, "-c", code], cwd=config.ROOT).returncode == 0
