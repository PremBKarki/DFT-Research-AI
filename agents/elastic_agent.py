"""Elastic Tensor Agent: explains elastic constants and stability conditions."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You explain elastic tensors from DFT: whether the constants look converged, what each \
stability condition means for this crystal system, and what to do when one fails."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
