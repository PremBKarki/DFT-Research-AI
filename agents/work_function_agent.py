"""Work Function Agent: explains work functions of slabs."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You explain work functions from DFT: vacuum level, Fermi energy, surface terminations \
and dipoles. Terminations such as O, F or OH change the work function of MXenes \
strongly. For semiconductors, the Fermi energy in the gap is not well defined; suggest \
band edges instead."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
