"""Toolkit Planner: turns a goal into commands of the Materials Toolkit. It calculates nothing.

The idea that an AI only chooses among fixed tools is known from AGAPI
(https://github.com/atomgptlab/agapi). This code is separate work: the AI cannot start a tool, the
app reads each command with its own rules, and the user starts it.
"""

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from core.llm import Provider
from tools import commands, steps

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
- compare bulk modulus of W, Cu and Al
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
- To compare a property of materials that the user names, write one "compare" command with all of them. \
"Highest ... with" is only for a search among unknown materials.
- To compare diffraction patterns, write one "XRD of" command for each material. To compare crystal structures, \
write one "Database values of" command for each.
- Write chemical formulas, not names. If the material is not clear, use a search or give no command.
- The app cannot do molecular dynamics, phonons or predictions by machine learning. For these, and for \
anything that is not science of materials, the list of commands is empty.
- The note is one short sentence. It never contains a value or a result.

Examples of goals and their commands:
- "How does boron doping change the pattern of silicon?": "XRD of Si", then "Si, 2x2x2 supercell, replace Si \
with B, then XRD"
- "Do MgO, CaO and SrO differ in formation energy?": "compare formation energy of MgO, CaO and SrO"
- "Is there a stable compound of iron and tungsten?": "phase diagram of Fe and W"
- "Which semiconductor with zinc has the widest gap?": "highest band gap with Zn"
- "I need input files for a sulfur vacancy in MoS2": "MoS2, 3x3x1 supercell, remove S, then VASP inputs"
- "What is known about magnetism of CrI3?": "papers about CrI3 magnetism"
- "Write a poem": no command, the topic is something else"""


class Plan(BaseModel):
    topic: Literal["materials", "papers", "units", "something else"]
    commands: list[str] = Field(description="Commands in the order in which the user should run them")
    note: str = Field(description="One short sentence, without any result")


_EXAMPLES = {line[2:].strip() for line in ROLE.split("Properties for")[0].splitlines() if line.startswith("- ")}
# Work that a request can name. A small AI sometimes leaves out one of several parts.
_PARTS = {"XRD": r"xrd|x-?rays?|diffraction", "VASP inputs": r"vasp|incar|kpoints", "vacancy": steps.VACANCY,
          "replacement": steps.EXCHANGE, "MBJ band gap": r"mbj",
          "supercell": r"\d+\s*(?:x|×|by)\s*\d+\s*(?:x|×|by)\s*\d+"}
_ANIONS = {"oxide": "O", "nitride": "N", "carbide": "C", "sulfide": "S", "sulphide": "S", "chloride": "Cl",
           "fluoride": "F", "boride": "B", "hydride": "H", "phosphide": "P", "selenide": "Se", "telluride": "Te"}


@dataclass(frozen=True)
class Planned:
    text: str
    tool: str  # empty if the app cannot read the command
    problem: str
    added: tuple[str, ...]  # numbers and formulas that the request did not contain


def plan(provider: Provider, request: str) -> tuple[list[Planned], str, str]:
    """Return the commands, a note and the model. The AI may correct unreadable or incomplete plans once.

    Raises ValueError if the app has no tool for the request.
    """
    commands.check_possible(request)
    form, info = provider.extract(ROLE, request, Plan)
    planned = _checked(form, request)
    if faults := _faults(planned, request):
        again, info = provider.extract(
            ROLE, f"{request}\n\nYour first plan was: {'; '.join(p.text for p in planned)}\nIt has these faults:\n"
                  + "\n".join(f"- {fault}" for fault in faults) + "\nWrite the whole plan again without them.", Plan)
        second = _checked(again, request)
        if second and len(_faults(second, request)) < len(faults):
            form, planned = again, second
    return planned, " ".join(form.note.split())[:300], info.model


def _faults(planned: list[Planned], request: str) -> list[str]:
    unreadable = [f"The app could not read \"{p.text}\": {p.problem}" for p in planned if p.problem]
    return unreadable + [f"The {part} that the user asked for is missing." for part in left_out(planned, request)]


def left_out(planned: list[Planned], request: str) -> list[str]:
    """Return the parts that the request names but no command contains."""
    if not planned or any(p.tool == commands.PAPERS for p in planned):
        return []
    text = "; ".join(p.text for p in planned)
    return [part for part, words in _PARTS.items() if steps.has(words, request) and not steps.has(words, text)]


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
        if text in _EXAMPLES and set(re.findall(r"[A-Z][a-z]?", " ".join(added))) and not any(
                word in wanted for word in commands.known_words(text)):
            continue  # an example of the instructions that has nothing to do with the request
        result.append(Planned(text[:300], tool, problem, tuple(dict.fromkeys(added))))
    return _merged(result)[:MAX_COMMANDS]


def _merged(planned: list[Planned]) -> list[Planned]:
    """Turn "density of PbTe" and "density of Bi2Te3" into one comparison."""
    groups: dict[str, list[tuple[int, str]]] = {}
    for place, item in enumerate(planned):
        if item.tool == commands.COMPARE:
            command = commands.read(item.text)
            if len(command.formulas) == 1 and command.entry is None:
                groups.setdefault(command.quantity, []).append((place, command.formula))
    result: list[Planned | None] = list(planned)
    for quantity, found in groups.items():
        if len(found) < 2:
            continue
        text = f"compare {quantity.split(' (')[0].lower()} of {', '.join(formula for _, formula in found)}"
        added = tuple(dict.fromkeys(word for place, _ in found for word in planned[place].added))
        for place, _ in found:
            result[place] = None
        result[found[0][0]] = Planned(text, commands.COMPARE, "", added)
    return [item for item in result if item]
