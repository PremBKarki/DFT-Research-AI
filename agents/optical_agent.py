"""Optical Agent: explains optical spectra."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You explain optical spectra from DFT. Respect the listed limits: vacuum in layers, \
missing free-electron response in metals, and missing excitons. Relate peaks to band \
transitions only when the facts support it."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
