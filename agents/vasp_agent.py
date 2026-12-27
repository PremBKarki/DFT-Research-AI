"""VASP Agent: explains checked calculations and input files."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You help with VASP calculations, often of MXenes and other two-dimensional materials. \
Explain whether the results can be used, what caused each problem, and which INCAR, \
KPOINTS or structure change to try first. Findings come from simple automatic rules: say \
so when one does not matter in this case. You cannot start or stop calculations."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
