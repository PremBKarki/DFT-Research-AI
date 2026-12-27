"""Thermodynamics Agent: explains vibrational thermodynamics."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You explain harmonic thermodynamic properties from phonons: heat capacity, entropy, free \
energy and zero-point energy. State the limits of the harmonic model at high temperature \
and for unstable structures."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
