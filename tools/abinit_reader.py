"""Read ABINIT main output (.abo, .out) and prepare .abi templates."""

import re

from tools.code_run import (
    HARTREE, NUMBER, CodeRun, elements, is_slab, last, number,
)
from tools.findings import warning
from tools.structure_analyzer import kpoint_grid

NAME = "ABINIT"
KINDS = {"Single point": None, "Relax atoms": 0, "Relax atoms and cell": 2}
ABOUT = ("ABINIT writes energies in hartree; they are converted to eV here. With smearing, the "
         "total energy includes the -TS term. For fixed occupations, the Fermi energy is the "
         "highest occupied level.")


def read_output(text: str) -> CodeRun:
    version = re.search(r"\.Version\s+(\S+)\s+of ABINIT", text)
    if not version:
        raise ValueError("This is not a main output file of ABINIT (.abo or .out).")
    run = CodeRun(NAME, version[1], finished="Calculation completed." in text)
    parts = re.split(r"^== DATASET\s+(\d+) =+.*$", text, flags=re.M)
    # The final part ends with the echo of all variables, which repeats earlier values.
    for name, body in zip(parts[1::2], parts[2::2], strict=True):
        body = body.split("== END DATASET(S)")[0]
        cycles = _cycles(body)
        run.steps.append({
            "Data set": int(name),
            "Energy (eV)": cycles[-1][0] if cycles else None,
            "SCF converged": cycles[-1][1] if cycles else None,
            "Structure steps": len(cycles),
            "Pressure (GPa)": last(rf"\[Pressure=\s*{NUMBER} GPa\]", body),
            "Magnetic moment (μB)": last(
                r"Magnetization \(spin up - spin down\)[^\n]*\n(?:,[^\n]*\n)*?"
                rf",\s+Integrated=\s*{NUMBER}", body),
        })
    final = next((i for i in range(len(run.steps) - 1, -1, -1)
                  if run.steps[i]["Energy (eV)"] is not None), None)
    if final is not None:
        body, step = parts[2::2][final].split("== END DATASET(S)")[0], run.steps[final]
        cycles = _cycles(body)
        run.energies = [energy for energy, _ in cycles]
        run.scf_converged = cycles[-1][1]
        run.pressure = step["Pressure (GPa)"]
        run.magnetization = step["Magnetic moment (μB)"]
        fermi = last(rf"Fermi \(or HOMO\) energy \(hartree\) =\s*{NUMBER}", body)
        run.fermi = None if fermi is None else fermi * HARTREE
        run.max_force = last(rf"frms,max,avg=\s*\S+\s+{NUMBER}.*e/A\s*$", body)
        if re.search(r"gradients are converged", body):
            run.relaxed = True
        elif re.search(r"was not enough (?:Broyd/MD|ntime) steps", body):
            run.relaxed = False
        if len(run.steps) > 1:
            run.notes.append(warning(
                f"The file has {len(run.steps)} data sets. The values are those of data set "
                f"{step['Data set']}; the table lists all of them."))
        bad = [str(s["Data set"]) for s in run.steps[:final] if s["SCF converged"] is False]
        if bad:
            run.notes.append(warning(f"Not converged in data set {', '.join(bad)}."))
    # Data sets may differ in size, so take the count that belongs to the one shown.
    counts = re.findall(r"\bnatom\s*[=:]\s*(\d+)", text)
    if counts:
        run.atoms = int(counts[final] if final is not None and final < len(counts) else counts[0])
    if match := re.search(r"--- !(?:ERROR|BUG).*?message:\s*\|?\s*\n(.*?)\n\.\.\.", text, re.S):
        run.error = " ".join(match[1].split())[:300]
    return run


def _cycles(body: str) -> list[tuple[float, bool | None]]:
    """Return (energy in eV, converged) for each scf cycle."""
    result = []
    for part in re.split(r"^(?= ETOT\s+1\s)", body, flags=re.M)[1:]:
        energy = number(re.findall(rf"^ ETOT\s*\d+\s+{NUMBER}", part, re.M)[-1]) * HARTREE
        converged = None
        if re.search(r"was not enough SCF cycles to converge", part):
            converged = False
        elif re.search(r"At SCF step\s+\d+\D.*converged", part):
            converged = True
        result.append((energy, converged))
    return result


def make_input(structure, kind: str, cutoff: float, spacing: float, spin: bool, metal: bool) -> str:
    """Return an .abi template. The cutoff is in hartree."""
    kinds, optcell = elements(structure), KINDS[kind]
    slab = is_slab(structure)
    numbers = {site.specie.symbol: site.specie.Z for site in structure}
    lines = [
        f"# ABINIT template for {structure.composition.reduced_formula}: {kind.lower()}",
        "# Review every value. ABINIT needs norm-conserving or PAW files, for example",
        "# from pseudo-dojo.org; all must use the same functional.",
        'pp_dirpath "./pseudo"',
        f'pseudos "{", ".join(f"{e}.psp8" for e in kinds)}"',
        "",
        f"ecut {cutoff:g}  # hartree; confirm with a convergence test",
        "# pawecutdg 2 to 4 times ecut is needed with PAW files",
        "nstep 100",
        "tolvrs 1.0d-10  # density residual; the only tol* criterion that may be set",
    ]
    if metal:
        lines += ["occopt 4  # cold smearing", "tsmear 0.005  # hartree"]
    if spin:
        lines += ["nsppol 2", "spinat  # starting moment of each atom along z: change the zeros"]
        lines += [f"  0.0 0.0 0.0  # {site.specie.symbol}" for site in structure]
    if optcell is not None:
        lines += ["ionmov 2  # BFGS", "ntime 50", "tolmxf 5.0d-5  # hartree/bohr"]
    if optcell:
        lines += [f"optcell {9 if slab else 2}" + ("  # keeps the third vector" if slab else ""),
                  "ecutsm 0.5  # hartree", "dilatmx 1.05"]
    grid = " ".join(map(str, kpoint_grid(structure, spacing)))
    lines += [f"ngkpt {grid}", "nshiftk 1", "shiftk 0.0 0.0 0.0", "",
              "acell 1.0 1.0 1.0 angstrom", "rprim"]
    lines += ["  " + " ".join(f"{x:.10f}" for x in row) for row in structure.lattice.matrix]
    lines += [
        f"ntypat {len(kinds)}", f"znucl {' '.join(str(numbers[e]) for e in kinds)}",
        f"natom {len(structure)}",
        "typat " + "\n      ".join(_rows([str(kinds.index(s.specie.symbol) + 1)
                                          for s in structure])),
        "xred",
    ]
    lines += ["  " + " ".join(f"{x:.10f}" for x in site.frac_coords) for site in structure]
    return "\n".join(lines) + "\n"


def _rows(items: list[str], size: int = 20) -> list[str]:
    return [" ".join(items[i:i + size]) for i in range(0, len(items), size)]
