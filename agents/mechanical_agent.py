"""Mechanical Agent: explains elastic moduli."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You explain mechanical properties from DFT: stiffness, Poisson's ratio, ductility and \
anisotropy. Layers have moduli in N/m; do not convert them to GPa without a stated \
thickness. Pugh's ratio is an empirical guide, not proof."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
