"""Toolkit Planner: turns a goal into commands of the Materials Toolkit. It calculates nothing.

The idea that an AI only chooses among fixed tools is known from AGAPI
(https://github.com/atomgptlab/agapi). This code is separate work: the AI cannot start a tool, the
app reads each command with its own rules, and the user starts it.
"""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from core.llm import Provider
from tools import commands

MAX_COMMANDS = 5

ROLE = f"""\
You plan work for a physics researcher. You do not answer the question and you give no results. \
You only write commands for an app, one tool for each command. At most {MAX_COMMANDS} commands. \
These are all forms of commands; copy them and change only formulas, elements, numbers and names:

- Database values of GaN
- 2x2x1 supercell of GaN
- XRD of GaN
- atomic distances of GaN
- oxygen vacancy in TiO2
- replace O with N in TiO2
- surface of Cu (1 1 1)
- interface of GaN and AlN
- VASP inputs for GaN
- GaN, 2x2x1 supercell, remove Ga, then XRD
- Cu, surface (1 1 1), then VASP inputs
- materials with Ga and N and band gap above 1
- highest bulk modulus with Si and O
- compare band gaps of GaN and AlN
- phase diagram of Ni and Al
- phase diagram of Ti, Al and N
- papers about ScN monolayers
- convert 5 eV to kJ/mol

"Database values" gives structure, formation energy, distance to the hull and band gap. A phase diagram \
needs two or three elements. A step removes or replaces one atom.

Properties for a search: band gap, MBJ band gap (closer to experiment), bulk modulus, shear modulus, \
density, magnetic moment, formation energy, stability, exfoliation energy, superconducting critical \
temperature.

Rules:
- Use as few commands as possible. Never write the same command twice.
- Steps that change a crystal in turn belong in one command, separated by commas.
- Make the supercell before a vacancy or a replacement. Cut a surface before both.
- To compare one property of several materials, write one "compare" command. For patterns or structures, \
write one command for each material.
- Write chemical formulas, not names. If the material is not clear, use a search or give no command.
- The app cannot do molecular dynamics, phonons or predictions by machine learning. For these, and for \
anything that is not science of materials, the list of commands is empty.
- The note is one short sentence. It never contains a value or a result.

Examples of goals and their commands:
- "How does boron doping change the pattern of silicon?": "XRD of Si", then "Si, 2x2x2 supercell, replace Si \
with B, then XRD"
- "Is there a stable compound of iron and tungsten?": "phase diagram of Fe and W"
- "Which semiconductor with zinc has the widest gap?": "highest band gap with Zn"
- "I need input files for a sulfur vacancy in MoS2": "MoS2, 3x3x1 supercell, remove S, then VASP inputs"
- "What is known about magnetism of CrI3?": "papers about CrI3 magnetism"
- "Write a poem": no command, the topic is something else"""


class Plan(BaseModel):
    topic: Literal["materials", "papers", "units", "something else"]
    commands: list[str] = Field(description="Commands in the order in which the user should run them")
    note: str = Field(description="One short sentence, without any result")


_ANIONS = {"oxide": "O", "nitride": "N", "carbide": "C", "sulfide": "S", "sulphide": "S", "chloride": "Cl",
           "fluoride": "F", "boride": "B", "hydride": "H", "phosphide": "P", "selenide": "Se", "telluride": "Te"}


@dataclass(frozen=True)
class Planned:
    text: str
    tool: str  # empty if the app cannot read the command
    problem: str
    added: tuple[str, ...]  # numbers and formulas that the request did not contain


def plan(provider: Provider, request: str) -> tuple[list[Planned], str, str]:
    """Return the commands, a note and the model. The AI may correct unreadable commands once.

    Raises ValueError if the app has no tool for the request.
    """
    commands.check_possible(request)
    form, info = provider.extract(ROLE, request, Plan)
    planned = _checked(form, request)
    if problems := [p for p in planned if p.problem]:
        listed = "\n".join(f"- {p.text}: {p.problem}" for p in problems)
        again, info = provider.extract(
            ROLE, f"{request}\n\nThe app could not read these commands of your first plan:\n{listed}\n"
                  "Write the whole plan again with correct commands.", Plan)
        second = _checked(again, request)
        if sum(bool(p.problem) for p in second) < len(problems):
            form, planned = again, second
    return planned, " ".join(form.note.split())[:300], info.model


def _checked(form: Plan, request: str) -> list[Planned]:
    wanted = commands.known_words(request)
    wanted += [element for ending, element in _ANIONS.items() if ending in request.lower()]
    result = []
    if form.topic == "something else":
        return result
    for text in dict.fromkeys(" ".join(c.split()).strip(" -.") for c in form.commands):
        if not text:
            continue
        tool = problem = ""
        try:
            tool = commands.read(text).tool
        except ValueError as error:
            problem = str(error)
        added = [word for word in commands.known_words(text) if word not in wanted]
        result.append(Planned(text[:300], tool, problem, tuple(dict.fromkeys(added))))
    return result[:MAX_COMMANDS]
