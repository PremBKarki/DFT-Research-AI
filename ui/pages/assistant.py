"""Chat with the Research Agent."""

import logging
import sqlite3
from itertools import chain
from pathlib import Path

import streamlit as st

from core.agent_manager import load_agent
from core.config import get_settings
from core.llm import Completion, LLMError, get_provider
from database import conversations
from ui.components import choose_ai
from ui.pages import workflows

log = logging.getLogger("dft.ui")


def render() -> None:
    st.title("AI Research Assistant")
    view = st.radio("View", ["Chat", "Workflows"], horizontal=True, key="assistant_view",
                    label_visibility="collapsed")
    choose_ai("assistant")
    if view == "Workflows":
        workflows.render()
        return
    st.write("Ask about DFT theory, methods and planning your calculations.")

    settings = get_settings()
    try:
        provider = get_provider(settings)
    except LLMError as error:
        st.info(f"{error} See Settings for the steps to set this up.")
        return
    st.caption(
        ("Free AI on this computer: your messages stay here, and an answer can take some minutes. "
         if settings.local_ai else
         "Your messages are sent to the AI provider and use paid API credit. ")
        + "AI answers can be wrong: check values and references before using them."
    )
    try:
        _chat(settings.database_path, provider)
    except (sqlite3.Error, OSError):
        log.exception("Could not read or save the conversation")
        st.error("The conversation could not be read or saved. See logs/app.log.")


def _chat(path: Path, provider) -> None:
    state = st.session_state
    # A widget's value can only be changed before the widget is drawn.
    if "open_conversation" in state:
        state["conversation"] = state.pop("open_conversation")
    titles = conversations.titles(path)
    conversation_id = st.selectbox(
        "Conversation",
        [None, *titles],
        format_func=lambda key: titles.get(key, "New conversation"),
        key="conversation",
    )
    history = conversations.messages(path, conversation_id) if conversation_id else []
    for message in history:
        _show(message)

    question = st.chat_input("Ask a research question")
    if question and question.strip():
        if conversation_id:
            conversations.add_question(path, conversation_id, question)
        else:
            state["open_conversation"] = conversations.start(path, question)
        state["answer_now"] = True
        st.rerun()

    if history and history[-1]["role"] == "user":
        # Unanswered: just asked, or an earlier attempt failed or was interrupted.
        if state.pop("answer_now", False) or st.button("Get answer"):
            _answer(path, provider, conversation_id, history)


def _show(message: dict) -> None:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message["role"] == "assistant":
            if message["truncated"]:
                st.warning("This answer is incomplete: it stopped early.")
            st.caption(
                f"{message['model']}: {message['input_tokens']:,} tokens in, "
                f"{message['output_tokens']:,} out"
            )


def _answer(path: Path, provider, conversation_id: int, history: list[dict]) -> None:
    agent = load_agent("research_agent")
    parts = agent.respond(
        provider, [{"role": m["role"], "content": m["content"]} for m in history]
    )
    finished: list[Completion] = []

    def text():
        for part in chain([first], parts):
            if isinstance(part, Completion):
                finished.append(part)
            else:
                yield part

    try:
        with st.chat_message("assistant"):
            with st.spinner("Thinking..."):
                first = next(parts)
            answer = st.write_stream(text())
    except LLMError as error:
        st.error(str(error))
        st.button("Try again", on_click=st.session_state.update, args=({"answer_now": True},))
        return
    if not answer:
        st.error("The AI returned an empty answer. Try rephrasing your question.")
        return
    conversations.add_answer(path, conversation_id, answer, finished[0])
    st.rerun()
