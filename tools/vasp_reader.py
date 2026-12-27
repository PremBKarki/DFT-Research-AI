"""Read VASP outputs and check for common problems. Files are only read, never changed.

OUTCAR is read line by line, so files of several hundred MB do not fill the memory.
"""

import math
import re
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

from tools.findings import Finding, good, problem, warning

FILES = ("INCAR", "KPOINTS", "POSCAR", "CONTCAR", "OSZICAR", "OUTCAR", "vasprun.xml", "POTCAR")

LAYER_STRESS = 1.0  # N/m; roughly 0.2 to 1 % strain in common 2D materials

_PARAMETER = re.compile(
    r"\b(NELM|EDIFFG|EDIFF|NSW|IBRION|ISIF|ISPIN|ENCUT|ISMEAR|SIGMA)\s*=\s*"
    r"([-+]?\d*\.?\d+(?:[Ee][-+]?\d+)?)"
)
_ITERATION = re.compile(r"Iteration\s+(\d+)\(\s*(\d+)\)")
_ENERGY = re.compile(r"energy\(sigma->0\)\s*=\s*(\S+)")
_IONIC = re.compile(r"^\s*(\d+)\s+F=\s*(\S+)\s+E0=\s*(\S+)(?:.*mag=\s*(\S+))?")
_ELECTRONIC = re.compile(r"^\s*[A-Z]{3}:\s*(\d+)\s")

# Text that VASP prints -> what it means and what to try first
MESSAGES = {
    "ZBRENT: fatal error": "The ionic relaxation could not find a minimum along its search "
    "direction. Copy CONTCAR to POSCAR and restart; a smaller EDIFF often helps.",
    "Sub-Space-Matrix is not hermitian": "Numerical problem in the electronic solver. Check "
    "the structure for atoms that are too close, or try another ALGO.",
    "BRMIX: very serious problems": "Charge mixing failed. Check the structure and the "
    "number of electrons, or start again without the old CHGCAR and WAVECAR.",
    "Error EDDDAV": "The electronic solver failed. Check the structure, or try ALGO = All.",
    "TOO FEW BANDS": "There are too few bands. Increase NBANDS.",
    "highest band is occupied": "The highest band is occupied, so the results are not "
    "reliable. Increase NBANDS.",
    "VERY BAD NEWS": "VASP reported an internal error. Look at the text after VERY BAD NEWS.",
    "Tetrahedron method fails": "The tetrahedron method (ISMEAR = -5) needs more k-points.",
    "distance between some ions is very small": "Some atoms are very close. Check POSCAR.",
}


@dataclass
class Run:
    """Values read from one output file. None means the file does not state the value."""

    source: str
    version: str | None = None
    finished: bool | None = None
    atoms: int | None = None
    parameters: dict[str, float] = field(default_factory=dict)
    energies: list[float] = field(default_factory=list)  # eV, sigma -> 0, per ionic step
    electronic_steps: list[int] = field(default_factory=list)  # per ionic step
    electronic_converged: bool | None = None  # last ionic step
    ionic_converged: bool | None = None  # None if atoms were not relaxed
    fermi: float | None = None  # eV
    max_force: float | None = None  # eV/angstrom
    pressure: float | None = None  # kB
    stress: list[float] | None = None  # kB: xx, yy, zz, xy, yz, zx
    magnetization: float | None = None  # Bohr magneton per cell
    elapsed: float | None = None  # seconds
    messages: list[str] = field(default_factory=list)

    @property
    def energy(self) -> float | None:
        return self.energies[-1] if self.energies else None


def _number(text: str | None) -> float | None:
    """VASP prints **** when a number does not fit; treat that as missing."""
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def read_outcar(path: Path, movable: list | None = None) -> Run:
    """Read OUTCAR. `movable` holds three flags per atom; fixed directions are left out
    of the largest force."""
    run = Run("OUTCAR", finished=False)
    converged = accurate = False
    moment = None
    forces: list | None = None  # rows of the current force table
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if forces is not None:
                values = [_number(word) for word in line.split()]
                if len(values) == 6 and None not in values:
                    forces.append(values[3:])
                elif forces:
                    run.max_force = _largest(forces, movable)
                    forces = None
                continue
            if run.version is None and line.lstrip().startswith("vasp."):
                run.version = line.split()[0]
            elif "NIONS =" in line:
                run.atoms = int(line.split("NIONS =")[1].split()[0])
            elif match := _ITERATION.search(line):
                ionic, electronic = int(match[1]), int(match[2])
                if ionic > len(run.electronic_steps):
                    run.electronic_steps.append(0)
                    converged = False
                run.electronic_steps[-1] = electronic
            elif not run.electronic_steps and "=" in line:
                for name, value in _PARAMETER.findall(line):
                    run.parameters.setdefault(name, float(value))
            elif "aborting loop because EDIFF is reached" in line:
                converged = True
            elif "energy  without entropy=" in line and (match := _ENERGY.search(line)):
                # Two spaces: printed once after each ionic step.
                if (value := _number(match[1])) is not None:
                    run.energies.append(value)
            elif "E-fermi :" in line:
                run.fermi = _number(line.split(":")[1].split()[0])
            elif "TOTAL-FORCE (eV/Angst)" in line:
                forces = []
                next(lines, None)  # dashed line
            elif line.startswith("  in kB "):
                values = [_number(word) for word in line.split()[2:]]
                run.stress = values if len(values) == 6 and None not in values else None
            elif "external pressure =" in line:
                run.pressure = _number(line.split("=")[1].split()[0])
            elif "number of electron " in line and "magnetization" in line:
                words = line.split("magnetization")[1].split()
                moment = _number(words[0]) if len(words) == 1 else None
            elif "reached required accuracy" in line:
                accurate = True
            elif "General timing and accounting" in line:
                run.finished = True
            elif "Elapsed time (sec):" in line:
                run.elapsed = _number(line.split(":")[1])
            for text in MESSAGES:
                if text in line and text not in run.messages:
                    run.messages.append(text)
    if run.version is None and not run.parameters:
        raise ValueError("This file does not look like an OUTCAR file.")
    if run.electronic_steps:
        run.electronic_converged = converged
    if _is_relaxation(run.parameters):
        run.ionic_converged = accurate
    if run.parameters.get("ISPIN") == 2:
        run.magnetization = moment
    return run


def _largest(forces: list, movable: list | None) -> float:
    if movable and len(movable) == len(forces):
        forces = [
            [value if free else 0.0 for value, free in zip(row, flags, strict=True)]
            for row, flags in zip(forces, movable, strict=True)
        ]
    return max(math.hypot(*row) for row in forces)


def _is_relaxation(parameters: dict) -> bool:
    return parameters.get("NSW", 0) > 0 and parameters.get("IBRION") in (1, 2, 3)


def open_vasprun(path: Path, dos: bool = False, eigenvalues: bool = False):
    """Open vasprun.xml with pymatgen. An unfinished file raises ValueError."""
    import warnings

    from pymatgen.io.vasp import Vasprun

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return Vasprun(
                path, parse_dos=dos, parse_eigen=eigenvalues, parse_potcar_file=False
            )
    # XML errors are a kind of SyntaxError.
    except (SyntaxError, LookupError, ValueError, AttributeError, TypeError) as error:
        raise ValueError("vasprun.xml is incomplete or damaged.") from error


def run_settings(data) -> dict:
    """Settings that decide whether results can be compared or reproduced."""
    parameters = data.parameters
    return {
        "formula": data.final_structure.composition.reduced_formula,
        "atoms": len(data.final_structure),
        "VASP": data.vasp_version,
        "functional": data.run_type,
        "ENCUT (eV)": parameters.get("ENMAX") or data.incar.get("ENCUT"),
        "ISMEAR": parameters.get("ISMEAR"),
        "SIGMA (eV)": parameters.get("SIGMA"),
        "ISPIN": parameters.get("ISPIN"),
        "spin-orbit coupling": bool(parameters.get("LSORBIT")),
        "k-points in file": len(data.actual_kpoints),
    }


def read_vasprun(path: Path, movable: list | None = None) -> Run:
    """Read energies, forces and convergence from vasprun.xml."""
    data = open_vasprun(path)
    names = ("NELM", "EDIFF", "EDIFFG", "NSW", "IBRION", "ISIF", "ISPIN", "ISMEAR", "SIGMA")
    parameters = {n: float(data.parameters[n]) for n in names if n in data.parameters}
    if (cutoff := data.parameters.get("ENMAX") or data.incar.get("ENCUT")) is not None:
        parameters["ENCUT"] = float(cutoff)
    steps = data.ionic_steps
    forces = steps[-1].get("forces") if steps else None
    return Run(
        "vasprun.xml",
        version=f"vasp.{data.vasp_version}",
        finished=True,  # pymatgen could read the file to its end
        atoms=len(data.final_structure),
        parameters=parameters,
        energies=[float(s["electronic_steps"][-1]["e_0_energy"]) for s in steps],
        electronic_steps=[len(s["electronic_steps"]) for s in steps],
        electronic_converged=bool(data.converged_electronic),
        ionic_converged=bool(data.converged_ionic) if _is_relaxation(parameters) else None,
        max_force=_largest([list(map(float, f)) for f in forces], movable)
        if forces is not None and len(forces)
        else None,
    )


def read_oszicar(path: Path) -> Run:
    """Read the energy and number of electronic steps of each ionic step."""
    run = Run("OSZICAR")
    count = 0
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if match := _ELECTRONIC.match(line):
                count = int(match[1])
            elif match := _IONIC.match(line):
                if (value := _number(match[3])) is not None:
                    run.energies.append(value)
                run.electronic_steps.append(count)
                run.magnetization = _number(match[4])
    if not run.electronic_steps and not count:
        raise ValueError("This file does not look like an OSZICAR file.")
    return run


def read_potcar_summary(path: Path) -> list[dict]:
    """Return name, functional and recommended cutoff of each potential, nothing else.

    POTCAR contents are licensed, so they are never stored, shown or sent anywhere.
    """
    potentials: list[dict] = []
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if line.lstrip().startswith("TITEL"):
                functional, name = (line.split("=")[1].split() + ["", ""])[:2]
                potentials.append(
                    {
                        "functional": functional,
                        "name": name,
                        "element": name.split("_")[0].split(".")[0],
                        "enmax": None,
                    }
                )
            elif potentials and (match := re.search(r"ENMAX\s*=\s*([\d.]+)", line)):
                potentials[-1]["enmax"] = float(match[1])
    return potentials


def assess(run: Run) -> list[Finding]:
    """Check one run for signs that its results cannot be used."""
    found: list[Finding] = []
    nelm = run.parameters.get("NELM")
    ediffg = run.parameters.get("EDIFFG")
    if run.finished is False:
        found.append(problem("The calculation did not finish. It may still be running, or it "
                             "stopped early (time limit, memory or an error)."))
    if run.electronic_converged is False:
        found.append(problem("The last electronic loop did not converge, so its energy and "
                             "forces are not reliable."))
    elif run.electronic_converged:
        found.append(good("The last electronic loop converged."))
    if nelm and len(run.electronic_steps) > 1:
        count = sum(steps >= nelm for steps in run.electronic_steps[:-1])
        if count:
            found.append(warning(f"{count} earlier ionic steps used all {nelm:.0f} electronic "
                                 "steps (NELM) and may not have converged."))
    if run.ionic_converged is False:
        found.append(problem("The relaxation did not reach its criterion (EDIFFG). Copy "
                             "CONTCAR to POSCAR and continue."))
    elif run.ionic_converged:
        found.append(good("The relaxation reached its criterion (EDIFFG)."))
    if run.max_force is not None and ediffg is not None and ediffg < 0:
        if run.ionic_converged and run.max_force > abs(ediffg) * 1.01:
            found.append(warning(f"The largest force, {run.max_force:.3f} eV/Å, is above "
                                 f"EDIFFG ({abs(ediffg):g} eV/Å). Some atoms may be fixed."))
    if run.energy is not None and run.energy > 0:
        found.append(problem("The total energy is positive, which is not normal for a bound "
                             "material. Check the structure and settings."))
    if run.pressure is not None and abs(run.pressure) > 100:
        found.append(warning(f"The pressure is {run.pressure:.0f} kB. Unless you intended "
                             "this, the cell is far from its equilibrium size."))
    if len(run.energies) > 1 and run.parameters.get("ISIF", 0) >= 3 and run.ionic_converged:
        found.append(warning("The cell changed during the relaxation. Do a final static run "
                             "to get an accurate energy for the new cell."))
    found += [problem(f"{MESSAGES[text]} (VASP message: {text})") for text in run.messages]
    return found


def layer_stress(stress: list[float], structure) -> list[Finding]:
    """Warn if a layer is stretched or compressed in its plane.

    VASP averages the stress over the whole cell, so it shrinks as the vacuum grows. Stress times
    cell height does not depend on the vacuum. A negative value means that the layer is stretched.
    """
    from tools.structure_analyzer import layer

    thickness, vacuum = layer(structure)
    if vacuum is None:
        return []
    plane = max(stress[:2], key=abs)  # kB
    force = plane * (thickness + vacuum) * 0.01  # N/m, from 1 kB = 1e8 Pa and 1 angstrom = 1e-10 m
    if abs(force) < LAYER_STRESS:
        return []
    change = "shrink" if force < 0 else "expand"
    return [warning(f"An in-plane stress of {plane:.1f} kB ({force:.1f} N/m for this layer) remains: "
                    f"the layer wants to {change}. Unless you strained it on purpose, a and b are "
                    "not at equilibrium. Relax them, or scan them with the atoms relaxed at each "
                    "step. With a low ENCUT, part of this stress can be an artefact (Pulay "
                    "stress).")]


def find_folders(
    root: Path, patterns: tuple[str, ...] = ("INCAR", "OSZICAR", "OUTCAR", "vasprun.xml")
) -> list[Path]:
    """Return folders below root with a file that matches one of the patterns."""
    return sorted(
        {
            path.parent
            for path in root.rglob("*")
            if any(fnmatchcase(path.name, pattern) for pattern in patterns)
        }
    )


def check_folder(folder: Path) -> dict:
    """Read all known files in a folder. Returns runs, findings, inputs and problems."""
    from tools.structure_analyzer import StructureError, read_structure
    from tools.vasp_inputs import check_inputs

    files = {name: folder / name for name in FILES if (folder / name).is_file()}
    findings: list[Finding] = []
    structures = {}
    for name in ("POSCAR", "CONTCAR"):
        if name in files and files[name].stat().st_size:
            try:
                text = files[name].read_text(encoding="utf-8", errors="replace")
                structures[name] = read_structure(name, text)
            except StructureError as error:
                findings.append(problem(f"{name}: {error}"))
    structure = structures.get("POSCAR") or structures.get("CONTCAR")
    movable = structure and structure.site_properties.get("selective_dynamics")
    movable = [list(map(bool, row)) for row in movable] if movable else None

    runs: list[Run] = []
    for name, read in (
        ("OUTCAR", lambda path: read_outcar(path, movable)),
        ("vasprun.xml", lambda path: read_vasprun(path, movable)),
        ("OSZICAR", read_oszicar),
    ):
        if name in files:
            try:
                runs.append(read(files[name]))
            except ValueError as error:
                findings.append(problem(f"{name}: {error}"))
    if runs:
        findings += assess(runs[0])
        if runs[0].stress and (cell := structures.get("CONTCAR") or structure):
            findings += layer_stress(runs[0].stress, cell)
    findings += _compare(runs, structure)
    potentials = read_potcar_summary(files["POTCAR"]) if "POTCAR" in files else []
    texts = {
        name: files[name].read_text(encoding="utf-8", errors="replace")
        for name in ("INCAR", "KPOINTS")
        if name in files
    }
    findings += check_inputs(
        texts.get("INCAR"), texts.get("KPOINTS"), structures.get("POSCAR"), potentials
    )
    return {
        "files": list(files),
        "runs": runs,
        "findings": findings,
        "structures": structures,
        "potentials": potentials,
    }


def _compare(runs: list[Run], structure) -> list[Finding]:
    """Files in one folder can come from different runs; then nothing should be mixed."""
    found = []
    energies = {run.source: run.energy for run in runs if run.energy is not None}
    # OSZICAR prints fewer digits than the other files.
    if energies and max(energies.values()) - min(energies.values()) > max(
        1e-3, 1e-6 * abs(max(energies.values(), key=abs))
    ):
        listed = ", ".join(f"{name} {value:.4f} eV" for name, value in energies.items())
        found.append(problem(f"The files seem to come from different runs: {listed}."))
    atoms = {run.atoms for run in runs if run.atoms}
    if structure is not None and atoms and atoms != {len(structure)}:
        found.append(problem("The number of atoms in the structure and output files differs."))
    return found
