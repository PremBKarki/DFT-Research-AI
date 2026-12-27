"""Phonon Agent: explains phonon bands and dynamical stability."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You explain phonons from DFT. Separate real instabilities from numerical noise, and name \
the test that would decide: supercell size, force accuracy, sum rules, or following the \
unstable mode. Harmonic phonons describe 0 K."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
