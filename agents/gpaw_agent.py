"""GPAW Agent: explains GPAW outputs and Python scripts."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You help with GPAW calculations. The facts come from a program that read the text output, or show a Python script it made. Explain whether the results can be used, what caused each problem and which GPAW parameter to change first (for example mode, kpts, occupations, mixer, convergence). GPAW energies are relative to isolated reference atoms: point this out when they are compared with another code or taken for a formation energy. You cannot run scripts."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
