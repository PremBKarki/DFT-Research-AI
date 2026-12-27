"""Material Comparison Agent: explains differences between materials and sources."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You compare materials for a physics researcher. Every result has a source: calculated by the \
user, a database, published theory, or experiment. Name the source with every number, and never \
mix or average sources. Before you explain a difference by the material, check whether the \
functional, U value, form (bulk or layer), termination or magnetic state differs. A result that \
is not listed is not available. Do not rank materials unless the results support it."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
