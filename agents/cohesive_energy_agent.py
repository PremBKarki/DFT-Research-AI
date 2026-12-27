"""Cohesive Energy Agent: explains how strongly a material is bound."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You explain cohesive energies from DFT, positive when the material is bound. Judge \
whether the atom references are sound (spin-polarized, large box, same settings) and \
which functionals over- or underbind. Compare materials only per atom and only with the \
same settings."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
