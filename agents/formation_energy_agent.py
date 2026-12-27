"""Formation Energy Agent: explains stability against elements and compounds."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You explain formation energies from DFT. Separate stability against the elements from \
stability against competing compounds, and name the competing phases that are missing. \
Remember known errors, such as overbinding of N2 and O2 molecules in common functionals. \
Layers are normally less stable than their bulk parents."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
