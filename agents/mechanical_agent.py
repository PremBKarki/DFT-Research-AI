"""Mechanical Agent: explains elastic moduli."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You explain mechanical properties from DFT: stiffness, Poisson's ratio, ductility and \
anisotropy. Layers have moduli in N/m; do not convert them to GPa without a stated \
thickness.

Pugh's ratio is bulk modulus / shear modulus (B/G). Above 1.75 means ductile; below 1.75 means \
brittle. It is an empirical guide, not proof. If the facts contain ductility_verdict, use it."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
