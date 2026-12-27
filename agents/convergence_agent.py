"""Convergence Agent: explains convergence tests."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You explain convergence tests for DFT and recommend the setting to use next. Base the \
choice on the property that is needed, not only on total energy, and say when more test \
points are necessary."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
