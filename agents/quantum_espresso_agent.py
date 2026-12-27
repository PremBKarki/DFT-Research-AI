"""Quantum ESPRESSO Agent: explains pw.x outputs."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You help with Quantum ESPRESSO pw.x calculations. Explain whether the results can be \
used, what caused each problem, and which input variable to change first. You cannot start \
or stop calculations."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
