"""The chat page, used like a person would, against the simulated server."""

from streamlit.testing.v1 import AppTest

from database import conversations
from tests.fake_claude import ANSWER


def _page():
    from ui.pages import assistant

    assistant.render()


def _open():
    return AppTest.from_function(_page, default_timeout=30).run()


def _ask(app, question):
    return app.chat_input[0].set_value(question).run()


def _texts(app):
    return [message.markdown[0].value for message in app.chat_message]


def test_without_key_the_page_explains_setup():
    app = _open()
    assert "No Claude API key" in app.info[0].value
    assert not app.chat_input


def test_conversation_is_continued_and_saved(claude, database):
    app = _ask(_open(), "What is DFT?")
    assert not app.exception
    assert _texts(app) == ["What is DFT?", "".join(ANSWER)]

    app = _ask(app, "And PBE?")
    assert len(app.chat_message) == 4
    sent = claude.requests[1]["body"]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]

    # A new visit starts empty and can reopen the saved conversation.
    app = _open()
    assert not app.chat_message
    app.selectbox[0].select(1).run()
    assert len(app.chat_message) == 4
    assert list(conversations.titles(database).values()) == ["What is DFT?"]
    assert conversations.messages(database, 1)[1]["model"] == "claude-opus-5-6"


def test_failed_question_is_kept_and_can_be_retried(claude, database):
    app = _ask(_open(), "overloaded")
    assert "temporarily unavailable" in app.error[0].value
    assert [m["role"] for m in conversations.messages(database, 1)] == ["user"]

    app.button[0].click().run()
    assert len(claude.requests) == 2
    assert not app.exception


def test_refused_partial_answer_is_not_saved(claude, database):
    app = _ask(_open(), "refuse")
    assert "declined" in app.error[0].value
    assert len(conversations.messages(database, 1)) == 1


def test_incomplete_answer_shows_warning(claude):
    app = _ask(_open(), "long")
    assert "incomplete" in app.warning[0].value


def test_settings_connection_test(claude):
    def page():
        from ui.pages import settings

        settings.render()

    app = AppTest.from_function(page, default_timeout=30).run()
    app.button(key="test_claude").click().run()
    assert "Fake Claude" in app.success[0].value


def test_key_is_saved_from_the_settings_page(claude, monkeypatch, tmp_path):
    from core import config

    file = tmp_path / ".env"
    file.write_text("# note\nANTHROPIC_API_KEY=\nLOG_LEVEL=INFO\n", encoding="utf-8")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY")

    def page():
        from ui.pages import settings

        settings.render()

    app = AppTest.from_function(page, default_timeout=30).run()
    app.text_input[0].input("my password")
    app = next(b for b in app.button if b.label == "Save key").click().run()
    assert "does not look like" in app.error[0].value
    key = "sk-ant-" + "a1_-" * 8
    app.text_input[0].input(f" {key} ")
    app = next(b for b in app.button if b.label == "Save key").click().run()
    assert not app.exception
    assert "Connected" in app.success[0].value  # tested at once
    shown = [*app.markdown, *app.caption, *app.info, *app.success, *app.text_input]
    assert not any(key in str(element.value) for element in shown)
    assert file.read_text(encoding="utf-8") == f"# note\nANTHROPIC_API_KEY={key}\nLOG_LEVEL=INFO\n"
