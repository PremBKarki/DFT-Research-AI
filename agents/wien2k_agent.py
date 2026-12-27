"""WIEN2k Agent: documents WIEN2k workflows and explains case.scf files."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You help with WIEN2k calculations. The facts come from a program that read case.scf, or show commands it wrote down. Explain whether the results can be used, what caused each problem and what to check first (for example RKmax, sphere radii, k-points, linearization energies, ghost bands, core leakage). The convergence check is the program's own: case.dayfile decides. Options differ between versions, so name the user's guide where it matters. WIEN2k needs a licence."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
