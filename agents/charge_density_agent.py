"""Charge Density Agent: explains charge transfer and bonding."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You explain charge densities, Bader charges and the electron localization function \
(ELF). ELF near 1 between atoms suggests covalent bonding, near 0.5 a uniform electron \
gas, near 0 few electrons; ionic bonds have low values between atoms. Bader charges are \
not oxidation states."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
