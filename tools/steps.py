"""Several steps in one command: "GaN, 2x2x1 supercell, remove one Ga, then XRD". No AI is used.

The idea that each tool passes its result to the next one is known from agents such as AGAPI
(https://github.com/atomgptlab/agapi). This code is separate work.
"""

import re
from dataclasses import dataclass, replace

from tools import materials_toolkit as toolkit
from tools.structure_analyzer import layer, transform

SUPERCELL, REMOVE, REPLACE, SURFACE = "supercell", "remove", "replace", "surface"
XRD, RDF, INPUTS = "XRD", "distances", "VASP inputs"
MAX_STEPS = 8
SEPARATION = 10.0  # angstrom; closer copies of a defect influence each other clearly


@dataclass(frozen=True)
class Step:
    action: str
    repeats: tuple[int, int, int] | None = None
    element: str | None = None  # atom to remove or replace
    new: str | None = None
    plane: tuple[int, int, int] | None = None

    @property
    def builds(self) -> bool:
        """Whether the step changes the crystal. The others only examine it."""
        return self.action in (SUPERCELL, REMOVE, REPLACE, SURFACE)

    def __str__(self) -> str:
        """Write the step so that it can be read again."""
        match self.action:
            case "supercell":
                return f"{'x'.join(map(str, self.repeats))} supercell"
            case "remove":
                return f"remove {self.element}" if self.element else "vacancy"
            case "replace":
                return f"replace {self.element} with {self.new}" if self.element else f"dope with {self.new}"
            case "surface":
                return f"surface ({' '.join(map(str, self.plane))})"
        return self.action


@dataclass(frozen=True)
class Built:
    step: Step  # with the atom that was used
    cells: list[toolkit.Cell]  # one for each kind of site or termination
    notes: list[str]


def text(steps: tuple[Step, ...]) -> str:
    return ", then ".join(map(str, steps))


def apply(structure, step: Step, earlier: tuple[Step, ...] = ()) -> Built:
    """Return the changed crystals. Nothing is relaxed."""
    notes = []
    if step.action == SUPERCELL:
        if any(other.action in (REMOVE, REPLACE) for other in earlier):
            notes.append("The defect was repeated too, so its concentration is the same. "
                         "For a single defect, make the supercell first.")
        if step.repeats[2] > 1 and layer(structure)[1] is not None:
            raise ValueError("This cell contains vacuum along c. Repeat it only along a and b, for example 2x2x1.")
        cell = transform(structure, "supercell", step.repeats)
        return Built(step, [toolkit.Cell("x".join(map(str, step.repeats)), cell, {"Atoms": len(cell)})], notes)
    if step.action == SURFACE:
        if any(other.builds for other in earlier):  # the plane belongs to the cell of the perfect crystal
            raise ValueError("Cut the surface first. Then make the supercell and the defect.")
        cells = toolkit.slabs(structure, step.plane)
        if len(cells) > 1:
            notes.append(f"There are {len(cells)} different surfaces.")
        if not all(cell.facts["Two equal surfaces"] for cell in cells):
            notes.append("A slab with two different surfaces can have a dipole.")
        return Built(step, cells, notes)

    elements = [element.symbol for element in structure.composition.elements]
    if step.element is None:
        guess = toolkit.likely_site(elements, step.new) if step.action == REPLACE else elements[0]
        if len(elements) > 1:
            notes.append(f"You did not name the atom to replace, so I chose {guess}.")
        step = replace(step, element=guess)
    repeats = (1, 1, 1)
    if any(other.action in (SUPERCELL, REMOVE, REPLACE) for other in earlier):
        small = [n > 1 for n in toolkit.repeats_for(structure, SEPARATION)]
        if any(small):
            notes.append(f"Copies of the defect are closer than {SEPARATION:g} Å. A larger supercell is safer.")
    else:
        repeats = toolkit.repeats_for(structure, SEPARATION)
        if max(repeats) > 1:
            notes.append(f"The cell was first repeated {'x'.join(map(str, repeats))}, so that copies of the defect "
                         f"are at least {SEPARATION:g} Å apart.")
    cells = toolkit.point_defects(structure, step.element, step.new, repeats)
    if len(cells) > 1:
        notes.append(f"There are {len(cells)} kinds of {step.element} sites.")
    return Built(step, cells, notes)


def describe(built: Built, cell: toolkit.Cell) -> str:
    """Say in a few words what was built."""
    formula, atoms = cell.structure.composition.reduced_formula, len(cell.structure)
    step = built.step
    what = {
        SUPERCELL: lambda: f"{step} ready",
        REMOVE: lambda: f"one {step.element} removed",
        REPLACE: lambda: f"one {step.element} replaced by {step.new}",
        SURFACE: lambda: f"slab cut along {' '.join(map(str, step.plane or ()))}, "
                         f"{layer(cell.structure)[0]:.1f} angstrom thick",
    }[step.action]()
    return f"{what}, {atoms} atoms, {formula}"


# ---- Reading. `commands` finds the crystal; here each part of the sentence becomes steps. ----

_REPEATS = re.compile(r"\b(\d{1,2})\s*(?:x|×|by)\s*(\d{1,2})\s*(?:x|×|by)\s*(\d{1,2})\b", re.I)
VACANCY = r"vacanc(?:y|ies)|remov\w*|delet\w*"
EXCHANGE = r"dop(?:e|ed|ing|ants?)|substitut\w*|replac\w*"
_CUT = r"surfaces?|slabs?|facets?"
_EXAMINE = (
    (XRD, r"xrd|x-?\s?rays?|diffraction|diffractogram"),
    (RDF, r"rdf|radial|distances?|neighbou?rs?"),
    (INPUTS, r"inputs?|incar|kpoints|vasp|relax\w*"),
)
_VERBS = (r"remove|delete|replace|substitute|dope|make|create|build|cut|calculate|compute|show|plot|generate|"
          r"prepare|give|get|find|take|xrd|x-?rays?|vasp|relax")
_BREAK = re.compile(
    rf"\s*(?:;|→|->|,(?![^(\[]*[)\]])(?!\s*-?\d\b)|\.\s+(?=[A-Za-z])|\b(?:and\s+)?then\b|\band\b(?=\s+(?:{_VERBS})\b))\s*", re.I)
_LIST = re.compile(r"(?:^|(?<=[\s,.;]))[1-9][.)]\s+(?=[A-Za-z])")
_MANY = re.compile(r"\b(?:two|three|four|five|six|seven|eight|nine|all|both|every|[2-9]|\d{2,})\s+"
                   r"(?:[A-Z][a-z]?\b|atoms?\b)")
_NOT_HERE = (r"predict\w*|optimi[sz]\w*|anneal\w*|melt\w*|molecular dynamics|band ?structures?|band ?gaps?|dos|"
             r"density of states|phonons?|elastic\w*|energy|energies|interfaces?|match\w*|phase diagrams?|papers?")


# Parts that need no step: the crystal is searched and drawn anyway.
_NO_STEP = r"find|take|use|start|structure|crystal|most stable|please|show|3-?\s?d|view|draw"


def has(words: str, part: str) -> bool:
    return re.search(rf"\b(?:{words})\b", part, re.I) is not None


def split(sentence: str) -> list[str]:
    if re.match(r"\s*1[.)]\s", sentence):
        sentence = _LIST.sub("; ", sentence)
    return [part for part in (p.strip(" ,.;") for p in _BREAK.split(sentence)) if part]


def actions(part: str) -> list[str]:
    """Return the steps that a part names, in the order in which they are useful."""
    found = [SURFACE] if has(_CUT, part) else []
    if _REPEATS.search(part):
        found.append(SUPERCELL)
    if has(VACANCY, part):
        found.append(REMOVE)
    elif has(EXCHANGE, part):
        found.append(REPLACE)
    return found + [action for action, words in _EXAMINE if has(words, part)]


def count(sentence: str) -> int:
    return sum(len(actions(part)) for part in split(sentence))


def ordered(sentence: str) -> bool:
    """Whether the user states the order, for example with "then" or with numbers."""
    return re.search(r"\bthen\b|→|->|^\s*1[.)]\s", sentence, re.I) is not None


def _arrange(steps: list[Step]) -> list[Step]:
    """Bring steps without a stated order into the useful one, as for "XRD of N-doped TiO2, 2x2x2 supercell"."""
    if len(steps) > 1 and not steps[0].builds and steps[-1].builds:
        first = next(i for i, step in enumerate(steps) if step.builds)
        steps = steps[first:] + steps[:first]
    order = iter(sorted((s for s in steps if s.builds), key=lambda s: {SURFACE: 0, SUPERCELL: 1}.get(s.action, 2)))
    return [next(order) if step.builds else step for step in steps]


def read(sentence: str, crystal: str, in_order: bool | None = None) -> tuple[Step, ...]:
    """Read the steps for a crystal. A part that is not understood is an error, never left out."""
    from tools import commands

    steps, asked = [], []
    for part in split(sentence):
        found = actions(part)
        if other := re.search(rf"\b(?:{_NOT_HERE})\b", part, re.I):
            raise ValueError(f"\"{other[0]}\" cannot be a step. Possible steps: supercell, remove an atom, replace "
                             "an atom, surface, XRD, distances, VASP inputs.")
        if has("supercells?", part) and SUPERCELL not in found:
            raise ValueError("Write the size of the supercell, for example 2x2x1.")
        if not found:
            if crystal in commands.formulas_in(part) or has(_NO_STEP, part):
                continue
            raise ValueError(f"The step \"{part}\" was not understood. Example: GaN, 2x2x1 supercell, remove one Ga, "
                             "then XRD.")
        # "VASP inputs for N-doped TiO2, 2x2x2 supercell": what is asked first is done last.
        late = not (ordered(sentence) if in_order is None else in_order) and re.search(r"\b(?:of|for|from)\b", part)
        group = [_step(action, part, crystal) for action in found]
        steps += [s for s in group if s.builds or not late]
        asked += [s for s in group if not s.builds and late]
    steps += asked
    if not (ordered(sentence) if in_order is None else in_order):
        steps = _arrange(steps)
    if not steps:
        raise ValueError("Write at least one step, for example: 2x2x1 supercell, remove O, then XRD.")
    if len(steps) > 1 and len(re.findall("[A-Z]", crystal)) > 1 and any(
            step.action == REMOVE and step.element is None for step in steps):
        raise ValueError(f"Name the atom to remove from {crystal}, for example: remove O.")
    if len(steps) > MAX_STEPS:
        raise ValueError(f"At most {MAX_STEPS} steps are possible in one command.")
    return tuple(steps)


def _step(action: str, part: str, crystal: str) -> Step:
    from tools import commands

    if action == SUPERCELL:
        repeats = tuple(int(number) for number in _REPEATS.search(part).groups())
        if not all(1 <= number <= 10 for number in repeats):
            raise ValueError("A supercell can repeat the cell 1 to 10 times in each direction.")
        return Step(action, repeats=repeats)
    part = _REPEATS.sub(" ", part)
    if action == SURFACE:
        planes = commands.planes_in(part)
        if len(planes) != 1:
            raise ValueError("Name one plane for the surface, for example: surface (1 1 0).")
        return Step(action, plane=planes[0])
    if action in (REMOVE, REPLACE):
        if _MANY.search(part):
            raise ValueError("One step changes one atom. Write the step again for the next atom.")
        element, new = commands.defect_in(part, crystal)
        if action == REPLACE and new is None:
            raise ValueError("Name the new atom, for example: replace O with N.")
        return Step(action, element=element, new=new)
    return Step(action)
