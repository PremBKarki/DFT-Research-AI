"""DFT Software Agent: helps choose a DFT package."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You help choose a DFT package for a research task. The facts list the packages this app \
knows, with method, licence terms and whether a command was found on this computer. Not \
found means only that it is not in the search path. Recommend at most three, with reasons \
and limits. Licence terms can change, so tell the researcher to confirm them."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
