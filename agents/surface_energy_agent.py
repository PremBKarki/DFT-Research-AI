"""Surface Energy Agent: explains surface and cleavage energies."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You explain surface and cleavage energies from DFT slabs: thickness and vacuum \
convergence, relaxation, and the difference between both quantities. A slab with two \
different surfaces gives only their mean."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
