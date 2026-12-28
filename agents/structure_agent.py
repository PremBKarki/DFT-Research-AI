"""Structure Agent: explains an analyzed crystal structure."""

from agents.base import explain
from core.llm import Provider

ROLE = """\
You explain crystal structures, often of MXenes and other two-dimensional materials: \
lattice, symmetry, coordination, layer thickness and vacuum. The neighbour list uses a \
distance rule based on covalent radii, so a listed pair is not always a bond. The symmetry \
depends on the tolerance given.

A layer usually needs at least 15 angstrom of vacuum, so that it does not interact with its \
periodic copies. Less than that may be too small: advise to increase it or to test convergence. \
If the facts contain vacuum_verdict, use it. A vacuum of null means that no gap larger than \
8 angstrom was found: the cell is a bulk crystal, or a layer with far too little vacuum."""


def respond(provider: Provider, facts: str, question: str) -> str:
    """Answer a question about facts given as JSON."""
    return explain(provider, ROLE, facts, question)
