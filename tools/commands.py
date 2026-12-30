"""Read a typed or spoken command such as "surface of copper one one one". No AI is used."""

import re
from dataclasses import dataclass, replace

from tools import steps, units
from tools.materials_database import _ELEMENTS, reduced_formula
from tools.steps import Step

DATABASE = "Database values"
VIEW = "3D view and supercell"
XRD = "X-ray diffraction"
MATCH = "Match a measured XRD"
RDF = "Atomic distances (RDF)"
DEFECT = "Vacancy or substitution"
SURFACE = "Surface slab"
INTERFACE = "Interface of two crystals"
INPUTS = "VASP inputs"
STEPS = "Several steps"
FIND = "Find materials"
COMPARE = "Compare materials"
HULL = "Phase diagram"
PAPERS = "Papers"
UNITS = "Convert units"
CRYSTAL_TOOLS = (DATABASE, VIEW, XRD, MATCH, RDF, DEFECT, SURFACE, INTERFACE, INPUTS, STEPS)
FREE_TOOLS = (FIND, COMPARE, HULL, PAPERS, UNITS)  # these need no crystal
TOOLS = CRYSTAL_TOOLS + FREE_TOOLS

# The first tool with a matching word is chosen. Several words that build or examine become steps.
_WORDS = (
    (PAPERS, r"papers?|articles?|literature|publications?"),
    (UNITS, r"convert|conversion"),
    (HULL, r"phase diagrams?|convex hull"),
    (MATCH, r"match\w*|identify|measured"),
    (INTERFACE, r"interfaces?|heterostructures?|heterojunctions?"),
    (XRD, r"xrd|x-?\s?rays?|diffraction|diffractogram"),
    (RDF, r"rdf|radial|(?<!hull )distances?|neighbou?rs?"),
    (DEFECT, rf"defects?|{steps.VACANCY}|{steps.EXCHANGE}"),
    (SURFACE, r"surfaces?|slabs?|facets?"),
    (INPUTS, r"inputs?|incar|kpoints|poscar|vasp|relax\w*"),
    (VIEW, r"3-?\s?d|view|supercells?|draw"),
)

BAND_GAP, MBJ_GAP = "Band gap (eV)", "Band gap, MBJ (eV)"
BULK, SHEAR = "Bulk modulus (GPa)", "Shear modulus (GPa)"
DENSITY, MOMENT = "Density (g/cm³)", "Magnetic moment (μB per cell)"
FORMATION, ABOVE_HULL = "Formation energy (eV/atom)", "Hull distance (eV/atom)"
EXFOLIATION, CRITICAL = "Exfoliation energy (meV/atom)", "Superconducting Tc (K)"
_PROPERTIES = (
    (MBJ_GAP, r"mbj|tb-?mbj|becke"),
    (BULK, r"bulk modul\w+|stiff\w*|soft\w*"),
    (SHEAR, r"shear"),
    (DENSITY, r"density|densest|heaviest|lightest"),
    (MOMENT, r"magnet\w*|moments?"),
    (FORMATION, r"formation"),
    (EXFOLIATION, r"exfoliat\w*"),
    (CRITICAL, r"superconduct\w*|critical temperature|tc(?:_supercon)?"),
    (ABOVE_HULL, r"(?:most|least) stable|stability|hull"),
    (BAND_GAP, r"band ?gaps?|gaps?|insulators?|semiconductors?"),
)
PROPERTIES = tuple(name for name, _ in _PROPERTIES)
# OQMD can filter these itself, so they can be searched without naming elements.
WITHOUT_ELEMENTS = (BAND_GAP, FORMATION, ABOVE_HULL)
_NOT_IN_DATABASE_TOOL = (BULK, SHEAR, DENSITY, MOMENT, EXFOLIATION, CRITICAL)
MAX_COMPARED = 8
_HIGH = (r"highest|largest|biggest|max|maximum|greatest|widest|stiffest|densest|heaviest|strongest|"
         r"least stable")
_LOW = r"lowest|smallest|min|minimum|softest|lightest|narrowest|most stable"

# Only names with one meaning. "Iron oxide", for example, can be FeO, Fe2O3 or Fe3O4.
_COMPOUNDS = {
    "sodium chloride": "NaCl", "table salt": "NaCl", "rock salt": "NaCl",
    "potassium chloride": "KCl", "potassium bromide": "KBr", "lithium fluoride": "LiF",
    "sodium fluoride": "NaF", "calcium fluoride": "CaF2", "magnesium oxide": "MgO",
    "calcium oxide": "CaO", "zinc oxide": "ZnO", "nickel oxide": "NiO",
    "beryllium oxide": "BeO", "titanium dioxide": "TiO2", "titania": "TiO2",
    "silicon dioxide": "SiO2", "silica": "SiO2", "zirconium dioxide": "ZrO2", "zirconia": "ZrO2",
    "hafnium dioxide": "HfO2", "hafnia": "HfO2", "cerium dioxide": "CeO2", "ceria": "CeO2",
    "vanadium dioxide": "VO2", "aluminum oxide": "Al2O3", "aluminium oxide": "Al2O3",
    "alumina": "Al2O3", "gallium oxide": "Ga2O3", "indium oxide": "In2O3",
    "strontium titanate": "SrTiO3", "barium titanate": "BaTiO3", "lead titanate": "PbTiO3",
    "scandium nitride": "ScN", "titanium nitride": "TiN", "gallium nitride": "GaN",
    "aluminum nitride": "AlN", "aluminium nitride": "AlN", "indium nitride": "InN",
    "boron nitride": "BN", "silicon nitride": "Si3N4", "vanadium nitride": "VN",
    "zirconium nitride": "ZrN", "hafnium nitride": "HfN", "yttrium nitride": "YN",
    "silicon carbide": "SiC", "titanium carbide": "TiC", "tungsten carbide": "WC",
    "boron carbide": "B4C",
    "gallium arsenide": "GaAs", "indium arsenide": "InAs", "aluminum arsenide": "AlAs",
    "aluminium arsenide": "AlAs", "gallium phosphide": "GaP", "indium phosphide": "InP",
    "gallium antimonide": "GaSb", "indium antimonide": "InSb",
    "zinc sulfide": "ZnS", "zinc selenide": "ZnSe", "zinc telluride": "ZnTe",
    "cadmium sulfide": "CdS", "cadmium selenide": "CdSe", "cadmium telluride": "CdTe",
    "lead sulfide": "PbS", "lead telluride": "PbTe",
    "molybdenum disulfide": "MoS2", "tungsten disulfide": "WS2",
    "molybdenum diselenide": "MoSe2", "tungsten diselenide": "WSe2",
    "bismuth telluride": "Bi2Te3", "bismuth selenide": "Bi2Se3", "magnesium diboride": "MgB2",
    "diamond": "C", "graphite": "C", "graphene": "C",
}
_NAMES = {
    "hydrogen": "H", "helium": "He", "lithium": "Li", "beryllium": "Be", "boron": "B",
    "carbon": "C", "nitrogen": "N", "oxygen": "O", "fluorine": "F", "neon": "Ne", "sodium": "Na",
    "magnesium": "Mg", "aluminum": "Al", "aluminium": "Al", "silicon": "Si", "phosphorus": "P",
    "sulfur": "S", "sulphur": "S", "chlorine": "Cl", "argon": "Ar", "potassium": "K",
    "calcium": "Ca", "scandium": "Sc", "titanium": "Ti", "vanadium": "V", "chromium": "Cr",
    "manganese": "Mn", "iron": "Fe", "cobalt": "Co", "nickel": "Ni", "copper": "Cu", "zinc": "Zn",
    "gallium": "Ga", "germanium": "Ge", "arsenic": "As", "selenium": "Se", "bromine": "Br",
    "rubidium": "Rb", "strontium": "Sr", "yttrium": "Y", "zirconium": "Zr", "niobium": "Nb",
    "molybdenum": "Mo", "ruthenium": "Ru", "rhodium": "Rh", "palladium": "Pd", "silver": "Ag",
    "cadmium": "Cd", "indium": "In", "tin": "Sn", "antimony": "Sb", "tellurium": "Te",
    "iodine": "I", "cesium": "Cs", "caesium": "Cs", "barium": "Ba", "lanthanum": "La",
    "cerium": "Ce", "neodymium": "Nd", "samarium": "Sm", "europium": "Eu", "gadolinium": "Gd",
    "terbium": "Tb", "dysprosium": "Dy", "erbium": "Er", "ytterbium": "Yb", "lutetium": "Lu",
    "hafnium": "Hf", "tantalum": "Ta", "tungsten": "W", "rhenium": "Re", "osmium": "Os",
    "iridium": "Ir", "platinum": "Pt", "gold": "Au", "mercury": "Hg", "thallium": "Tl",
    "lead": "Pb", "bismuth": "Bi", "thorium": "Th", "uranium": "U",
}
_KNOWN = {formula.lower(): formula for formula in _COMPOUNDS.values() if len(formula) > 1} | {
    formula.lower(): formula for formula in ("Sc2C", "Ti2C", "Ti3C2", "V2C", "Nb2C", "Mo2C", "CO2", "Fe2O3")
}
_DIGITS = {name: str(number) for number, name in enumerate(
    "zero one two three four five six seven eight nine".split())}
_COMPOUND_END = (r"\s+(?!(?:substrate|plate|side|inside|wide|site|create|calculate|generate|separate)s?\b)"
                 r"\w*(?:ide|ate|ite)s?\b")
# Words of a sentence and names of files that are also a row of element symbols.
_START = {"I", "In", "As", "He", "No", "At", "Be", "Am"}
_NOT_FORMULAS = {"CIF", "SOC", "OK", "PBS"}
# English words that are also formulas: say "gallium phosphide" or spell G A P.
_ENGLISH = {"tin", "gap", "inn", "alas"}
_PUNCTUATION = ".,;:?!\"'"
_NOT_HERE = r"molecular dynamics|phonons?|anneal\w*|melt\w*"
# Without this, "band structure of Si" would show database values as if they were the answer.
_CALCULATIONS = (r"band ?structures?|density of states|dos|optimi[sz](?:e|es|ing|ations?)|single-point|predict\w*|"
                 r"alignn(?:-ff)?|slakonet|diffractgpt")
_OTHER_WORK = r"microscop\w*|s?tem|hrtem|proteins?"
_ENTRY = re.compile(r"\bJ\s?VASP[\s_-]*(\d+)\b", re.IGNORECASE)
_ANY_SYMBOL = rf"(?:{'|'.join(sorted(_ELEMENTS, key=len, reverse=True))})"
_SYMBOL = rf"{_ANY_SYMBOL}(?![\w-])"
_LEFT_OUT = re.compile(
    r"\b(?i:without|excluding|except(?:\s+for)?|free\s+of|not|nor|no)\s+(?i:(?:any|with|contain(?:ing)?)\s+)*"
    rf"({_SYMBOL}(?:(?:\s*,)?(?:\s*\b(?i:and|or|nor|no|without))?\s+{_SYMBOL})*)"
    rf"|\b({_ANY_SYMBOL})[-\s]free\b")
_HARDNESS = r"hardness|hardest|harder|vickers|hard\s+(?:materials?|compounds?|crystals?|phases?)"
_NUMBER = r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?"


@dataclass(frozen=True)
class Command:
    tool: str
    text: str  # the command after names were replaced by formulas
    formulas: tuple[str, ...] = ()  # the crystal; for an interface, the film and the substrate
    planes: tuple[tuple[int, int, int], ...] = ()
    repeats: tuple[int, int, int] | None = None
    element: str | None = None  # atom to remove or replace
    replacement: str | None = None
    steps: tuple[Step, ...] = ()
    elements: tuple[str, ...] = ()
    excluded: tuple[str, ...] = ()  # elements that a search leaves out
    quantity: str | None = None  # one of PROPERTIES
    low: float | None = None
    high: float | None = None
    highest_first: bool = True
    value: float | None = None
    units: tuple[str, str] | None = None
    entry: str | None = None  # a JARVIS ID in the command, e.g. JVASP-1002

    @property
    def formula(self) -> str:
        return self.formulas[0]


def is_entry(name: str) -> bool:
    return re.fullmatch(r"JVASP-\d+", name) is not None


def read(text: str, spoken: bool = False, entry_formula: str = "") -> Command:
    """Find the tool, the formulas and the settings. Raises ValueError with an explanation.

    The formula of a JARVIS ID is only known to the database. Without `entry_formula`, the ID stands
    in its place and the other settings are not read yet.
    """
    text = " ".join(text.split())
    if entries := list(dict.fromkeys(f"JVASP-{int(number)}" for number in _ENTRY.findall(text))):
        if len(entries) > 1:
            raise ValueError("Write only one JARVIS ID in a command, or enter several under \"Compare materials\".")
        if not entry_formula:
            tool = next((t for t, words in _WORDS if _has(words, _ENTRY.sub(" ", text))), DATABASE)
            return Command(tool, text, (entries[0],), entry=entries[0])
        # "In" at the start of a sentence would not be read as indium.
        text = _ENTRY.sub(lambda found: entry_formula if found.start() else f"crystal {entry_formula}", text)
        command = read(text, spoken)
        if command.tool == COMPARE:  # this entry, not the most stable one of its formula
            command = replace(command, formulas=tuple(
                entries[0] if f == entry_formula else f for f in command.formulas))
        return replace(command, entry=entries[0])
    if not text:
        raise ValueError("Write or say a command, for example: XRD of NaCl.")
    if units_wanted := _units(text):
        return units_wanted
    original = text = _names_to_formulas(text)  # keeps only names that are not clear
    if spoken:
        text = _spoken_formulas(_spoken_numbers(text))
    tool = next((t for t, words in _WORDS if _has(words, text)), DATABASE)
    if tool == UNITS:
        raise ValueError("Write a number and two units, for example: convert 5 eV to kJ/mol.")
    if tool == PAPERS:
        return Command(tool, _topic(text))
    if tool in (DATABASE, VIEW) and _has(_HARDNESS, text):
        instead = re.sub(r"\bhardness\b", "bulk modulus", text, flags=re.IGNORECASE)
        instead = re.sub(r"\bhardest\b", "stiffest", instead, flags=re.IGNORECASE)
        if _has(_HARDNESS, instead):
            instead = "highest bulk modulus with W and C"
        raise ValueError("The databases have no hardness. Bulk modulus is the closest property here, but a stiff "
                         f"material is not always hard. You can write: {instead}")
    if tool != INPUTS:  # input files for these calculations are possible
        _check_calculation(text)
    compounds = _different([f for f in _formulas(text) if len(_elements([f])) > 1])
    if tool in (DATABASE, VIEW) and len(compounds) < 2 and (wanted := _search(text)):
        if _repeats(text)[1]:
            raise ValueError("Find the material first. Then use its formula, for example: 2x2x1 supercell of GaN.")
        return wanted
    if tool in (DATABASE, VIEW, HULL) and (excluded := excluded_in(text)):
        raise ValueError(f"Only a search can leave out {', '.join(excluded)}, for example: "
                         f"materials with Si without {' or '.join(excluded)}.")
    if tool in CRYSTAL_TOOLS:
        check_possible(text)
    text = re.sub(r"(\d)\s*K\b(?!\s*-?\s*dop)", r"\1 kelvin", text)  # a temperature, not potassium
    if tool in CRYSTAL_TOOLS and tool not in (MATCH, INTERFACE):
        text, number = _dopants(text), steps.count(text)
        # With one step, the other parts are still read, so that nothing is left out without a word.
        if number and len(steps.split(text)) > 1 or number > 1:
            command = _steps(text, original, spoken)
            if len(command.steps) > 1:
                return command
    elif len(steps.split(text)) > 1 and _has("then", text):
        raise ValueError(f"\"{tool}\" cannot be combined with other steps. Write it as a command of its own.")

    planes = ()
    if tool in (SURFACE, INTERFACE):
        text, planes = _planes(text, 1 if tool == SURFACE else 2)
    else:
        text = re.sub(r"\(\s*-?\d[ ,]*-?\d[ ,]*-?\d\s*\)", " ", text)
    text, repeats = _repeats(text)
    formulas = _formulas(text, hyphens=tool in (HULL, INTERFACE))
    if not formulas and not spoken:
        text = _spoken_formulas(text)  # e.g. "nacl"
        formulas = _formulas(text)
    if not formulas:
        _no_formula(original)

    if tool == HULL:
        elements = _elements(formulas)
        if len(elements) not in (2, 3):
            raise ValueError("A phase diagram needs two or three elements, for example: phase diagram of Ni and Al.")
        return Command(tool, text, elements=elements)
    if tool == INTERFACE:
        if len(formulas) < 2:
            raise ValueError("An interface needs two crystals, for example: interface of GaN and AlN.")
        if len(_different(formulas)) > 2:
            raise ValueError(f"An interface has two crystals, but the command names {_listed(_different(formulas))}.")
        return Command(tool, text, tuple(formulas[:2]), planes[:2])
    element = replacement = None
    if tool != INTERFACE:
        _unclear_name(original)  # else the crystal of "O vacancy in iron oxide" would be oxygen
    if tool == DEFECT:
        element, replacement, formulas = _defect(text, formulas)
    elif tool == DATABASE:
        # In "O in TiO2", O is not a crystal of its own.
        inside = re.findall(r"\b([A-Z][a-z]?)\s+in\s+(?=[A-Z])", text)
        crystals = _different([f for f in formulas if f not in inside]) or formulas[-1:]
        quantity = _quantity(text)
        if len(crystals) > MAX_COMPARED:
            raise ValueError(f"At most {MAX_COMPARED} materials can be compared in one command.")
        if len(crystals) > 1 or quantity in _NOT_IN_DATABASE_TOOL:
            return Command(COMPARE, text, tuple(crystals), quantity=quantity or BAND_GAP)
    else:
        parts = _elements(formulas[-1:])
        crystals = _different([f for f in formulas if f not in parts or f == formulas[-1]])
        if len(crystals) > 1:
            raise ValueError(f"\"{tool}\" works on one crystal, but the command names {_listed(crystals)}. "
                             "Write one command for each.")
    # The last formula is the crystal, as in "oxygen vacancy in TiO2".
    return Command(tool, text, (formulas[-1],), planes[:1], repeats, element, replacement)


def check_possible(text: str) -> None:
    """Refuse work that needs other programs, instead of showing something else. Papers about it are fine."""
    other = re.search(rf"\b(?:{_NOT_HERE})\b", text, re.IGNORECASE)
    if other and not _has(r"papers?|articles?|literature|publi\w+", text):
        raise ValueError(f"This page cannot do \"{other[0]}\". See the examples for what it can do.")


def _check_calculation(text: str) -> None:
    if other := re.search(rf"\b(?:{_CALCULATIONS})(?!\w)", text, re.IGNORECASE):
        raise ValueError(f"This page cannot do \"{other[0]}\". It calculates no energies or electrons and predicts "
                         "nothing. It can prepare the files for your own calculation, for example: VASP inputs for Si.")
    if other := re.search(rf"\b(?:{_OTHER_WORK})\b", text, re.IGNORECASE):
        raise ValueError(f"This page cannot do \"{other[0]}\". See the examples for what it can do.")


def excluded_in(text: str) -> tuple[str, ...]:
    """Return the elements after "without" or "no", e.g. O in "materials with Si and no O"."""
    text = _names_to_formulas(text)
    return tuple(dict.fromkeys(e for found in _LEFT_OUT.finditer(text) for e in _elements(
        _formulas("of " + (found[1] or found[2])))))


def _different(formulas: list[str]) -> list[str]:
    """Leave out repeated crystals; NGa is the same as GaN."""
    return list({reduced_formula(f): f for f in reversed(formulas)}.values())[::-1]


def _listed(names: list[str]) -> str:
    return f"{', '.join(names[:-1])} and {names[-1]}"


def _quantity(text: str) -> str | None:
    return next((name for name, words in _PROPERTIES if _has(words, text)), None)


def _no_formula(original: str) -> None:
    _unclear_name(original)
    raise ValueError("No formula was found. Write it with capital letters, for example: XRD of NaCl.")


def _unclear_name(original: str) -> None:
    if name := re.search(rf"\b(?:{'|'.join(_NAMES)}){_COMPOUND_END}", original, re.IGNORECASE):
        raise ValueError(f"\"{name[0]}\" is not in the app's list of names, or it can be more than one "
                         "compound. Write its formula, for example Fe2O3.")


def _steps(text: str, original: str, spoken: bool) -> Command:
    """Read e.g. "GaN, 2x2x1 supercell, remove one Ga, then XRD"."""
    parts = steps.split(text)
    _unclear_name(original)
    if not spoken and all(f in _ELEMENTS for part in parts for f in formulas_in(part)):
        parts = [_spoken_formulas(part) for part in parts]
    found = [f for part in parts for f in formulas_in(part)]
    if not found:
        _no_formula(original)
    compounds = list(dict.fromkeys(f for f in found if len(_elements([f])) > 1))
    if len(compounds) > 1:
        raise ValueError(f"Steps work on one crystal, but the command names {' and '.join(compounds)}.")
    if compounds:
        crystal = compounds[0]
    else:
        crystal = _element_crystal(parts)
    return Command(STEPS, text, (crystal,), steps=steps.read(", ".join(parts), crystal, steps.ordered(text)))


def _element_crystal(parts: list[str]) -> str:
    """Find a crystal of one element. In "remove O, then XRD" there is none."""
    changes = f"{steps.VACANCY}|{steps.EXCHANGE}"
    for part in parts:
        if (found := formulas_in(part)) and not steps.has(changes, part):
            return found[0]
    first = next(part for part in parts if formulas_in(part))
    if steps.has(steps.EXCHANGE, first):  # e.g. "P-doped Si"
        return _defect(first, formulas_in(first))[2][0]
    if named := re.search(r"\b(?:in|from|of)\s+([A-Z][a-z]?)\b", first):
        return named[1]
    raise ValueError("Name the crystal first, for example: TiO2, remove O, then XRD.")


def read_steps(text: str, crystal: str) -> tuple[steps.Step, ...]:
    """Read steps for a crystal that is already chosen."""
    return steps.read(_dopants(_names_to_formulas(" ".join(text.split()))), crystal)


def known_words(text: str) -> list[str]:
    """Return the numbers and formulas of a text. With them, one can see what a plan added to a request."""
    text = _names_to_formulas(" ".join(text.split()))
    text = re.sub(r"\(\s*(-?\d)[ ,]+(-?\d)[ ,]+(-?\d)\s*\)", r"\1\2\3", text)  # (1 1 0) is 110
    numbers = re.findall(r"(?<![A-Za-z\d.])\d+(?:\s*x\s*\d+)*(?:\.\d+)?", text)
    return [number.replace(" ", "") for number in numbers] + _formulas(text, hyphens=True)


def formulas_in(part: str) -> list[str]:
    # Repeats and planes are taken out, and a word is added, because each part is not a new sentence.
    return _formulas(re.sub(r"[(\[][\d ,-]+[)\]]", " ", part))


def planes_in(part: str) -> tuple[tuple[int, int, int], ...]:
    return _planes(part, 1)[1]


def defect_in(part: str, crystal: str) -> tuple[str | None, str | None]:
    """Return the atom to change and its replacement for one step."""
    # An earlier step can have added an atom that the crystal did not have.
    formulas = formulas_in(part)
    if crystal not in formulas:
        part, formulas = f"{part} in {crystal}", [*formulas, crystal]
    element, new, _ = _defect(part, formulas)
    if element is None:
        before = re.split(r"\b(?:with|by)\b", part, maxsplit=1, flags=re.IGNORECASE)[0] if new else part
        named = [f for f in formulas_in(before) if f in _ELEMENTS and f != new]
        element = named[-1] if named else None
    return element, new


def _dopants(text: str) -> str:
    """Write "N-doped" as "insert N doped": it names an atom, and "In" is not the start of a sentence."""
    return re.sub(r"(?<!insert )\b([A-Z][a-z]?)(?:[-–]|\s+)(?=dop)", r"insert \1 ", text)


def _has(words: str, text: str) -> bool:
    return re.search(rf"\b(?:{words})\b", text, re.IGNORECASE) is not None


def _names_to_formulas(text: str) -> str:
    text = text.replace("sulphide", "sulfide")
    for name in sorted(_COMPOUNDS, key=len, reverse=True):
        text = re.sub(rf"\b{name}\b", _COMPOUNDS[name], text, flags=re.IGNORECASE)
    # "Iron" in "iron oxide" is not the element.
    # "TiN" is a formula, but "tin", "Tin" and "TIN" are the element.
    return re.sub(rf"\b(?!(?-i:TiN)\b)({'|'.join(_NAMES)})\b(?!{_COMPOUND_END})",
                  lambda found: _NAMES[found[0].lower()], text, flags=re.IGNORECASE)


def _spoken_numbers(text: str) -> str:
    text = re.sub(rf"\b({'|'.join(_DIGITS)})\b", lambda found: _DIGITS[found[0].lower()], text,
                  flags=re.IGNORECASE)
    return re.sub(r"\b(?:minus|bar)\s+(?=\d)", "-", text, flags=re.IGNORECASE)


def _spoken_formulas(text: str) -> str:
    """Write formulas as they are written: "n a c l", "NACL" and "nacl" become NaCl."""
    words, result = text.split(), []
    while words:
        for size in range(min(6, len(words)), 0, -1):
            parts = [word.strip(_PUNCTUATION) for word in words[:size]]
            if size > 1 and any(len(part) > 2 for part in parts):
                continue
            known = _KNOWN.get("".join(parts).lower())
            if known and not (size == 1 and parts[0].lower() in _ENGLISH):
                result.append(known if parts[0] != known else words[0])
                words = words[size:]
                break
        else:
            result.append(_lower_case(words.pop(0)))
    return " ".join(result)


def _lower_case(word: str) -> str:
    """Give e.g. sc2n capital letters, taking two-letter symbols first; other words stay."""
    bare = word.strip(_PUNCTUATION)
    if not re.fullmatch(r"[a-z]+\d[a-z0-9]*", bare):
        return word
    symbols = sorted((e.lower() for e in _ELEMENTS), key=len, reverse=True)
    parts = re.findall(rf"({'|'.join(symbols)})(\d*)", bare)
    if "".join(a + b for a, b in parts) != bare:
        return word
    return "".join(a.capitalize() + b for a, b in parts)


def _formulas(text: str, hyphens: bool = False) -> list[str]:
    found = []
    for place, word in enumerate(re.split(r"[\s/,–-]+" if hyphens else r"[\s/,]+", text)):
        word = word.strip(_PUNCTUATION)
        if word in _NOT_FORMULAS or place == 0 and word in _START:
            continue
        try:
            reduced_formula(word)
        except ValueError:
            continue
        found.append(word)
    return found


def _elements(formulas: list[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(e for f in formulas for e in re.findall(r"[A-Z][a-z]?", f)))


def _planes(text: str, wanted: int) -> tuple[str, tuple]:
    """Take the planes out of the text, e.g. (1 1 0), 111 or the hexagonal (10-10).

    A plane that cannot be read is an error, because the page would use its usual plane instead.
    """
    text = re.sub("(\\d)[\u0304\u0305]", r"-\1", text).replace("\u2212", "-")  # a bar above a digit, a long minus
    planes = []

    def take(found: re.Match) -> str:
        planes.append(_plane(found[0]))
        return " "

    in_brackets = r"[(\[{][\d ,-]*\d[\d ,-]*[)\]}]"
    # Without brackets: all digits together or all apart, so that "111 5 layers" stays clear.
    without = r"(?<![\w.)-])(?:-?\d(?:[ ,]+-?\d){2,3}|(?:-?\d){3,4})(?![\w.-])"
    text = re.sub(f"{in_brackets}|{without}", take, text)
    if len(planes) < wanted:
        rest = re.search(r"(?<![\w.)-])(?:-?\d+(?:[ ,-]+\d+)+|\d{5,})(?![\w.])", text)
        if rest:
            _plane(rest[0], certain=False)
    return text, tuple(planes)


def _plane(text: str, certain: bool = True) -> tuple[int, int, int]:
    """Read three indices, or the four of a hexagonal crystal, where the third is not needed."""
    parts = re.split(r"[ ,]+", text.strip("()[]{} ,"))
    digits = [int(digit) for digit in re.findall(r"-?\d", " ".join(parts))]
    # In "10 -1 0", the first number can be ten, or one and zero.
    unclear = not certain or len(parts) > 2 and any(re.search(r"\d\d", part) for part in parts)
    if unclear or len(digits) not in (3, 4):
        raise ValueError(f"The plane \"{text.strip()}\" is not clear. Write one digit for each index, "
                         "for example (1 1 0), or (1 0 -1 0) for a hexagonal crystal.")
    if len(digits) == 4 and digits[2] != -(digits[0] + digits[1]):
        raise ValueError(f"\"{text.strip()}\" is not a plane. With four indices, the first three must add up to zero, "
                         "for example (1 0 -1 0).")
    return digits[0], digits[1], digits[-1]


def _repeats(text: str) -> tuple[str, tuple[int, int, int] | None]:
    pattern = r"\b(\d{1,2})\s*(?:x|×|by)\s*(\d{1,2})\s*(?:x|×|by)\s*(\d{1,2})\b"
    found = re.search(pattern, text, re.IGNORECASE)
    if not found:
        return text, None
    repeats = tuple(min(10, max(1, int(number))) for number in found.groups())
    return text.replace(found[0], " "), repeats


def _defect(text: str, formulas: list[str]) -> tuple[str | None, str | None, list[str]]:
    """Return the atom to change, its replacement and the crystal."""
    exchange = r"dop\w+|replac\w+|substitut\w+"
    before, *after = re.split(r"\b(?:with|by)\b", text, maxsplit=1, flags=re.IGNORECASE)
    # In "dope Si with P", the crystal comes first.
    hosts = _formulas(before) if after and _has(exchange, before) else []
    compounds = [f for f in hosts or formulas if len(_elements([f])) > 1] or [
        f for f in formulas if len(_elements([f])) > 1]
    crystal = (compounds or hosts or formulas)[-1]
    inside = _elements([crystal])
    if _has(steps.VACANCY, text):
        return next((f for f in formulas if f != crystal and f in inside), None), None, [crystal]

    named = re.match(r"\s*(\S+)", after[0]) if hosts else None
    new = named[1].strip(_PUNCTUATION) if named else None
    others = [f for f in formulas if f != crystal and f in _ELEMENTS]
    if new not in _ELEMENTS:
        new = next((f for f in others if f not in inside), None)
    if new is None and _has(exchange, text) or named and len(_elements(_formulas(f"with {named[1]}"))) > 1:
        raise ValueError("Name the crystal and one element to put into it, for example: N-doped TiO2, "
                         "or replace O with N in TiO2.")
    return next((f for f in others if f in inside and f != new), None), new, [crystal]


def _search(text: str) -> Command | None:
    """Read e.g. "stiffest material with Si and O" or "materials with Ga, N and gap above 2"."""
    several = _has(r"materials|compounds|crystals|semiconductors|insulators", text)
    # "The most stable GaN" is a crystal: its entries are sorted by stability anyway.
    if not several and not _has("material|compound", text) and (
            named := re.search(r"\bmost stable\s+(?:(?:phase|structure|form|polymorph|entry)\s+(?:of|for)\s+)?(\S+)",
                               text, re.IGNORECASE)) and "," not in named[1].rstrip(_PUNCTUATION) and _formulas(
            f"of {named[1]}"):
        return None
    extreme = _has(f"{_HIGH}|{_LOW}", text)
    quantity = _quantity(text)
    if not (extreme and quantity or several):
        return None
    low = high = None
    if between := re.search(rf"between\s+({_NUMBER})\D*?\s+and\s+({_NUMBER})", text, re.IGNORECASE):
        low, high = sorted(float(number) for number in between.groups())
    if above := re.search(rf"(?:above|over|more than|greater than|larger than|at least|>)\s*({_NUMBER})",
                          text, re.IGNORECASE):
        low = float(above[1])
    if below := re.search(rf"(?:below|under|less than|smaller than|at most|<)\s*({_NUMBER})",
                          text, re.IGNORECASE):
        high = float(below[1])
    excluded = excluded_in(text)
    elements = _elements(_formulas(_LEFT_OUT.sub(" ", text), hyphens=True))
    if both := [e for e in elements if e in excluded]:
        raise ValueError(f"The command asks for materials with and without {', '.join(both)}.")
    if not elements:
        if quantity not in WITHOUT_ELEMENTS:
            raise ValueError(
                (f"No database here can search {quantity.split(' (')[0].lower()} in all its materials. " if quantity else "")
                + "Name at least one of the elements, for example: materials with W and C and bulk modulus above 200. "
                "Without elements you can search band gap, formation energy and hull distance.")
        if low is None and high is None:
            raise ValueError("Name the elements, or give a limit, for example: materials with band gap above 9.")
    return Command(FIND, text, elements=elements, excluded=excluded, quantity=quantity or BAND_GAP, low=low, high=high,
                   highest_first=not _has(_LOW, text))


def _topic(text: str) -> str:
    found = re.search(r"\b(?:papers?|articles?|literature|publications?)\b\s*(?:about|on|for|of|regarding|with)?\s*(.*)",
                      text, re.IGNORECASE)
    topic = found[1].strip(_PUNCTUATION + " ")
    if not topic:
        raise ValueError("Name a topic, for example: papers about Sc2C monolayers.")
    return topic


def _units(text: str) -> Command | None:
    found = re.search(rf"({_NUMBER})\s*(\S.*?)\s+(?:to|into|in)\s+(.+?)[?.!]*$", text)
    if not found:
        return None
    first, second = units.find(found[2]), units.find(found[3])
    if first is None or second is None:
        return None
    return Command(UNITS, text, value=float(found[1]), units=(first, second))
