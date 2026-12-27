"""Read WIEN2k case.scf files and write down the usual workflow."""

import re

from tools.code_run import (
    BOHR, NUMBER, RYDBERG, CodeRun, elements, is_slab, last,
)
from tools.findings import good, problem, warning
from tools.structure_analyzer import kpoint_grid

NAME = "WIEN2k"
KINDS = {"Single point": "", "Relax atoms": "min"}
ABOUT = ("WIEN2k writes all-electron energies in rydberg; they are converted to eV here. The file "
         "does not say whether the run converged, so the app compares the last three iterations "
         "with the limit given to run_lapw (option -ec, otherwise 0.0001 Ry).")
DEFAULT_LIMIT = 1e-4  # Ry
MAX_CHARGE_CHANGE = 0.01  # e; a converged run is far below it


def read_output(text: str) -> CodeRun:
    parts = re.split(r"^(?=:ITE\d+)", text, flags=re.M)
    if len(parts) < 2:
        raise ValueError("This is not a case.scf file of WIEN2k.")
    run = CodeRun(NAME, finished=True)  # assess() reports missing energies and convergence
    if match := re.search(r"using WIEN2k_(\S+)", text):
        run.version = match[1]
    # A new run can start in the same file; its iterations count from 1 again.
    command = re.findall(r"^:LABEL4: using the command:\s*(.+)$", text, re.M)
    for part in parts[1:]:
        energy = last(rf"^:ENE  :.*TOTAL ENERGY IN Ry =\s*{NUMBER}", part)
        run.steps.append({
            "Iteration": int(re.match(r":ITE(\d+)", part)[1]),
            # WIEN2k writes exactly zero if it could not add up the energy.
            "Energy (eV)": energy * RYDBERG if energy else None,
            "Charge distance (e)": last(rf"^:DIS  :.*\)\s+{NUMBER}\s*$", part),
        })
    final = parts[-1]
    energies = [step["Energy (eV)"] for step in run.steps]
    if energies[-1] is None:
        run.finished = False
        run.notes.append(warning("The last iteration has no total energy, so no energy is shown."))
    else:
        run.energies = [energies[-1]]
        option = re.search(rf"-ec\s+{NUMBER}", command[-1]) if command else None
        limit = float(option[1]) if option else DEFAULT_LIMIT
        recent = energies[-3:]
        if len(recent) == 3 and None not in recent:
            change = (max(recent) - min(recent)) / RYDBERG
            distance = run.steps[-1]["Charge distance (e)"]
            settled = distance is None or distance <= MAX_CHARGE_CHANGE
            run.scf_converged = False if change > limit else True if settled else None
            run.notes.append((good if change <= limit else warning)(
                f"Over the last three iterations the energy changed by {change:.6f} Ry; the limit "
                f"is {limit:g} Ry. This is the app's own check: case.dayfile has the final word."))
            if not settled:
                run.notes.append(warning(f"The charge still changes by {distance:.4f} e. Continue "
                                         "with the option -cc 0.0001."))
    if match := re.search(r"INDEPENDENT AND\s+(\d+) TOTAL ATOMS", final):
        run.atoms = int(match[1])
    if (fermi := last(rf"^:FER  :.*=\s*{NUMBER}", final)) is not None:
        run.fermi = fermi * RYDBERG
    # In a spin-polarized run, only the last global value includes both spins.
    gaps = re.findall(rf"^:GAP (?:\(global\))?\s*:\s*\S+\s+Ry =\s*{NUMBER}\s+eV(.*)$", final, re.M)
    if gaps:
        run.metal = "metal" in gaps[-1][1]
        run.gap = None if run.metal else float(gaps[-1][0])
    run.magnetization = last(rf"^:MMTOT:.*=\s*{NUMBER}", final)
    totals = re.findall(rf"^:FOR\d+:\s*\d+\.ATOM\s+{NUMBER}.*total forces", final, re.M)
    if totals:
        run.max_force = max(map(float, totals)) / 1000 * RYDBERG / BOHR
    if match := re.search(rf"^:NEC01: NUCLEAR AND ELECTRONIC CHARGE\s+{NUMBER}\s+{NUMBER}", final, re.M):
        nuclear, electronic = float(match[1]), float(match[2])
        if abs(nuclear - electronic) > 0.01:
            run.notes.append(problem(
                f"The nuclear charge is {nuclear:g} but the electronic charge is {electronic:g}. "
                "Check for ghost bands and wrong linearization energies."))
    for text_ in dict.fromkeys(re.findall(r"^:WARN :\s*(.+?)\s*$", final, re.M)):
        run.notes.append(warning(f"WIEN2k: {text_.removeprefix('WARNING: ')}"))
    if match := re.search(rf"RKM=\s*{NUMBER}", final):
        run.steps[-1]["RKmax used"] = float(match[1])
    return run


def make_input(structure, kind: str, cutoff: float, spacing: float, spin: bool, metal: bool) -> str:
    """Return the commands of a usual calculation. The cutoff is RKmax."""
    elements(structure)  # refuses partial occupation
    grid = kpoint_grid(structure, spacing)
    points, command = grid[0] * grid[1] * grid[2], "runsp_lapw" if spin else "run_lapw"
    lines = [
        f"# WIEN2k workflow for {structure.composition.reduced_formula}: {kind.lower()}",
        "# Commands to type on the Linux computer with your licensed WIEN2k. Read the output",
        "# of each step before the next one. Run them in a folder with the same name as the case.",
        "",
        "# 1. Structure: download the CIF file below and save it as case.cif",
        "cif2struct case.cif",
        "x nn                 # check the distances and that the spheres do not overlap",
        "",
        "# 2. Starting files: PBE, RKmax and the number of k-points in the whole zone",
        f"init_lapw -b -vxc 13 -rkmax {cutoff:g} -numk {points}"
        + (" -sp" if spin else ""),
        f"# The spacing you chose corresponds to a grid of {' x '.join(map(str, grid))}.",
        "# RKmax and the k-points need a convergence test.",
        "",
        "# 3. Self-consistent calculation",
    ]
    if kind == "Relax atoms":
        lines += [f"{command} -p -min -fc 1.0 -ec 0.0001 -cc 0.0001  # forces to 1 mRy/bohr"]
    else:
        lines += [f"{command} -p -ec 0.0001 -cc 0.0001"]
    lines += ["grep :ENE case.scf    # energy of each iteration",
              "grep :WARN case.scf   # must print nothing", "",
              "# 4. Keep the result before you change anything", "save_lapw pbe", ""]
    if metal:
        lines.append("# Metal: use the tetrahedron method (TETRA in case.in2) and a dense grid.")
    if is_slab(structure):
        lines.append("# Layer: one k-point along c is enough. Check it with  x kgen.")
    lines.append("# Options differ between versions: compare them with the user's guide.")
    return "\n".join(lines) + "\n"
