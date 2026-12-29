"""Total energies with the settings that decide whether they can be combined."""

import math
import re
from dataclasses import dataclass, field
from functools import reduce
from pathlib import Path

from tools.findings import Finding, good, problem, warning
from tools.vasp_reader import read_outcar

EV_TO_KJ_MOL = 96.48533212
_VALUE = re.compile(r"^\s*(GGA|METAGGA|LHFCALC|AEXX|IVDW|LEXCH|LSORBIT|LVHAR|HFSCREEN|LUSE_VDW|LASPH"
                    r"|PREC|LDAUTYPE|NELECT)\s*=\s*(\S+)")
_NO_META = ("F", "FALSE", "--", "NONE")  # VASP versions write "no meta-GGA" differently
_NUMBERS = re.compile(r"[-+]?\d+\.\d+")
_GGA = {"PE": "PBE", "PS": "PBEsol", "RP": "RPBE", "91": "PW91", "CA": "LDA"}
_VDW = {"1": "D2", "10": "D2", "11": "D3", "12": "D3(BJ)", "20": "TS"}


@dataclass
class Total:
    """Energy of one calculation, or typed by the user (then `settings` is empty)."""

    name: str
    composition: dict[str, int]
    energy: float  # eV per cell, sigma -> 0
    settings: dict = field(default_factory=dict)  # same for all runs that are combined
    potentials: dict[str, str] = field(default_factory=dict)  # element -> POTCAR name
    hubbard: dict[str, float] = field(default_factory=dict)  # element -> U in eV
    lattice: list[list[float]] | None = None  # angstrom, last step
    spin: bool | None = None
    grid: tuple[int, int, int] | None = None
    kpoints: int | None = None  # irreducible
    max_force: float | None = None  # eV/angstrom
    problems: list[str] = field(default_factory=list)
    ionic_steps: int | None = None  # largest number allowed (NSW); 0 means fixed atoms
    # Further settings; a value that is not in the files is left out
    strict: dict[str, str] = field(default_factory=dict)  # must be the same
    precision: dict[str, str] = field(default_factory=dict)  # matter for small differences
    shells: dict[str, str] = field(default_factory=dict)  # element with U -> its l and J

    @property
    def atoms(self) -> int:
        return sum(self.composition.values())

    @property
    def units(self) -> int:
        """Formula units in the cell."""
        return reduce(math.gcd, self.composition.values())

    @property
    def formula(self) -> str:
        return "".join(
            f"{element}{count // self.units if count > self.units else ''}"
            for element, count in self.composition.items()
        )

    @property
    def area(self) -> float | None:
        """Area of the a-b plane in square angstrom."""
        if self.lattice is None:
            return None
        a, b, _ = self.lattice
        return math.hypot(
            a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]
        )


def _base(settings: dict) -> str | None:
    """Usual name of the functional. "GGA = PE" and a PBE potential without GGA are the same."""
    gga, _, exchange = settings["functional"].removeprefix("GGA ").partition(", LEXCH ")
    return _GGA.get(gga.upper()) or (
        {"8": "PBE", "2": "LDA"}.get(exchange) if gga in ("--", "?") else None
    )


def method_name(run: Total) -> str:
    """Describe the method in the usual words, e.g. PBE + U (Sc: 3 eV) + D3, 520 eV."""
    settings = run.settings
    base = _base(settings) or settings["functional"]
    if settings["meta-GGA"] != "F":
        base = settings["meta-GGA"]
    if settings["hybrid"] != "no":
        base = f"hybrid functional ({base}, AEXX {settings['hybrid']})"
    parts = [base]
    if hubbard := [f"{element}: {u:g} eV" for element, u in run.hubbard.items() if u]:
        parts.append(f"U ({', '.join(hubbard)})")
    if (vdw := settings["van der Waals (IVDW)"]) != "0":
        parts.append(_VDW.get(vdw, f"IVDW {vdw}"))
    if settings["spin-orbit coupling"].strip(".").upper().startswith("T"):
        parts.append("SOC")
    cutoff = settings["ENCUT (eV)"]
    return " + ".join(parts) + (f", {cutoff:g} eV" if cutoff else "")


def read_total(folder: Path, name: str | None = None) -> Total:
    """Read the last energy in OUTCAR together with its settings."""
    path = folder / "OUTCAR"
    if not path.is_file():
        raise ValueError(f"{folder.name}: OUTCAR is needed.")
    run = read_outcar(path)
    names, titles, counts, hubbard = [], [], [], []
    shells, exchange, valence = [], [], []  # l and J for U, and electrons of each element
    found: dict[str, str] = {}
    lattice, kpoints = None, None
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if "VRHFIN =" in line:
                names.append(line.split("=")[1].split(":")[0].strip())
            elif line.lstrip().startswith("TITEL"):
                titles.append(" ".join(line.split("=")[1].split()))
            elif "ions per type =" in line and not counts:
                counts = [int(word) for word in line.split("=")[1].split()]
            elif "LDAUU =" in line:
                hubbard = [float(word) for word in line.split("=")[1].split()]
            elif "LDAUL =" in line:
                shells = line.split("=")[1].split()
            elif "LDAUJ =" in line:
                exchange = [float(word) for word in line.split("=")[1].split()]
            elif "ZVAL   =" in line and "POMASS" in line:
                valence.append(float(_NUMBERS.findall(line.split("ZVAL")[1])[0]))
            elif "NKPTS =" in line and kpoints is None:
                kpoints = int(line.split("NKPTS =")[1].split()[0])
            elif "direct lattice vectors" in line:
                rows = [[float(x) for x in _NUMBERS.findall(next(lines, ""))[:3]] for _ in "abc"]
                lattice = rows if all(len(row) == 3 for row in rows) else lattice
            elif match := _VALUE.match(line):
                # The first LEXCH lines belong to the potentials; the last is the one used.
                found[match[1]] = match[2]
    # Some versions do not repeat all of these in OUTCAR.
    if (incar := folder / "INCAR").is_file():
        text = incar.read_text(encoding="utf-8", errors="replace")
        for tag in ("IVDW", "HFSCREEN", "LUSE_VDW"):
            if tag not in found and (
                match := re.search(rf"^[^#!\n]*\b{tag}\s*=\s*([\w.+-]+)", text, re.M | re.I)
            ):
                found[tag] = match[1]
        found.setdefault("LUSE_VDW", "F")
    if run.energy is None:
        raise ValueError(f"{folder.name}: OUTCAR has no total energy.")
    if not names or len(names) != len(counts):
        raise ValueError(f"{folder.name}: the elements in OUTCAR could not be read.")
    composition: dict[str, int] = {}
    for element, count in zip(names, counts, strict=True):
        composition[element] = composition.get(element, 0) + count
    problems = []
    if run.finished is False:
        problems.append("did not finish")
    if run.electronic_converged is False:
        problems.append("electronic loop did not converge")
    if run.ionic_converged is False:
        problems.append("relaxation did not converge")
    meta = found.get("METAGGA", "F")
    hybrid = found.get("LHFCALC", "F").strip(".").upper().startswith("T")
    strict = {}
    if hybrid and "HFSCREEN" in found:
        strict["HFSCREEN"] = f"{_number(found['HFSCREEN']):g}"
    if "LUSE_VDW" in found:
        strict["LUSE_VDW"] = _flag(found["LUSE_VDW"])
    if "NELECT" in found and len(valence) == len(counts):
        neutral = sum(z * n for z, n in zip(valence, counts, strict=True))
        strict["charge of the cell"] = f"{neutral - _number(found['NELECT']) + 0.0:.2f}"
    precision = {tag: f"{value:g}" for tag in ("ISMEAR", "SIGMA")
                 if (value := run.parameters.get(tag)) is not None}
    if "LASPH" in found:
        precision["LASPH"] = _flag(found["LASPH"])
    if "PREC" in found:
        precision["PREC"] = found["PREC"][:6].lower()
    kind = found.get("LDAUTYPE", "2")
    return Total(
        name or folder.name,
        composition,
        run.energy,
        {
            "ENCUT (eV)": run.parameters.get("ENCUT"),
            "functional": f"GGA {found.get('GGA', '?')}, LEXCH {found.get('LEXCH', '?')}",
            "meta-GGA": "F" if meta.strip(".").upper() in _NO_META else meta,
            "hybrid": found.get("AEXX", "yes") if hybrid else "no",
            "van der Waals (IVDW)": found.get("IVDW", "0"),
            "spin-orbit coupling": found.get("LSORBIT", "F"),
        },
        dict(zip(names, titles, strict=False)),
        {n: u for n, u in zip(names, hubbard, strict=False)},
        lattice,
        run.parameters.get("ISPIN") == 2,
        _grid(folder),
        kpoints,
        run.max_force,
        problems,
        None if (steps := run.parameters.get("NSW")) is None else int(steps),
        strict,
        precision,
        {n: f"l = {l}, J = {j:g} eV, LDAUTYPE = {kind}"
         for n, u, l, j in zip(names, hubbard, shells, exchange, strict=False) if u},
    )


def _flag(value: str) -> str:
    return "yes" if value.strip(".").upper().startswith("T") else "no"


def _number(value: str) -> float:
    try:
        return float(value)
    except ValueError:
        return math.nan


def _grid(folder: Path) -> tuple[int, int, int] | None:
    """Read the k-point grid from KPOINTS or the start of vasprun.xml."""
    if (path := folder / "KPOINTS").is_file():
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        if len(lines) >= 4 and lines[1].split()[:1] == ["0"] and lines[2].strip()[:1] in "GgMm":
            words = lines[3].split()[:3]
            if len(words) == 3 and all(word.isdigit() for word in words):
                return tuple(map(int, words))
    if (path := folder / "vasprun.xml").is_file():
        with path.open(encoding="utf-8", errors="replace") as file:
            head = file.read(200_000)
        if match := re.search(r'name="divisions">\s*(\d+)\s+(\d+)\s+(\d+)', head):
            return tuple(int(value) for value in match.groups())
    return None


def typed_totals(text: str) -> list[Total]:
    """Read lines such as "Sc4N3 -65.123": the atoms in the cell and the energy in eV."""
    from pymatgen.core import Composition

    totals = []
    for line in text.strip().splitlines():
        words = line.split()
        if not words:
            continue
        try:
            formula, energy = words
            amounts = Composition(formula).get_el_amt_dict()
            value = float(energy)
        except (ValueError, KeyError) as error:
            raise ValueError(f'"{line.strip()}": write the atoms in the cell and the total energy, '
                             "e.g. Sc4N3 -65.123") from error
        if not amounts or not math.isfinite(value) or any(
            n < 1 or n != int(n) for n in amounts.values()
        ):
            raise ValueError(f'"{line.strip()}": numbers of atoms must be whole numbers.')
        totals.append(Total(formula, {e: int(n) for e, n in amounts.items()}, value))
    if len({total.name for total in totals}) < len(totals):
        raise ValueError("Each formula may appear only once.")
    return totals


def compare_settings(runs: list[Total], skip: tuple[str, ...] = ()) -> list[Finding]:
    """Energies can only be subtracted if they were calculated in the same way."""
    found: list[Finding] = []
    known = [run for run in runs if run.settings]
    for tag in known[0].settings if known else ():
        values = {
            str((tag == "functional" and _base(run.settings)) or run.settings.get(tag)): run.name
            for run in reversed(known)
        }
        if tag not in skip and len(values) > 1:
            listed = "; ".join(f"{name}: {value}" for value, name in values.items())
            found.append(problem(f"{tag} differs ({listed}). These energies must not be combined."))
    for tag, listed in _differences(known, "strict"):
        found.append(problem(f"{tag} differs ({listed}). These energies must not be combined."))
    for label, attribute in (("POTCAR", "potentials"), ("U", "hubbard"), ("The U term", "shells")):
        seen: dict[str, tuple] = {}
        for run in known:
            for element in run.composition:
                value = getattr(run, attribute).get(element, 0.0 if label == "U" else None)
                if value is None:
                    continue
                first = seen.setdefault(element, (value, run.name))
                if first[0] != value:
                    found.append(problem(f"{label} of {element} differs ({first[1]}: {first[0]}; "
                                         f"{run.name}: {value}). These energies must not be "
                                         "combined."))
    for run in known:
        if run.problems:
            found.append(problem(f"{run.name}: {', '.join(run.problems)}."))
    if len(known) < len(runs):
        found.append(warning("Typed energies cannot be checked. Use the same ENCUT, functional, "
                             "POTCAR files and U values for all of them."))
    elif not found:
        found.append(good("ENCUT, functional, POTCAR files and U values are the same in all runs."))
    for tag, listed in _differences(known, "precision"):
        if tag not in skip:
            found.append(warning(f"{tag} differs ({listed}). Small energy differences are then not "
                                 "reliable. An isolated atom may need its own smearing."))
    return found


def _differences(runs: list[Total], attribute: str) -> list[tuple[str, str]]:
    """Return tag and a list of its values for tags that differ. Unknown values are not compared."""
    found = []
    for tag in dict.fromkeys(tag for run in runs for tag in getattr(run, attribute)):
        values = {getattr(run, attribute)[tag]: run.name for run in reversed(runs)
                  if tag in getattr(run, attribute)}
        if len(values) > 1:
            found.append((tag, "; ".join(f"{name}: {value}" for value, name in values.items())))
    return found


def facts(run: Total) -> dict:
    """The parts of a calculation that matter to a reader, for results files."""
    return {
        "name": run.name, "atoms_in_cell": run.composition, "energy_eV_per_cell": run.energy,
        "source": "OUTCAR" if run.settings else "typed by user", "settings": run.settings,
        "potentials": run.potentials, "U_eV": run.hubbard,
        "U_term": run.shells, "further_settings": {**run.strict, **run.precision},
        "k_point_grid": run.grid,
        "problems": run.problems,
    }
