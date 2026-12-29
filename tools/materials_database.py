"""Search calculated materials data in Materials Project, JARVIS-DFT and OQMD.

All three offer OPTIMADE, a common public interface that needs no API key.
Values are copied unchanged. A value the database does not have is None, never zero.
"""

import math
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import reduce

from tools.web import ServiceError, fetch_json

PAGE_LIMIT = 50
_JARVIS_MISSING = -99999  # JARVIS writes this number where it has no value

_ELEMENTS = set(
    "H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn "
    "Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce "
    "Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn "
    "Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl "
    "Mc Lv Ts Og".split()
)


@dataclass(frozen=True)
class Material:
    source: str
    entry: str
    url: str
    kind: str | None  # e.g. bulk or SingleLayer, when the database states it
    method: str
    space_group: str | None
    a: float | None  # lattice lengths in angstrom
    b: float | None
    c: float | None
    atoms: int | None  # atoms in the cell
    formation_energy: float | None  # eV/atom
    hull_distance: float | None  # eV/atom
    band_gap: float | None  # eV
    # eV, from the more exact functional TB-mBJ. Only JARVIS-DFT has it, and not for every entry.
    mbj_gap: float | None = None
    # lattice vectors, element of each atom, positions (angstrom); None if incomplete
    cell: tuple | None = field(default=None, repr=False)


@dataclass(frozen=True)
class SearchResult:
    materials: list[Material]
    problems: list[str]


def reduced_formula(formula: str) -> str:
    """Convert e.g. Sc4C2 to CSc2: smallest whole numbers, alphabetical order."""
    text = "".join(formula.split())
    # Write out groups in brackets: Sc2C(OH)2 becomes Sc2COHOH.
    while group := re.search(r"\(([A-Za-z0-9]+)\)(\d{0,2})", text):
        repeated = group[1] * int(group[2] or 1)
        text = text[: group.start()] + repeated + text[group.end() :]
    if not re.fullmatch(r"(?:[A-Z][a-z]?\d*)+", text):
        raise ValueError("Enter a formula such as Sc2C or Sc2C(OH)2.")
    counts: dict[str, int] = {}
    for element, number in re.findall(r"([A-Z][a-z]?)(\d*)", text):
        if element not in _ELEMENTS:
            raise ValueError(f"{element} is not a chemical element.")
        counts[element] = counts.get(element, 0) + int(number or 1)
    if 0 in counts.values():
        raise ValueError("The number of atoms cannot be zero.")
    divisor = reduce(math.gcd, counts.values())
    return "".join(
        element + (str(count // divisor) if count > divisor else "")
        for element, count in sorted(counts.items())
    )


def search(formula: str) -> SearchResult:
    """Search all databases at once. One failing does not hide the others."""
    reduced = reduced_formula(formula)
    materials, problems = [], []
    with ThreadPoolExecutor(len(_SOURCES)) as pool:
        jobs = [
            (name, pool.submit(_query, name, url, read, reduced))
            for name, (url, read) in _SOURCES.items()
        ]
        for name, job in jobs:
            try:
                found, more = job.result()
            except ServiceError as error:
                problems.append(str(error))
                continue
            materials += found
            if more:
                problems.append(f"{name} has more entries than are shown here.")
    return SearchResult(materials, problems)


def by_id(entry: str) -> tuple[str, SearchResult]:
    """Return the formula and the data of one JARVIS entry, e.g. JVASP-1002. ValueError if it does not exist."""
    url, read = _SOURCES["JARVIS-DFT"]
    for kind in ("dft_3d", "dft_2d"):  # the database finds nothing if both are asked with OR
        data = fetch_json("JARVIS-DFT", f"{url}/v1/structures", {"filter": f'id="{kind}_{entry}"'})
        try:
            for item in data["data"]:
                # Compared here too, because the database ignores a filter that it does not know.
                if item["id"] == f"{kind}_{entry}":
                    return (item["attributes"]["chemical_formula_reduced"],
                            SearchResult(read(item["id"], item["attributes"]), []))
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            raise ServiceError("JARVIS-DFT returned data in an unexpected form.") from error
    raise ValueError(f"JARVIS-DFT has no entry {entry}.")


def _query(name: str, url: str, read: Callable, formula: str) -> tuple[list[Material], bool]:
    data = fetch_json(
        name,
        f"{url}/v1/structures",
        {
            "filter": f'chemical_formula_reduced="{formula}"',
            "page_limit": PAGE_LIMIT,
        },
    )
    materials: list[Material] = []
    try:
        for entry in data["data"]:
            materials += read(entry["id"], entry["attributes"])
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise ServiceError(f"{name} returned data in an unexpected form.") from error
    return materials, bool((data.get("meta") or {}).get("more_data_available"))


def _lattice(attributes: dict) -> dict:
    vectors = attributes.get("lattice_vectors") or [None] * 3
    lengths = [math.hypot(*vector) if vector else None for vector in vectors]
    return {
        **dict(zip("abc", lengths, strict=True)),
        "atoms": attributes.get("nsites"),
        "cell": _cell(attributes),
    }


def _cell(attributes: dict) -> tuple | None:
    parts = [attributes.get(name) for name in
             ("lattice_vectors", "species_at_sites", "cartesian_site_positions")]
    if not all(parts) or None in parts[0] or len(parts[1]) != len(parts[2]):
        return None
    # Names such as "Sc1" for special species cannot be used as elements.
    return tuple(parts) if set(parts[1]) <= _ELEMENTS else None


def _materials_project(entry: str, attributes: dict) -> list[Material]:
    methods = {
        "r2scan": "r2SCAN",
        "gga_gga+u": "GGA / GGA+U",
        "gga_gga+u_r2scan": "GGA / GGA+U / r2SCAN mixed",
    }
    # One row per method, because energies from different methods must not be mixed.
    stability = attributes.get("_mp_stability") or {"": {}}
    return [
        Material(
            source="Materials Project",
            entry=entry,
            url=f"https://next-gen.materialsproject.org/materials/{entry}",
            kind=None,
            method=methods.get(key, key or "Not stated"),
            space_group=attributes.get("space_group_symbol_hermann_mauguin"),
            formation_energy=(values or {}).get("formation_energy_per_atom"),
            hull_distance=(values or {}).get("energy_above_hull"),
            band_gap=None,  # not offered through this interface
            **_lattice(attributes),
        )
        for key, values in stability.items()
    ]


def _jarvis(entry: str, attributes: dict) -> list[Material]:
    if not entry.startswith(("dft_2d", "dft_3d")):
        return []  # other JARVIS datasets repeat the same materials

    def read(name: str):
        value = attributes.get(f"_jarvis_{name}")
        return None if value in (_JARVIS_MISSING, str(_JARVIS_MISSING), "", "na") else value

    number = read("jid") or entry
    return [
        Material(
            source="JARVIS-DFT",
            entry=number,
            url=f"https://www.ctcms.nist.gov/~knc6/static/JARVIS-DFT/{number}.xml",
            kind=read("typ"),
            method=read("func") or "Not stated",
            space_group=read("spg_symbol"),
            formation_energy=read("formation_energy_peratom"),
            hull_distance=read("ehull"),
            band_gap=read("optb88vdw_bandgap"),
            mbj_gap=read("mbj_bandgap"),
            **_lattice(attributes),
        )
    ]


def _oqmd(entry: str, attributes: dict) -> list[Material]:
    number = attributes.get("_oqmd_entry_id") or entry
    return [
        Material(
            source="OQMD",
            entry=str(number),
            url=f"https://oqmd.org/materials/entry/{number}",
            kind=None,
            method="PBE / PBE+U",
            space_group=attributes.get("_oqmd_spacegroup"),
            formation_energy=attributes.get("_oqmd_delta_e"),
            hull_distance=attributes.get("_oqmd_stability"),
            band_gap=attributes.get("_oqmd_band_gap"),
            **_lattice(attributes),
        )
    ]


_SOURCES = {
    "Materials Project": ("https://optimade.materialsproject.org", _materials_project),
    "JARVIS-DFT": ("https://jarvis.nist.gov/optimade/jarvisdft", _jarvis),
    "OQMD": ("https://oqmd.org/optimade", _oqmd),
}
