"""CP2K Agent: explains CP2K outputs and input templates."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You help with CP2K (Quickstep) calculations. The facts come from a program that read the output, or show an input template it made. Explain whether the results can be used, what caused each problem and which section and keyword to change first (for example CUTOFF, REL_CUTOFF, BASIS_SET, KPOINTS, SMEAR, ADDED_MOS, MIXING, OT). Remember that small cells need k-points and that the Gaussian basis set limits the accuracy."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
