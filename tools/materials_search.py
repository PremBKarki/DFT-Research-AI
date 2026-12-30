"""Find and compare materials by property (JARVIS-DFT, OQMD), and phase diagrams (Materials Project)."""

import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from itertools import combinations
from pathlib import Path

from tools import commands, jarvis_table
from tools.materials_database import _ELEMENTS, _JARVIS_MISSING, _SOURCES, reduced_formula
from tools.web import ServiceError, fetch_json

PAGES = 10  # JARVIS sends 20 entries at a time
_PAGE_SIZE = 20
CHECKED = 10  # results of the table for which the hull distance is asked online
_FIELDS = {
    commands.BAND_GAP: "optb88vdw_bandgap", commands.MBJ_GAP: "mbj_bandgap",
    commands.BULK: "bulk_modulus_kv",
    commands.SHEAR: "shear_modulus_gv", commands.DENSITY: "density",
    commands.MOMENT: "magmom_oszicar", commands.FORMATION: "formation_energy_peratom",
    commands.ABOVE_HULL: "ehull", commands.EXFOLIATION: "exfoliation_energy",
    commands.CRITICAL: "Tc_supercon",
}
# These can be filtered by OQMD itself. It allows only one request at a time.
_OQMD_FIELDS = {commands.BAND_GAP: "_oqmd_band_gap", commands.FORMATION: "_oqmd_delta_e",
                commands.ABOVE_HULL: "_oqmd_stability"}
OQMD_LIMIT = 200  # entries that are read
NEAR_HULL = 0.1  # eV/atom; band gaps of compounds that cannot exist would fill the list
_OQMD_PAGE, _OQMD_PAUSE = 100, 4.0
METHODS = {"gga_gga+u_r2scan": "GGA / GGA+U / r2SCAN mixed", "gga_gga+u": "GGA / GGA+U", "r2scan": "r2SCAN"}


@dataclass(frozen=True)
class Found:
    formula: str
    entry: str
    url: str
    kind: str | None
    space_group: str | None
    value: float | None
    hull_distance: float | None  # eV/atom


@dataclass(frozen=True)
class FindResult:
    materials: list[Found]
    read: int  # entries that were read
    total: int | None  # entries with these elements in the database, if it says so
    without_value: int
    source: str = "JARVIS-DFT"
    complete: bool = True  # False if compounds with further elements were not searched


@dataclass(frozen=True)
class Compared:
    name: str  # formula or JARVIS ID, as the user wrote it
    chosen: Found | None  # the bulk entry closest to the hull; a layer only if there is no bulk entry
    entries: int
    complete: bool  # whether all entries were read


@dataclass(frozen=True)
class Phase:
    formula: str
    entry: str
    url: str
    parts: dict[str, float]  # fraction of each element, 0 if it is missing
    formation_energy: float  # eV/atom
    hull_distance: float  # eV/atom

    @property
    def fraction(self) -> float:
        """Fraction of the second element."""
        return list(self.parts.values())[1]


def check_elements(elements: tuple[str, ...]) -> None:
    if not elements:
        raise ValueError("Enter at least one element.")
    if unknown := [element for element in elements if element not in _ELEMENTS]:
        raise ValueError(f"{', '.join(unknown)}: not a chemical element.")


def _filter(elements: tuple[str, ...], only: bool) -> str:
    names = ",".join(f'"{element}"' for element in elements)
    return f"elements HAS ALL {names}" + (f" AND nelements={len(elements)}" if only else "")


def find(elements: tuple[str, ...], quantity: str, low: float | None = None, high: float | None = None,
         highest_first: bool = True, only: bool = False,
         without: tuple[str, ...] = (), table: Path | None = None) -> FindResult:
    """Find entries with all these elements, and perhaps others. This needs the local table of JARVIS-DFT.

    Without the table, the online service is asked. For "HAS ALL" it returns only compounds with exactly
    these elements, so the result is then marked as not complete.

    The filter for values is not sent, because the database ignores it without saying so.
    Without elements, OQMD is asked, because it can filter some values itself.
    """
    if without:
        check_elements(without)
        if both := set(elements) & set(without):
            raise ValueError(f"{', '.join(sorted(both))} cannot be wanted and left out.")
    if not elements:
        return _find_everywhere(quantity, low, high, highest_first, without)
    check_elements(elements)
    if table and table.is_file() and quantity != commands.ABOVE_HULL:  # the file has no correct hull distances
        found = [Found(formula, jid, _page(jid), kind, group, value, None) for jid, formula, kind, group, value
                 in jarvis_table.rows(table, _FIELDS[quantity], elements, without, only)]
        result = _select(found, low, high, highest_first, None)
        return replace(result, materials=_with_hull(result.materials[:CHECKED]) + result.materials[CHECKED:])
    entries, total = _read(_filter(elements, only))
    try:
        return _select(_records(entries, quantity), low, high, highest_first, total, complete=only)
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise ServiceError("JARVIS-DFT returned data in an unexpected form.") from error


def _with_hull(found: list[Found]) -> list[Found]:
    """Add the hull distances of the online service. They stay empty if it has none or does not answer."""

    def one(material: Found) -> Found:
        try:
            data = fetch_json("JARVIS-DFT", f"{_SOURCES['JARVIS-DFT'][0]}/v1/structures", {
                "filter": f'id="dft_3d_{material.entry}"', "page_limit": 1})["data"]
            values = data[0]["attributes"] if data else {}
            known = values.get("_jarvis_jid") == material.entry
            return replace(material, hull_distance=_number(values.get("_jarvis_ehull")) if known else None)
        except (ServiceError, KeyError, TypeError, IndexError, AttributeError):
            return material

    with ThreadPoolExecutor(3) as pool:
        return list(pool.map(one, found))


def _page(entry: str) -> str:
    return f"https://www.ctcms.nist.gov/~knc6/static/JARVIS-DFT/{entry}.xml"


def _read(wanted: str) -> tuple[list[dict], int | None]:
    """Return the first entries of JARVIS-DFT, and the number of all."""

    def page(number: int) -> dict:
        return fetch_json("JARVIS-DFT", f"{_SOURCES['JARVIS-DFT'][0]}/v1/structures", {
            "filter": wanted, "page_limit": _PAGE_SIZE, "page": number})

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
        return entries, total
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise ServiceError("JARVIS-DFT returned data in an unexpected form.") from error


def _find_everywhere(quantity: str, low: float | None, high: float | None, highest_first: bool,
                     without: tuple[str, ...] = ()) -> FindResult:
    if quantity not in _OQMD_FIELDS:
        raise ValueError(f"Enter at least one element. Without elements, only {', '.join(_OQMD_FIELDS)} can be searched.")
    if low is None and high is None:
        raise ValueError("Enter at least one element, or a limit for the value.")
    name = _OQMD_FIELDS[quantity]
    limits = [f"{name}{sign}{limit}" for sign, limit in ((">=", low), ("<=", high)) if limit is not None]
    if quantity == commands.BAND_GAP:
        limits.append(f"_oqmd_stability<={NEAR_HULL}")
    limits += [f'NOT elements HAS "{element}"' for element in without]
    request = {"filter": " AND ".join(limits), "page_limit": _OQMD_PAGE, "response_fields":
               "chemical_formula_reduced,_oqmd_entry_id,_oqmd_spacegroup," + ",".join(_OQMD_FIELDS.values())}
    if quantity != commands.BAND_GAP:  # OQMD refuses to sort by band gap
        request["sort"] = f"{'-' if highest_first else ''}{name}"
    found, read, total = {}, 0, None
    try:
        for start in range(0, OQMD_LIMIT, _OQMD_PAGE):
            if start:
                time.sleep(_OQMD_PAUSE)
            answer = _ask_oqmd(request | ({"page_offset": start} if start else {}))
            total = answer["meta"].get("data_returned")
            for item in answer["data"]:
                values = item["attributes"]
                if set(re.findall(r"[A-Z][a-z]?", values["chemical_formula_reduced"])) & set(without):
                    continue
                read += 1
                value, entry = _number(values.get(name)), str(values.get("_oqmd_entry_id") or item["id"])
                if value is not None and (low is None or value >= low) and (high is None or value <= high):
                    found[entry] = Found(values["chemical_formula_reduced"], entry,
                                         f"https://oqmd.org/materials/entry/{entry}", None,
                                         values.get("_oqmd_spacegroup"), value, _number(values.get("_oqmd_stability")))
            if not answer["meta"].get("more_data_available"):
                break
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise ServiceError("OQMD returned data in an unexpected form.") from error
    ordered = sorted(found.values(), key=lambda m: m.value, reverse=highest_first)
    return FindResult(ordered, read, total, read - len(found), "OQMD")


def _ask_oqmd(request: dict) -> dict:
    url = f"{_SOURCES['OQMD'][0]}/v1/structures"
    try:
        return fetch_json("OQMD", url, request, timeout=60)
    except ServiceError as error:
        if error.status != 503:  # it is busy, or the last request was a moment ago
            raise
        time.sleep(2 * _OQMD_PAUSE)
        return fetch_json("OQMD", url, request, timeout=60)


def compare(names: tuple[str, ...], quantity: str) -> list[Compared]:
    """Return one entry of JARVIS-DFT for each formula or JARVIS ID, all calculated in the same way."""
    if not names:
        raise ValueError("Enter at least one formula, for example: GaN AlN.")
    if len(names) > commands.MAX_COMPARED:
        raise ValueError(f"At most {commands.MAX_COMPARED} materials can be compared at once.")
    formulas = [None if commands.is_entry(name) else reduced_formula(name) for name in names]

    def one(name: str, formula: str | None) -> Compared:
        if formula is None:
            for kind in ("dft_3d", "dft_2d"):
                entries, total = _read(f'id="{kind}_{name}"')
                if entries:
                    break
        else:
            entries, total = _read(f'chemical_formula_reduced="{formula}"')
        try:
            known = [found for found in _records(entries, quantity) if formula or found.entry == name]
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            raise ServiceError("JARVIS-DFT returned data in an unexpected form.") from error
        chosen = min(known, default=None, key=lambda m: (
            m.kind != "bulk", m.hull_distance if m.hull_distance is not None else math.inf, m.value is None))
        return Compared(name, chosen, len(known), total is None or total <= PAGES * _PAGE_SIZE)

    with ThreadPoolExecutor(2) as pool:
        return list(pool.map(one, names, formulas))


def _select(records: list[Found], low, high, highest_first, total, complete=True) -> FindResult:
    known = [m for m in records if m.value is not None]
    fitting = [m for m in known if (low is None or m.value >= low) and (high is None or m.value <= high)]
    ordered = sorted(fitting, key=lambda m: m.value, reverse=highest_first)
    return FindResult(ordered, len(records), total, len(records) - len(known), complete=complete)


def _records(entries: list[dict], quantity: str) -> list[Found]:
    """Return each entry once, with None for a missing value."""
    found = {}
    for item in entries:
        if not item["id"].startswith(("dft_2d", "dft_3d")):
            continue  # other JARVIS datasets repeat the same materials
        values = item["attributes"]
        entry = values.get("_jarvis_jid") or item["id"]
        if entry not in found:
            found[entry] = Found(
                formula=values.get("_jarvis_formula") or values["chemical_formula_reduced"], entry=entry,
                url=_page(entry),
                kind=values.get("_jarvis_typ"), space_group=values.get("_jarvis_spg_symbol"),
                value=_number(values.get(f"_jarvis_{_FIELDS[quantity]}")),
                hull_distance=_number(values.get("_jarvis_ehull")),
            )
    return list(found.values())


def _number(value) -> float | None:
    """JARVIS writes -99999 or "na" where it has no value."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number == _JARVIS_MISSING or not math.isfinite(number) else number


def phases(*elements: str) -> tuple[str, list[Phase]]:
    """Return the method and all compounds of two or three elements, from low to high fraction."""
    check_elements(elements)
    if len(set(elements)) != len(elements) or len(elements) not in (2, 3):
        raise ValueError("Choose two or three different elements.")

    def read(some: tuple[str, ...]) -> dict:
        return fetch_json("Materials Project", f"{_SOURCES['Materials Project'][0]}/v1/structures",
                          {"filter": _filter(some, True), "page_limit": 500})

    # A ternary diagram also needs the compounds of each pair. If one answer fails, there is no diagram.
    groups = [group for size in range(2, len(elements) + 1) for group in combinations(elements, size)]
    with ThreadPoolExecutor(2) as pool:
        answers = list(pool.map(read, groups))
    try:
        if any(data["meta"].get("more_data_available") for data in answers):
            raise ServiceError("Materials Project has more entries than the app can read.")
        stability = [(e["id"], e["attributes"], e["attributes"].get("_mp_stability") or {})
                     for data in answers for e in data["data"]]
        # Energies of different methods must not be mixed, so the method of most entries is used.
        method = max(METHODS, key=lambda name: sum(bool(s.get(name)) for _, _, s in stability))
        found = []
        for entry, values, known in stability:
            energies = known.get(method) or {}
            energy, above = energies.get("formation_energy_per_atom"), energies.get("energy_above_hull")
            if energy is None or above is None:
                continue
            # Not from "elements_ratios": here its order can differ from the order of "elements".
            numbers = {e: int(n or 1) for e, n in re.findall(r"([A-Z][a-z]?)(\d*)", values["chemical_formula_reduced"])}
            if not numbers.keys() <= set(elements):
                raise ValueError("another element")
            found.append(Phase(values["chemical_formula_reduced"], entry,
                               f"https://next-gen.materialsproject.org/materials/{entry}",
                               {e: numbers.get(e, 0) / sum(numbers.values()) for e in elements}, float(energy), float(above)))
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise ServiceError("Materials Project returned data in an unexpected form.") from error
    return METHODS[method], sorted(found, key=lambda p: (*list(p.parts.values())[1:], p.formation_energy))


def place(parts: dict[str, float], elements: tuple[str, ...]) -> tuple[float, float]:
    """Return x and y in a triangle with the side 1: first element left, second right, third on top."""
    _, second, third = (parts[element] for element in elements)
    return second + third / 2, third * math.sqrt(3) / 2


def tie_lines(found: list[Phase], elements: tuple[str, ...]) -> list[tuple[float, float]]:
    """Return the lines between phases that are stable together, with NaN between two lines."""
    import numpy as np
    from scipy.spatial import ConvexHull

    corners = [place({e: float(e == corner) for e in elements}, elements) for corner in elements]
    lowest: dict[tuple, tuple[float, float, float]] = {}
    for phase in found:
        if phase.hull_distance < 1e-6 and phase.formation_energy < 0:
            x, y = place(phase.parts, elements)
            lowest.setdefault((round(x, 6), round(y, 6)), (x, y, phase.formation_energy))
    points = np.array([(*corner, 0.0) for corner in corners] + list(lowest.values()))
    edges: dict[tuple[int, int], list] = {}
    if lowest:
        # The point above makes a body also when all compounds lie on one side of the triangle.
        body = np.vstack([points, (*np.mean(corners, axis=0), 1.0)])
        hull = ConvexHull(body)
        for corner, plane in zip(hull.simplices, hull.equations, strict=True):
            if plane[2] < -1e-9 and len(points) not in corner:
                for edge in combinations(sorted(int(i) for i in corner), 2):
                    edges.setdefault(edge, []).append(plane)
    edges = edges or {(0, 1): [], (0, 2): [], (1, 2): []}
    lines = []
    for (first, second), planes in edges.items():
        # A line inside a flat part of the hull only comes from cutting it into triangles.
        if len(planes) == 2 and np.allclose(planes[0], planes[1], atol=1e-7):
            continue
        lines += [tuple(points[first][:2]), tuple(points[second][:2]), (math.nan, math.nan)]
    return lines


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
