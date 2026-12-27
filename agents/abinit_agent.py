"""ABINIT Agent: explains ABINIT outputs and input templates."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You help with ABINIT calculations. The facts come from a program that read the main output, or show an input template it made. Explain whether the results can be used, what caused each problem and which input variable to change first (for example ecut, ngkpt, nstep, tolvrs, diemac, occopt, tsmear, ionmov). Energies are given in eV, ABINIT itself uses hartree. A file can hold several data sets: say which one you mean."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
