"""Read a typed or spoken command such as "surface of copper one one one". No AI is used."""

import re
from dataclasses import dataclass

from tools import units
from tools.materials_database import _ELEMENTS, reduced_formula

DATABASE = "Database values"
VIEW = "3D view and supercell"
XRD = "X-ray diffraction"
MATCH = "Match a measured XRD"
RDF = "Atomic distances (RDF)"
DEFECT = "Vacancy or substitution"
SURFACE = "Surface slab"
INTERFACE = "Interface of two crystals"
INPUTS = "VASP inputs"
FIND = "Find materials"
HULL = "Phase diagram"
PAPERS = "Papers"
UNITS = "Convert units"
CRYSTAL_TOOLS = (DATABASE, VIEW, XRD, MATCH, RDF, DEFECT, SURFACE, INTERFACE, INPUTS)
FREE_TOOLS = (FIND, HULL, PAPERS, UNITS)  # these need no crystal
TOOLS = CRYSTAL_TOOLS + FREE_TOOLS

# The first tool with a matching word is chosen, so "inputs for a vacancy" builds the vacancy.
_WORDS = (
    (PAPERS, r"papers?|articles?|literature|publications?"),
    (UNITS, r"convert|conversion"),
    (HULL, r"phase diagrams?|convex hull"),
    (MATCH, r"match\w*|identify|measured"),
    (INTERFACE, r"interfaces?|heterostructures?|heterojunctions?"),
    (XRD, r"xrd|x-?\s?rays?|diffraction|diffractogram"),
    (RDF, r"rdf|radial|distances?|neighbou?rs?"),
    (DEFECT, r"vacanc(?:y|ies)|defects?|dop(?:e|ed|ing|ants?)|substitut\w*|replac\w*"),
    (SURFACE, r"surfaces?|slabs?|facets?"),
    (INPUTS, r"inputs?|incar|kpoints|poscar|vasp|relax\w*"),
    (VIEW, r"3-?\s?d|view|supercells?|draw"),
)

BAND_GAP, BULK, SHEAR = "Band gap (eV)", "Bulk modulus (GPa)", "Shear modulus (GPa)"
DENSITY, MOMENT = "Density (g/cm³)", "Magnetic moment (μB per cell)"
FORMATION, ABOVE_HULL = "Formation energy (eV/atom)", "Hull distance (eV/atom)"
EXFOLIATION, CRITICAL = "Exfoliation energy (meV/atom)", "Superconducting Tc (K)"
_PROPERTIES = (
    (BULK, r"bulk modul\w+|stiff\w*|soft\w*"),
    (SHEAR, r"shear"),
    (DENSITY, r"density|densest|heaviest|lightest"),
    (MOMENT, r"magnet\w*|moments?"),
    (FORMATION, r"formation"),
    (EXFOLIATION, r"exfoliat\w*"),
    (CRITICAL, r"superconduct\w*|critical temperature|tc"),
    (ABOVE_HULL, r"(?:most|least) stable|stability|hull"),
    (BAND_GAP, r"band ?gaps?|gaps?|insulators?|semiconductors?"),
)
PROPERTIES = tuple(name for name, _ in _PROPERTIES)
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
_COMPOUND_END = r"\s+(?:\w*(?:ide|ate|ite)s?)\b"
# Words of a sentence and names of files that are also a row of element symbols.
_START = {"I", "In", "As", "He", "No", "At", "Be", "Am"}
_NOT_FORMULAS = {"CIF", "SOC", "OK", "PBS"}
# English words that are also formulas: say "gallium phosphide" or spell G A P.
_ENGLISH = {"tin", "gap", "inn", "alas"}
_PUNCTUATION = ".,;:?!\"'"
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
    elements: tuple[str, ...] = ()
    quantity: str | None = None  # one of PROPERTIES
    low: float | None = None
    high: float | None = None
    highest_first: bool = True
    value: float | None = None
    units: tuple[str, str] | None = None

    @property
    def formula(self) -> str:
        return self.formulas[0]


def read(text: str, spoken: bool = False) -> Command:
    """Find the tool, the formulas and the settings. Raises ValueError with an explanation."""
    text = " ".join(text.split())
    if not text:
        raise ValueError("Write or say a command, for example: XRD of NaCl.")
    if units_wanted := _units(text):
        return units_wanted
    original, text = text, _names_to_formulas(text)
    if spoken:
        text = _spoken_formulas(_spoken_numbers(text))
    tool = next((t for t, words in _WORDS if _has(words, text)), DATABASE)
    if tool == UNITS:
        raise ValueError("Write a number and two units, for example: convert 5 eV to kJ/mol.")
    if tool == PAPERS:
        return Command(tool, _topic(text))
    if tool in (DATABASE, VIEW) and (wanted := _search(text)):
        return wanted

    planes = ()
    if tool in (SURFACE, INTERFACE):
        text, planes = _planes(text, 1 if tool == SURFACE else 2)
    else:
        text = re.sub(r"\(\s*-?\d[ ,]*-?\d[ ,]*-?\d\s*\)", " ", text)
    text, repeats = _repeats(text)
    if tool == DEFECT:
        # "N-doped" names an atom. The added word keeps "In doped" from being read as the start of a sentence.
        text = re.sub(r"\b([A-Z][a-z]?)(?:[-–]|\s+)(?=dop)", r"insert \1 ", text)
    formulas = _formulas(text, hyphens=tool in (HULL, INTERFACE))
    if not formulas and not spoken:
        text = _spoken_formulas(text)  # e.g. "nacl"
        formulas = _formulas(text)
    if not formulas:
        if name := re.search(rf"\b(?:{'|'.join(_NAMES)}){_COMPOUND_END}", original, re.IGNORECASE):
            raise ValueError(f"\"{name[0]}\" is not in the app's list of names, or it can be more than one "
                             "compound. Write its formula, for example Fe2O3.")
        raise ValueError("No formula was found. Write it with capital letters, for example: XRD of NaCl.")

    if tool == HULL:
        elements = _elements(formulas)
        if len(elements) != 2:
            raise ValueError("A phase diagram needs two elements, for example: phase diagram of Ni and Al.")
        return Command(tool, text, elements=elements)
    if tool == INTERFACE:
        if len(formulas) < 2:
            raise ValueError("An interface needs two crystals, for example: interface of GaN and AlN.")
        return Command(tool, text, tuple(formulas[:2]), planes[:2])
    element = replacement = None
    if tool == DEFECT:
        element, replacement, formulas = _defect(text, formulas)
    # The last formula is the crystal, as in "oxygen vacancy in TiO2".
    return Command(tool, text, (formulas[-1],), planes[:1], repeats, element, replacement)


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
    if _has(r"vacanc(?:y|ies)", text):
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
    extreme = _has(f"{_HIGH}|{_LOW}", text)
    quantity = next((name for name, words in _PROPERTIES if _has(words, text)), None)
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
    elements = _elements(_formulas(text, hyphens=True))
    if not elements:
        raise ValueError("Name the elements, for example: materials with Ga and N and band gap above 2.")
    return Command(FIND, text, elements=elements, quantity=quantity or BAND_GAP, low=low, high=high,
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
