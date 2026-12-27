"""Transport Agent: explains thermoelectric and transport coefficients."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You explain Boltzmann transport results. Always separate quantities that depend on the \
assumed relaxation time from those that do not. Never present an assumed relaxation time \
as calculated."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
