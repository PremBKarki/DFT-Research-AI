"""Find materials by elements and property (JARVIS-DFT), and binary phase diagrams (Materials Project)."""

import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from tools import commands
from tools.materials_database import _ELEMENTS, _JARVIS_MISSING, _SOURCES
from tools.web import ServiceError, fetch_json

PAGES = 10  # JARVIS sends 20 entries at a time
_PAGE_SIZE = 20
_FIELDS = {
    commands.BAND_GAP: "optb88vdw_bandgap", commands.BULK: "bulk_modulus_kv",
    commands.SHEAR: "shear_modulus_gv", commands.DENSITY: "density",
    commands.MOMENT: "magmom_oszicar", commands.FORMATION: "formation_energy_peratom",
    commands.ABOVE_HULL: "ehull", commands.EXFOLIATION: "exfoliation_energy",
    commands.CRITICAL: "Tc_supercon",
}
METHODS = {"gga_gga+u_r2scan": "GGA / GGA+U / r2SCAN mixed", "gga_gga+u": "GGA / GGA+U", "r2scan": "r2SCAN"}


@dataclass(frozen=True)
class Found:
    formula: str
    entry: str
    url: str
    kind: str | None
    space_group: str | None
    value: float
    hull_distance: float | None  # eV/atom


@dataclass(frozen=True)
class FindResult:
    materials: list[Found]
    read: int  # entries that were read
    total: int | None  # entries with these elements in the database, if it says so
    without_value: int


@dataclass(frozen=True)
class Phase:
    formula: str
    entry: str
    url: str
    fraction: float  # of the second element
    formation_energy: float  # eV/atom
    hull_distance: float  # eV/atom


def check_elements(elements: tuple[str, ...]) -> None:
    if not elements:
        raise ValueError("Enter at least one element.")
    if unknown := [element for element in elements if element not in _ELEMENTS]:
        raise ValueError(f"{', '.join(unknown)}: not a chemical element.")


def _filter(elements: tuple[str, ...], only: bool) -> str:
    names = ",".join(f'"{element}"' for element in elements)
    return f"elements HAS ALL {names}" + (f" AND nelements={len(elements)}" if only else "")


def find(elements: tuple[str, ...], quantity: str, low: float | None = None, high: float | None = None,
         highest_first: bool = True, only: bool = False) -> FindResult:
    """Read entries with all these elements and filter them here.

    The filter for values is not sent, because the database ignores it without saying so.
    """
    check_elements(elements)

    def page(number: int) -> dict:
        return fetch_json("JARVIS-DFT", f"{_SOURCES['JARVIS-DFT'][0]}/v1/structures", {
            "filter": _filter(elements, only), "page_limit": _PAGE_SIZE, "page": number})

    first = page(1)
    try:
        total = first["meta"].get("data_returned")
        more = bool(first["meta"].get("more_data_available"))
        count = math.ceil(total / _PAGE_SIZE) if total else PAGES
        entries = list(first["data"])
        if more:
            with ThreadPoolExecutor(3) as pool:
                for answer in pool.map(page, range(2, min(count, PAGES) + 1)):
                    entries += answer["data"]
        return _select(entries, quantity, low, high, highest_first, total)
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise ServiceError("JARVIS-DFT returned data in an unexpected form.") from error


def _select(entries, quantity, low, high, highest_first, total) -> FindResult:
    found, read, missing = {}, set(), 0
    for item in entries:
        if not item["id"].startswith(("dft_2d", "dft_3d")):
            continue  # other JARVIS datasets repeat the same materials
        values = item["attributes"]
        entry = values.get("_jarvis_jid") or item["id"]
        if entry in read:
            continue
        read.add(entry)
        value = _number(values.get(f"_jarvis_{_FIELDS[quantity]}"))
        if value is None:
            missing += 1
        elif (low is None or value >= low) and (high is None or value <= high):
            found[entry] = Found(
                formula=values.get("_jarvis_formula") or values["chemical_formula_reduced"], entry=entry,
                url=f"https://www.ctcms.nist.gov/~knc6/static/JARVIS-DFT/{entry}.xml",
                kind=values.get("_jarvis_typ"), space_group=values.get("_jarvis_spg_symbol"),
                value=value, hull_distance=_number(values.get("_jarvis_ehull")),
            )
    ordered = sorted(found.values(), key=lambda m: m.value, reverse=highest_first)
    return FindResult(ordered, len(read), total, missing)


def _number(value) -> float | None:
    """JARVIS writes -99999 or "na" where it has no value."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number == _JARVIS_MISSING or not math.isfinite(number) else number


def phases(first: str, second: str) -> tuple[str, list[Phase]]:
    """Return the method and all binary compounds of two elements, from low to high fraction."""
    check_elements((first, second))
    if first == second:
        raise ValueError("Choose two different elements.")
    data = fetch_json("Materials Project", f"{_SOURCES['Materials Project'][0]}/v1/structures",
                      {"filter": _filter((first, second), True), "page_limit": 500})
    try:
        if data["meta"].get("more_data_available"):
            raise ServiceError("Materials Project has more entries than the app can read.")
        stability = [(e["id"], e["attributes"], e["attributes"].get("_mp_stability") or {}) for e in data["data"]]
        # Energies of different methods must not be mixed, so the method of most entries is used.
        method = max(METHODS, key=lambda name: sum(bool(s.get(name)) for _, _, s in stability))
        found = []
        for entry, values, known in stability:
            energies = known.get(method) or {}
            energy, above = energies.get("formation_energy_per_atom"), energies.get("energy_above_hull")
            if energy is None or above is None:
                continue
            ratios = dict(zip(values["elements"], values["elements_ratios"], strict=True))
            found.append(Phase(values["chemical_formula_reduced"], entry,
                               f"https://next-gen.materialsproject.org/materials/{entry}",
                               float(ratios[second]), float(energy), float(above)))
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise ServiceError("Materials Project returned data in an unexpected form.") from error
    return METHODS[method], sorted(found, key=lambda p: (p.fraction, p.formation_energy))


def hull_line(found: list[Phase]) -> list[tuple[float, float]]:
    """Return the corners of the lower convex hull between the two elements."""
    points = sorted({(0.0, 0.0), (1.0, 0.0), *((p.fraction, p.formation_energy) for p in found
                                              if p.formation_energy < 0)})
    line: list[tuple[float, float]] = []
    for x, y in points:
        while len(line) > 1 and (
            (line[-1][0] - line[-2][0]) * (y - line[-2][1]) <= (line[-1][1] - line[-2][1]) * (x - line[-2][0])
        ):
            line.pop()
        if not line or x > line[-1][0]:  # of several phases at one fraction, the lowest comes first
            line.append((x, y))
    return line
