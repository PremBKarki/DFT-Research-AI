"""Everything that the readers find in one calculation folder, for comparisons."""

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from tools import (
    band_analysis,
    dos_analysis,
    elastic_analysis,
    magnetic_analysis,
    optical_analysis,
    phonon_analysis,
)
from tools.energies import Total, compare_settings, read_total
from tools.findings import Finding, problem, warning
from tools.material_comparison import describe_structure
from tools.structure_analyzer import StructureError, layer, read_structure
from tools.vasp_reader import open_vasprun

FILES = ("OUTCAR", "vasprun.xml", "band.yaml", "total_dos.dat", "CONTCAR", "POSCAR", "KPOINTS")
MARKERS = ("OUTCAR", "vasprun.xml", "band.yaml")
_GGA = {"PE": "PBE", "PS": "PBEsol", "RP": "RPBE", "91": "PW91", "CA": "LDA"}
_VDW = {"1": "D2", "10": "D2", "11": "D3", "12": "D3(BJ)", "20": "TS"}


@dataclass
class Summary:
    name: str
    formula: str | None = None
    form: str = "Not stated"
    method: str = ""
    values: dict[str, float | str] = field(default_factory=dict)  # property -> value
    notes: dict[str, str] = field(default_factory=dict)  # property -> remark
    total: Total | None = None
    findings: list[Finding] = field(default_factory=list)


def method_name(run: Total) -> str:
    """Describe the method in the usual words, e.g. PBE + U (Sc: 3 eV) + D3, 520 eV."""
    settings = run.settings
    gga, _, exchange = settings["functional"].removeprefix("GGA ").partition(", LEXCH ")
    base = _GGA.get(gga.upper()) or (
        {"8": "PBE", "2": "LDA"}.get(exchange) if gga in ("--", "?") else None
    )
    base = base or settings["functional"]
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


def collect(folder: Path, name: str | None = None) -> Summary:
    """Read what the folder contains. Files that cannot be read give a finding."""
    summary = Summary(name or folder.name)
    for files, read in (
        (("OUTCAR",), _energy), (("CONTCAR", "POSCAR", "vasprun.xml"), _structure), (("OUTCAR",), _magnetic),
        (("OUTCAR",), _elastic), (("vasprun.xml",), _electronic), (("vasprun.xml",), _optical),
        (("band.yaml",), _phonon),
    ):
        if any((folder / file).is_file() for file in files):
            try:
                read(folder, summary)
            except (ValueError, StructureError) as error:
                found = warning(f"{summary.name}: {str(error).removeprefix(folder.name + ': ')}")
                if found not in summary.findings:
                    summary.findings.append(found)
    if not summary.values and summary.total is None:
        raise ValueError(f"{summary.name}: no result could be read.")
    if summary.total and summary.total.problems:
        remark = f"not final: {', '.join(summary.total.problems)}"
        for key in summary.values:
            summary.notes[key] = "; ".join(filter(None, (summary.notes.get(key), remark)))
    return summary


def _energy(folder: Path, summary: Summary) -> None:
    total = summary.total = read_total(folder, summary.name)
    summary.formula, summary.method = total.formula, method_name(total)
    if total.problems:
        summary.findings.append(problem(f"{summary.name}: {', '.join(total.problems)}. Its values "
                                        "are not final."))


def _structure(folder: Path, summary: Summary) -> None:
    # CONTCAR is empty until the first ionic step is finished.
    path = next((p for p in (folder / "CONTCAR", folder / "POSCAR")
                 if p.is_file() and p.stat().st_size), None)
    if path is not None:
        structure = read_structure(path.name, path.read_text(encoding="utf-8", errors="replace"))
    elif (folder / "vasprun.xml").is_file():
        structure = open_vasprun(folder / "vasprun.xml").final_structure
    else:
        return
    summary.form, values = describe_structure(structure)
    summary.formula = summary.formula or structure.composition.reduced_formula
    summary.values |= values
    if path is not None and path.name == "POSCAR":
        summary.notes |= dict.fromkeys(values, "from POSCAR, the starting structure")


def _magnetic(folder: Path, summary: Summary) -> None:
    try:
        moments = magnetic_analysis.read_moments(folder)
    except ValueError:
        return  # a run without spin has no moments; this is not an error
    summary.values["Magnetic order"] = moments.order
    if moments.total and len(moments.total) == 1:
        # The overall sign only says which spin is called up.
        summary.values["Magnetic moment"] = abs(moments.total[0]) / moments.units


def _elastic(folder: Path, summary: Summary) -> None:
    try:
        matrix, structure = elastic_analysis.read_elastic(folder)
    except ValueError as error:
        if "has no elastic constants" in str(error):
            return
        raise
    if "Space group" not in summary.values:
        summary.form, values = describe_structure(structure)
        summary.values |= values
        summary.notes |= dict.fromkeys(values, "from OUTCAR, the starting structure")
    if layer(structure)[1] is None:
        stable = np.linalg.eigvalsh(matrix).min() > 0
        if stable:  # averages have no meaning if unstable
            values = elastic_analysis.moduli(matrix)
            summary.values |= {
                "Bulk modulus": values["bulk_hill"], "Shear modulus": values["shear_hill"],
                "Young's modulus": values["young_hill"],
                "Poisson's ratio": values["poisson_hill"],
            }
    else:
        lattice = structure.lattice
        if abs(lattice.alpha - 90) + abs(lattice.beta - 90) > 0.1:
            raise ValueError("elastic constants of a layer need c perpendicular to a and b.")
        values = elastic_analysis.layer_constants(matrix, float(lattice.c))
        stable = values["lowest_eigenvalue"] > 0
        if stable:
            summary.values |= {
                "Young's modulus of a layer": values["young_x"], "C11 of a layer": values["C11"],
                "C12 of a layer": values["C12"], "Poisson's ratio": values["poisson_xy"],
            }
    summary.values["Mechanical stability"] = "Stable" if stable else "Unstable"


def _electronic(folder: Path, summary: Summary) -> None:
    bands = band_analysis.read_bands(folder)
    formula = bands.settings["formula"]
    summary.formula = summary.formula or formula
    summary.method = summary.method or str(bands.settings["functional"])
    gap = bands.gap
    summary.values["Electronic type"] = {
        "metal": "Metal", "touching": "Bands touch (no gap)", "gap": "Semiconductor or insulator",
    }[gap.kind]
    # A metal has no gap value. Zero would look like a calculated gap.
    if gap.kind == "gap":
        summary.values["Band gap"] = gap.gap
    if not bands.is_path:
        note = "from a k-point grid, which can miss the band edges"
        summary.notes |= {"Electronic type": note, "Band gap": note}
        if gap.kind == "metal":
            from pymatgen.core import Composition

            dos = dos_analysis.read_dos(folder)
            units = dos.settings["atoms"] / Composition(formula).num_atoms
            summary.values["DOS at the Fermi energy"] = sum(dos.at_fermi.values()) / units


def _optical(folder: Path, summary: Summary) -> None:
    try:
        optics = optical_analysis.read_optics(folder)
    except ValueError as error:
        if "no frequency-dependent" in str(error):
            return
        raise
    if optics.metallic:
        summary.findings.append(warning(f"{summary.name}: optical values are left out, because "
                                        "VASP omits the free electrons of a metal."))
        return
    static = float(optics.real[0, 0])
    if optics.height is None:
        summary.values["Static dielectric constant (xx)"] = static
    else:
        summary.values["2D polarizability (xx)"] = optical_analysis.polarizability(
            static, optics.height)


def _phonon(folder: Path, summary: Summary) -> None:
    bands = phonon_analysis.read_bands(folder / "band.yaml")
    summary.values["Lowest phonon frequency"] = float(bands.lowest)
    summary.values["Highest phonon frequency"] = float(bands.frequencies.max())
    if bands.lowest >= -phonon_analysis.NOISE:
        summary.values["Dynamical stability"] = "Stable on this path"
    elif bands.near_gamma:
        summary.values["Dynamical stability"] = "Imaginary only near Γ"
    else:
        summary.values["Dynamical stability"] = "Unstable"


def relative_energies(summaries: list[Summary]) -> tuple[dict[str, float], list[Finding]]:
    """Energy above the lowest run in meV/atom, if all runs may be compared."""
    totals = [s.total for s in summaries if s.total is not None]
    if len(totals) < 2 or len(totals) < len(summaries):
        return {}, []
    findings = compare_settings(totals)
    shares = [{e: n / t.units for e, n in t.composition.items()} for t in totals]
    if any(share != shares[0] for share in shares):
        return {}, findings
    if any(finding.level == "problem" for finding in findings):
        return {}, findings
    lowest = min(t.energy / t.atoms for t in totals)
    return {t.name: 1000 * (t.energy / t.atoms - lowest) for t in totals}, findings
