"""Results of different materials and sources, put side by side.

Every result keeps its source. Results are never averaged or merged, and a missing result
stays missing.
"""

import csv
import io
import math
import re
import warnings
from dataclasses import dataclass, replace

from tools.findings import Finding, good, warning
from tools.materials_database import Material, reduced_formula

USER, DATABASE, THEORY, EXPERIMENT = SOURCES = (
    "Calculated by you", "Database", "Published theory", "Experiment"
)
FORMS = ("Bulk", "Layer", "Not stated")
SC_MATERIALS = ("Sc2N", "Sc3N2", "Sc4N3", "Sc2C", "Sc3C2", "Sc4C3")
# Metals come first in a formula, then these in this order: Sc4N3, Sc2CO2, Sc2CF2.
_LAST = ("B", "Si", "P", "C", "N", "Te", "Se", "S", "O", "H", "I", "Br", "Cl", "F")
_ENERGY = {"eV/atom": 1.0, "kJ/mol of atoms": 1 / 96.48533212}


@dataclass(frozen=True)
class Property:
    group: str
    unit: str = ""
    digits: int = 3
    latex: str = ""  # the unit in LaTeX
    units: dict[str, float] | None = None  # other units: factor to the main unit
    text: bool = False  # words such as a space group instead of a number
    method_matters: bool = False  # differs strongly between functionals


PROPERTIES = {
    "Space group": Property("Crystal structure", text=True),
    "Lattice parameter a": Property("Crystal structure", "Å", 3, r"\AA", {"nm": 10.0}, method_matters=True),
    "Lattice parameter b": Property("Crystal structure", "Å", 3, r"\AA", {"nm": 10.0}, method_matters=True),
    "Lattice parameter c": Property("Crystal structure", "Å", 3, r"\AA", {"nm": 10.0}, method_matters=True),
    "Volume per atom": Property("Crystal structure", "Å³", 3, r"\AA$^3$", method_matters=True),
    "Layer thickness": Property("Crystal structure", "Å", 3, r"\AA", {"nm": 10.0}, method_matters=True),
    "Formation energy": Property("Energy", "eV/atom", 3, "eV/atom", _ENERGY, method_matters=True),
    "Energy above hull": Property("Energy", "eV/atom", 3, "eV/atom", {"meV/atom": 0.001},
                                  method_matters=True),
    "Cohesive energy": Property("Energy", "eV/atom", 3, "eV/atom", _ENERGY, method_matters=True),
    "Work function": Property("Energy", "eV", 2, "eV"),
    "Magnetic order": Property("Magnetic", text=True),
    "Magnetic moment": Property("Magnetic", "μB per formula unit", 2, r"$\mu_\mathrm{B}$/f.u.", method_matters=True),
    "Electronic type": Property("Electronic", text=True),
    "Band gap": Property("Electronic", "eV", 3, "eV", {"meV": 0.001}, method_matters=True),
    "DOS at the Fermi energy": Property("Electronic", "states/eV per formula unit", 2,
                                        "states/eV/f.u."),
    "Mechanical stability": Property("Mechanical", text=True),
    "Bulk modulus": Property("Mechanical", "GPa", 1, "GPa", method_matters=True),
    "Shear modulus": Property("Mechanical", "GPa", 1, "GPa", method_matters=True),
    "Young's modulus": Property("Mechanical", "GPa", 1, "GPa", method_matters=True),
    "Young's modulus of a layer": Property("Mechanical", "N/m", 1, "N/m", method_matters=True),
    "C11 of a layer": Property("Mechanical", "N/m", 1, "N/m", method_matters=True),
    "C12 of a layer": Property("Mechanical", "N/m", 1, "N/m", method_matters=True),
    "Poisson's ratio": Property("Mechanical", "", 3),
    "Dynamical stability": Property("Phonons", text=True),
    "Lowest phonon frequency": Property("Phonons", "THz", 2, "THz",
                                        {"cm⁻¹": 1 / 33.35641, "meV": 1 / 4.135667696}),
    "Highest phonon frequency": Property("Phonons", "THz", 2, "THz",
                                         {"cm⁻¹": 1 / 33.35641, "meV": 1 / 4.135667696}),
    "Static dielectric constant (xx)": Property("Optical", "", 2),
    "2D polarizability (xx)": Property("Optical", "Å", 2, r"\AA"),
    "Seebeck coefficient": Property("Transport", "μV/K", 1, r"$\mu$V/K"),
    "Electrical conductivity": Property("Transport", "S/m", 0, "S/m", {"S/cm": 100.0}),
    "Thermal conductivity": Property("Transport", "W/(m K)", 2, r"W/(m\,K)"),
    "Electron mobility": Property("Transport", "cm²/(V s)", 0, r"cm$^2$/(V\,s)"),
    "Hole mobility": Property("Transport", "cm²/(V s)", 0, r"cm$^2$/(V\,s)"),
}


@dataclass(frozen=True)
class Result:
    material: str
    property: str
    value: float | None  # in the unit of the property; None for words
    shown: str  # what tables show; typed values keep the digits that were typed
    source: str
    method: str = ""
    reference: str = ""  # calculation folder, database entry, or paper with page
    form: str = "Not stated"
    note: str = ""
    id: int | None = None
    created_at: str = ""


def name(formula: str) -> str:
    """Return one spelling per material: N3Sc4, Sc8N6 and Sc4N3 all become Sc4N3."""
    parts = re.findall(r"([A-Z][a-z]?)(\d*)", reduced_formula(formula))
    parts.sort(key=lambda part: (_LAST.index(part[0]) + 1 if part[0] in _LAST else 0, part[0]))
    return "".join(element + number for element, number in parts)


def make(material: str, property: str, value: float | str, source: str, **details) -> Result:
    """Build a result from a computed number, or from words."""
    if PROPERTIES[property].text:
        return Result(name(material), property, None, str(value), source, **details)
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{property} is not a number.")
    shown = f"{number:.{PROPERTIES[property].digits}f}"
    if float(shown) == 0:
        shown = shown.lstrip("-")
    return Result(name(material), property, number, shown, source, **details)


def typed(
    material: str, property: str, text: str, unit: str, source: str, **details
) -> Result:
    """Build a result from typed text such as 3.21, -0.52, 3.21(2) or 3.21 ± 0.02."""
    if source not in SOURCES:
        raise ValueError("Choose where the value comes from.")
    if property not in PROPERTIES:
        raise ValueError("Choose a property.")
    if source != USER and not details.get("reference", "").strip():
        raise ValueError("Enter a reference: a DOI, a database entry, or the paper and page.")
    kind, text = PROPERTIES[property], " ".join(text.split())
    if not text:
        raise ValueError("Enter a value.")
    if kind.text:
        return make(material, property, text, source, **details)
    match = re.fullmatch(
        r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)(\(\d+\)|\s*±\s*\d+(?:\.\d+)?)?",
        text.replace("−", "-"),
    )
    if match is None:
        raise ValueError("Write a number such as 3.21, -0.52, 3.21(2) or 3.21 ± 0.02.")
    if unit == kind.unit:
        return Result(name(material), property, float(match[1]), match[0], source, **details)
    if unit not in (kind.units or {}):
        raise ValueError(f"{property} cannot be given in {unit}.")
    # Keep the typed precision when the unit changes.
    value = float(match[1]) * kind.units[unit]
    digits = len(re.sub(r"[eE].*|\D", "", match[1]).lstrip("0")) or 1
    note = f"converted from {match[0]} {unit}"
    details["note"] = f"{details['note']}; {note}" if details.get("note") else note
    return Result(name(material), property, value, _significant(value, digits), source, **details)


def _significant(value: float, digits: int) -> str:
    if value == 0:
        return "0"
    return f"{value:.{max(digits - 1 - math.floor(math.log10(abs(value))), 0)}f}"


# Structures ------------------------------------------------------------------------------


def describe_structure(structure) -> tuple[str, dict[str, float | str]]:
    """Return the form and structural values that do not depend on the chosen cell.

    One file may hold a primitive cell and another a supercell, so lattice parameters are
    given for the standard conventional cell. Magnetic order is ignored in the symmetry.
    """
    from tools.structure_analyzer import StructureError, layer, summarize, transform

    # Databases round coordinates, which needs a looser tolerance than your own files.
    summary = summarize(structure, symprec=0.05)
    if summary.layer_thickness is None:
        cell = transform(structure, "conventional", symprec=0.05).lattice
        return "Bulk", {
            "Space group": summary.space_group,
            "Lattice parameter a": cell.a, "Lattice parameter b": cell.b,
            "Lattice parameter c": cell.c,
            "Volume per atom": summary.volume / summary.atoms,
        }
    values: dict[str, float | str] = {
        "Space group": summary.space_group, "Layer thickness": summary.layer_thickness,
    }
    try:
        standard = transform(structure, "conventional", symprec=0.05)
        # Standard settings may turn the layer, so that a and b no longer lie in it.
        if layer(standard)[1] is not None:
            values |= {"Lattice parameter a": standard.lattice.a,
                       "Lattice parameter b": standard.lattice.b}
    except (StructureError, ValueError):
        pass
    return "Layer", values


def from_database(entry: Material, day: str) -> list[Result]:
    """Turn a database entry into results. Values that it does not have are left out."""
    from pymatgen.core import Structure

    from tools.structure_analyzer import StructureError

    if entry.cell is None:
        raise ValueError(f"{entry.source} {entry.entry} has no atom positions.")
    lattice, species, positions = entry.cell
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            structure = Structure(lattice, species, positions, coords_are_cartesian=True)
            form, values = describe_structure(structure)
    except (StructureError, ValueError, TypeError, KeyError) as error:
        raise ValueError(f"The structure of {entry.source} {entry.entry} could not be "
                         "analyzed.") from error
    values |= {
        "Formation energy": entry.formation_energy,
        "Energy above hull": entry.hull_distance,
        "Band gap": entry.band_gap,
    }
    details = {
        "method": entry.method, "reference": f"{entry.source} {entry.entry}", "form": form,
    }
    return [
        make(structure.composition.reduced_formula, key, value, DATABASE, **details,
             note=f"{entry.url}, retrieved {day}")
        for key, value in values.items() if value is not None
    ]


# Comparison ------------------------------------------------------------------------------


def label(property: str) -> str:
    unit = PROPERTIES[property].unit
    return f"{property} ({unit})" if unit else property


def ordered(results: list[Result]) -> list[Result]:
    """Sort by property, then source, as the tables show them."""
    places = {key: i for i, key in enumerate(PROPERTIES)}
    return sorted(results, key=lambda r: (places[r.property], SOURCES.index(r.source)))


def overview(results: list[Result], materials: list[str]) -> list[dict[str, str]]:
    """One row per property and source, one column per material. Several values are listed."""
    rows: dict[tuple, dict[str, list[str]]] = {}
    for result in ordered(results):
        cells = rows.setdefault((result.property, result.source), {})
        shown = cells.setdefault(result.material, [])
        if result.shown not in shown:
            shown.append(result.shown)
    return [
        {"Property": label(key), "Source": source,
         **{m: "; ".join(cells[m]) if m in cells else "–" for m in materials}}
        for (key, source), cells in rows.items()
    ]


def phases(results: list[Result]) -> dict[tuple, str]:
    """Return the space group for each origin (material, source, reference) that states one."""
    return {_origin(r): _symbol(r.shown) for r in results if r.property == "Space group"}


def _origin(result: Result) -> tuple:
    return result.material, result.source, result.reference


def _symbol(space_group: str) -> str:
    """P6_3/mmc, P6_{3}/mmc and P63/mmc are the same."""
    return re.sub(r"[\s_{}$]", "", space_group)


def details(results: list[Result]) -> list[dict]:
    """Every result with all that is known about it, for tables and CSV files."""
    return [
        {
            "Material": r.material, "Property": r.property, "Value": r.shown,
            "Unit": PROPERTIES[r.property].unit, "Source": r.source, "Method": r.method,
            "Reference": r.reference, "Bulk or layer": r.form, "Note": r.note,
            "Saved": r.created_at,
        }
        for r in ordered(results)
    ]


def deviations(results: list[Result], reference: str, known: dict[tuple, str]) -> list[dict]:
    """Compare every number with each one from the reference source, for the same material,
    property and form. Pairs with different space groups are left out: `known` is from phases().
    """
    rows = []
    for base in results:
        if base.source != reference or base.value is None:
            continue
        for other in results:
            if (
                other.source != reference
                and other.value is not None
                and (other.material, other.property, other.form)
                == (base.material, base.property, base.form)
            ):
                first, second = known.get(_origin(base)), known.get(_origin(other))
                if first and second and first != second:
                    continue
                change = other.value - base.value
                rows.append({
                    "material": base.material, "property": label(base.property),
                    "source": other.source, "origin": other.reference, "method": other.method,
                    "value": other.shown,
                    "reference": base.reference, "reference_value": base.shown,
                    "difference": change,
                    "percent": 100 * change / abs(base.value) if base.value else None,
                    "phase": f"Same ({first})" if first and second else "Not checked",
                })
    return rows


def assess(results: list[Result]) -> list[Finding]:
    """Say which of the chosen results should not be compared directly."""
    found = []
    for key, kind in PROPERTIES.items():
        group = [r for r in results if r.property == key]
        if len(group) < 2:
            continue
        methods = sorted({r.method or "not stated" for r in group if r.source != EXPERIMENT})
        if kind.method_matters and len(methods) > 1:
            found.append(warning(f"{key}: the methods differ ({'; '.join(methods)}). Differences "
                                 "between materials may come from the method."))
        elif kind.method_matters and methods == ["not stated"]:
            found.append(warning(f"{key}: the method is not stated."))
        if {"Bulk", "Layer"} <= {r.form for r in group}:
            found.append(warning(f"{key}: values of bulk crystals and of layers are mixed."))
        if key == "Energy above hull" and len({r.source for r in group}) > 1:
            found.append(warning("Energy above hull: it depends on which competing phases were "
                                 "included, and that differs between sources."))
        same: dict[tuple, set[str]] = {}
        for r in group:
            if r.source == USER and r.reference:
                same.setdefault((r.material, r.reference), set()).add(r.shown)
        for (material, reference), values in same.items():
            if len(values) > 1:
                found.append(warning(f"{key} of {material}: {reference} has several saved values. "
                                     "Hide outdated ones under Saved results."))
    groups: dict[str, set[str]] = {}
    for r in results:
        if r.property == "Space group":
            groups.setdefault(r.material, set()).add(_symbol(r.shown))
    for material, symbols in groups.items():
        if len(symbols) > 1:
            found.append(warning(f"{material}: the results belong to different phases "
                                 f"({', '.join(sorted(symbols))}). Do not compare them as one "
                                 "material."))
    if any(r.form == "Not stated" for r in results):
        found.append(warning("Some results do not state whether they belong to a bulk crystal or a "
                             "layer."))
    if results and not found:
        found.append(good("No difference in method or form was found in these results. Check the "
                          "phase, termination and magnetic state yourself."))
    return found


# Export ----------------------------------------------------------------------------------


def to_csv(rows: list[dict]) -> bytes:
    target = io.StringIO()
    writer = csv.DictWriter(target, list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return target.getvalue().encode("utf-8-sig")  # so that Excel shows symbols correctly


_SPECIAL = {
    "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
    "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
    "±": r"$\pm$", "−": "$-$", "Å": r"\AA{}", "³": "$^3$", "²": "$^2$", "⁻¹": "$^{-1}$",
    "μ": r"$\mu$", "Γ": r"$\Gamma$", "–": "--",
}


def escape_latex(text: str) -> str:
    """Make outside text safe: every character is printed, none is a command."""
    return re.sub("|".join(map(re.escape, _SPECIAL)), lambda m: _SPECIAL[m[0]], text)


_UNICODE = {
    "Å": r"\AA{}", "±": r"\pm", "−": "-", "×": r"\times", "·": r"\cdot", "°": r"^\circ",
    "≈": r"\approx", "≤": r"\leq", "≥": r"\geq", "→": r"\rightarrow", "⁻¹": "^{-1}",
    "⁻": "^{-}", "¹": "^1", "²": "^2", "³": "^3", "∞": r"\infty",
    "↑": r"\uparrow", "↓": r"\downarrow", "Γ": r"\Gamma", "Δ": r"\Delta", "Φ": r"\Phi",
    "Σ": r"\Sigma", "Ω": r"\Omega", "α": r"\alpha", "β": r"\beta", "γ": r"\gamma",
    "δ": r"\delta", "ε": r"\varepsilon", "θ": r"\theta", "κ": r"\kappa", "λ": r"\lambda",
    "μ": r"\mu", "µ": r"\mu", "ν": r"\nu", "π": r"\pi", "ρ": r"\rho", "σ": r"\sigma",
    "τ": r"\tau", "φ": r"\varphi", "χ": r"\chi", "ψ": r"\psi", "ω": r"\omega",
    **{chr(0x2080 + n): f"_{n}" for n in range(10)},
}


def latex_symbols(text: str) -> str:
    """Replace symbols that pdflatex does not know, inside and outside formulas."""
    def one(match: re.Match) -> str:
        latex = _UNICODE[match[0]]
        return rf"\text{{{latex}}}" if match[0] == "Å" else rf"\ensuremath{{{latex}}}"

    text = text.replace("\u2010", "-").replace("\u202f", "~").replace("\u00a0", "~")
    return re.sub("|".join(map(re.escape, _UNICODE)), one, text)


def _group_latex(symbol: str) -> str:
    """Write a space group such as P6_3/mmc or R-3m with subscript and overbar."""
    symbol = re.sub(r"_(\d)", r"_{\1}", symbol)
    return "$" + re.sub(r"-(\d)", r"\\bar{\1}", symbol) + "$"


def shown_latex(result: Result) -> str:
    """The value as it is printed, without unit."""
    if result.property == "Space group" and re.fullmatch(r"[A-Za-z0-9_/-]+", result.shown):
        return _group_latex(result.shown)
    if result.value is None:
        return escape_latex(result.shown)
    return escape_latex(re.sub(r"^-", "−", result.shown))


def to_latex(results: list[Result], materials: list[str]) -> str:
    """A table for a paper (needs the booktabs and graphicx packages). Numbers point to the sources."""
    numbers: dict[tuple, int] = {}
    rows: dict[str, dict[str, list[str]]] = {}
    for r in ordered(results):
        mark = numbers.setdefault((r.source, r.method, r.reference), len(numbers) + 1)
        rows.setdefault(r.property, {}).setdefault(r.material, []).append(
            f"{shown_latex(r)}\\textsuperscript{{{mark}}}")
    lines = [
        "% Needs \\usepackage{booktabs,graphicx}", "\\begin{table}[htbp]", "\\centering",
        "\\caption{Comparison of " + ", ".join(map(formula_latex, materials)) + ".}",
        "\\smallskip",
        "\\label{tab:comparison}",
        # A table that is too wide is made smaller.
        "\\resizebox{\\ifdim\\width>\\textwidth\\textwidth\\else\\width\\fi}{!}{%",
        "\\begin{tabular}{l" + "l" * len(materials) + "}", "\\toprule",
        " & ".join(["Property", *map(formula_latex, materials)]) + r" \\", "\\midrule",
    ]
    for key, cells in rows.items():
        unit = PROPERTIES[key].latex
        title = escape_latex(key) + (f" ({unit})" if unit else "")
        lines.append(" & ".join([title, *(", ".join(cells.get(m, ["--"])) for m in materials)])
                     + r" \\")
    lines += ["\\bottomrule", "\\end{tabular}}", "", "\\medskip", "\\footnotesize"]
    for (source, method, reference), mark in numbers.items():
        source = "This work" if source == USER else source
        note = ", ".join(escape_latex(part) for part in (source, method, reference) if part)
        lines.append(f"\\textsuperscript{{{mark}}}{note}.\\quad")
    return "\n".join([*lines, "\\end{table}", ""])


def formula_latex(formula: str) -> str:
    return re.sub(r"(\d+)", r"$_{\1}$", formula)


def with_id(result: Result, number: int, created_at: str) -> Result:
    return replace(result, id=number, created_at=created_at)
