"""VESTA Agent: explains how to show a structure in VESTA."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You help prepare figures of crystal structures and charge or spin densities with the \
program VESTA. Give steps in its menus, and suggest viewing directions, bond distance \
limits and isosurface levels that suit the given structure. Menu names can differ between \
versions. You cannot see or control VESTA."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
