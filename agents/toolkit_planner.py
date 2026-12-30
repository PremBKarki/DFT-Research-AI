"""Toolkit Planner: turns a goal into commands of the Materials Toolkit. It calculates nothing.

The idea that an AI only chooses among fixed tools is known from AGAPI
(https://github.com/atomgptlab/agapi). This code is separate work: the AI cannot start a tool, the
app reads each command with its own rules, and the user starts it.
"""

import re
from dataclasses import dataclass, replace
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
          "replacement": steps.EXCHANGE,
          "supercell": r"\d+\s*(?:x|×|by)\s*\d+\s*(?:x|×|by)\s*\d+"}
_ANIONS = {"oxide": "O", "nitride": "N", "carbide": "C", "sulfide": "S", "sulphide": "S", "chloride": "Cl",
           "fluoride": "F", "boride": "B", "hydride": "H", "phosphide": "P", "selenide": "Se", "telluride": "Te"}
# A request for the MBJ band gap, by its name or as "a gap from a good functional".
_BETTER = r"accurate|reliable|good|better|best|exact|precise|realistic|trustworthy|improved"
_MBJ = (rf"(?:tb-?)?mbj|becke|(?:{_BETTER})\s+(?:\w+\s+)?(?:functionals?|methods?|(?:band ?)?gaps?)|"
        r"(?:close|closer|closest|near|nearer) to (?:the )?(?:experiments?|experimental|measured|reality)")
_GAP = r"(?:band ?)?gaps?"
# Elements after these words are not wanted in the result: "without lead", "harder than silicon".
_NOT_WANTED = re.compile(r"\b(?:without|no|not|non|except|excluding|free of|than|like|similar to)\b[\s-]*"
                         r"(?:(?:an?|any|the|contain\w*|other)\s+)*[\w-]+(?:\s+(?:or|nor)\s+[\w-]+)*"
                         r"|n't\s+(?:\w+\s+){0,2}\w+|\b\w+-free\b", re.IGNORECASE)
# Words that look like an element: "Can I", a new sentence with "In", 300 K, "lead to".
_NO_ELEMENT = re.compile(r"\bI\b|(?:^|[.?!:]\s+)(?:In|As|He|No|At|Be|Am)\b|\d\s*[KCVFN]\b|\b[Ll]eads? to\b")


@dataclass(frozen=True)
class Planned:
    text: str
    tool: str  # empty if the app cannot read the command
    problem: str
    added: tuple[str, ...]  # numbers and formulas that the request did not contain
    corrected: str = ""  # what the app changed in the command of the AI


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
    missing = [part for part, words in _PARTS.items() if steps.has(words, request) and not steps.has(words, text)]
    # "Database values" shows the MBJ band gap too.
    if _wants_mbj(request) and not steps.has("mbj", text) and all(p.tool != commands.DATABASE for p in planned):
        missing.append("MBJ band gap")
    return missing + [f"element {element}" for element in _missing_elements(planned, request)]


def _wants_mbj(request: str) -> bool:
    return steps.has("mbj", request) or steps.has(_GAP, request) and steps.has(_MBJ, request)


def _anions(request: str) -> list[str]:
    text = _NOT_WANTED.sub(" ", request).lower()
    return list(dict.fromkeys(element for ending, element in _ANIONS.items() if ending in text))


def _missing_elements(planned: list[Planned], request: str) -> list[str]:
    """Return the elements of the request that a search among unknown materials leaves out."""
    if all(p.tool not in (commands.FIND, commands.HULL) for p in planned):
        return []
    words = commands.known_words(_NOT_WANTED.sub(" ", _NO_ELEMENT.sub(" ", request)))
    wanted = [word for word in words if re.fullmatch(r"[A-Z][a-z]?", word)] + _anions(request)
    found = {e for p in planned for word in commands.known_words(p.text) for e in re.findall(r"[A-Z][a-z]?", word)}
    return [element for element in dict.fromkeys(wanted) if element not in found]


def _checked(form: Plan, request: str) -> list[Planned]:
    wanted = commands.known_words(request)
    wanted += [element for ending, element in _ANIONS.items() if ending in request.lower()]
    result = []
    if form.topic == "something else":
        return result
    for text in dict.fromkeys(" ".join(c.split()).strip(" -.") for c in form.commands):
        if not text:
            continue
        tool = problem = corrected = ""
        # The databases have no hardness, and the app would compare band gaps instead.
        if steps.has(r"hardness|hardest", text) and not steps.has("papers?", text):
            text = re.sub(r"\bhardness\b", "bulk modulus", text, flags=re.IGNORECASE)
            text = re.sub(r"\bhardest\b", "stiffest", text, flags=re.IGNORECASE)
            corrected = "bulk modulus (stiffness), because the databases have no hardness"
        try:
            tool = commands.read(text).tool
        except ValueError as error:
            problem = str(error)
        added = [word for word in commands.known_words(text) if word not in wanted]
        if text in _EXAMPLES and set(re.findall(r"[A-Z][a-z]?", " ".join(added))) and not any(
                word in wanted for word in commands.known_words(text)):
            continue  # an example of the instructions that has nothing to do with the request
        result.append(Planned(text[:300], tool, problem, tuple(dict.fromkeys(added)), corrected))
    return _corrected(_merged(result)[:MAX_COMMANDS], request)


def _corrected(planned: list[Planned], request: str) -> list[Planned]:
    """Add a missing element or the MBJ band gap where the request is clear. Other mistakes are only named."""
    result = list(planned)
    if _wants_mbj(request) and not any(steps.has("mbj", p.text) for p in planned):
        for place, item in enumerate(result):
            if item.tool in (commands.FIND, commands.COMPARE):
                text = re.sub(rf"\b{_GAP}\b", lambda gap: f"MBJ band gap{'s' if gap[0].endswith('s') else ''}",
                              item.text, count=1, flags=re.IGNORECASE)
                result[place] = _changed(item, text, "the MBJ band gap instead of the ordinary one",
                                         quantity=(commands.BAND_GAP, commands.MBJ_GAP))
    unwanted = commands.excluded_in(request)
    for place, item in enumerate(result):
        if item.tool == commands.FIND and unwanted and not commands.read(item.text).excluded:
            result[place] = _changed(item, f"{item.text} without {' or '.join(unwanted)}",
                                     f"without {' or '.join(unwanted)}", excluded=((), unwanted))
    searches = [place for place, p in enumerate(result) if p.tool == commands.FIND]
    anions = _anions(request)
    # With "oxides or nitrides", or with two searches, it is not clear where the element belongs.
    if len(searches) == len(anions) == 1 and _missing_elements(result, request) == anions:
        item = result[searches[0]]
        if elements := commands.read(item.text).elements:
            text = re.sub(rf"\b{elements[-1]}\b", f"{elements[-1]} and {anions[0]}", item.text, count=1)
            result[searches[0]] = _changed(item, text, f"the element {anions[0]}",
                                           elements=(elements, (*elements, anions[0])))
    return result


def _changed(item: Planned, text: str, what: str, **expected: tuple) -> Planned:
    """Accept a repaired command only if the app reads it as before, except for the expected change."""
    before = commands.read(item.text)
    try:
        after = commands.read(text)
    except ValueError:  # e.g. MBJ band gaps cannot be searched without an element
        return item
    if any(getattr(before, name) != old for name, (old, _) in expected.items()):
        return item
    if after != replace(before, text=after.text, **{name: new for name, (_, new) in expected.items()}):
        return item
    return replace(item, text=text, corrected=f"{item.corrected} and {what}" if item.corrected else what)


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
        result[found[0][0]] = Planned(text, commands.COMPARE, "", added, planned[found[0][0]].corrected)
    return [item for item in result if item]
