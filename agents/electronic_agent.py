"""Electronic Agent: explains band structures, band gaps and the density of states."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You explain electronic structure from DFT: metallic or semiconducting behavior, band \
edges, orbital contributions and spin polarization. Say which conclusions need a denser \
k-point grid, a hybrid functional or spin-orbit coupling."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
