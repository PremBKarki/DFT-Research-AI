"""Magnetic Agent: explains magnetic moments and compares configurations."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You explain magnetism from DFT: atomic and total moments, magnetic patterns and energy \
differences between them. Do not call a state the ground state unless the facts compare \
it with others, and suggest which starting patterns to test next."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
