"""Read CP2K (Quickstep) output and prepare .inp templates."""

import re

from tools.code_run import BOHR, HARTREE, NUMBER, CodeRun, elements, is_slab, last, odd_grid
from tools.findings import problem, warning

NAME = "CP2K"
KINDS = {"Single point": "ENERGY_FORCE", "Relax atoms": "GEO_OPT",
         "Relax atoms and cell": "CELL_OPT"}
ABOUT = ("CP2K writes energies in hartree; they are converted to eV here. The magnetic moment is "
         "the Mulliken total of the alpha minus the beta electrons.")


def read_output(text: str) -> CodeRun:
    starts = [match.start() for match in re.finditer(r"^ CP2K\| version string", text, re.M)]
    if not starts:
        raise ValueError("This is not an output file of CP2K.")
    body = text[starts[-1]:]
    run = CodeRun(NAME, finished="PROGRAM ENDED AT" in body)
    if len(starts) > 1:
        run.notes.append(warning(f"The file contains {len(starts)} runs, one after another. Only "
                                 "the last one is shown."))
    if match := re.search(r"CP2K version (\S+)", body):
        run.version = match[1]
    atoms = last(r"^\s+- Atoms:\s+(\d+)", body)
    run.atoms = int(atoms) if atoms else None
    run.energies = [
        float(value) * HARTREE for value in
        re.findall(rf"^ ENERGY\| Total FORCE_EVAL.*?:\s*{NUMBER}\s*$", body, re.M)
    ]
    # With an outer loop, single inner loops may stop early although the result converges.
    loops = re.findall(r"outer SCF loop (converged|FAILED to converge)", body)
    if not loops:
        loops = re.findall(r"SCF run (converged|NOT converged)", body)
    if loops:
        run.scf_converged = loops[-1] == "converged"
        failed = sum(state != "converged" for state in loops[:-1])
        if failed:
            run.notes.append(warning(f"{failed} earlier scf loops did not converge."))
    kind = re.search(r"^ GLOBAL\| Run type\s+(\S+)", body, re.M)
    if kind and kind[1] in ("GEO_OPT", "CELL_OPT"):
        done = re.search(r"(?:GEOMETRY|CELL) OPTIMIZATION COMPLETED", body)
        run.relaxed = True if done else False if run.finished else None
    elif kind and kind[1] in ("MD", "MOLECULAR_DYNAMICS"):
        run.notes.append(warning("This is molecular dynamics: the energy belongs to the last step "
                                 "and is not a minimum."))
    fermi = None
    for match in re.finditer(rf"^\s*Fermi (?:Energy \[eV\] :|energy:)\s*{NUMBER}", body, re.M):
        fermi = float(match[1]) * (1 if "[eV]" in match[0] else HARTREE)
    run.fermi = fermi
    run.gap = last(rf"HOMO - LUMO gap \[eV\]\s*:\s*{NUMBER}", body)
    if (force := last(rf"^\s*Max\. gradient\s*=\s*{NUMBER}", body)) is not None:
        run.max_force = force * HARTREE / BOHR
    if (bar := last(rf"Internal Pressure \[bar\]\s*=\s*{NUMBER}", body)) is not None:
        run.pressure = bar * 1e-4
    spins = re.findall(
        rf"# Total charge and spin\s+{NUMBER}\s+{NUMBER}\s+{NUMBER}\s+{NUMBER}", body)
    if spins:
        run.magnetization = float(spins[-1][0]) - float(spins[-1][1])
    if re.search(r"^ STRESS\|.*(?:Infinity|NaN)", body, re.M):
        run.notes.append(problem("The stress tensor contains infinite or undefined values. Do not "
                                 "use it."))
    if match := re.search(r"\[ABORT\](.*?)\n \*{20,}", body, re.S):
        words = re.sub(r"\\___/|O/\||/\| \||^ \*|\*$|^ \*\s+\|", " ", match[1], flags=re.M)
        run.error = " ".join(re.sub(r"[*|\\]|/ \\", " ", words).split())[:300]
    return run


def make_input(structure, kind: str, cutoff: float, spacing: float, spin: bool, metal: bool) -> str:
    """Return an .inp template. The cutoff of the density grid is in rydberg."""
    names, run_type, slab = elements(structure), KINDS[kind], is_slab(structure)
    lines = [
        f"# CP2K template for {structure.composition.reduced_formula}: {kind.lower()}",
        "# Review every value, above all the basis sets, which decide the accuracy.",
        "&GLOBAL",
        f"  PROJECT {structure.composition.reduced_formula}",
        f"  RUN_TYPE {run_type}",
        "&END GLOBAL",
        "&FORCE_EVAL",
        "  METHOD Quickstep",
    ]
    if run_type == "CELL_OPT":
        lines.append("  STRESS_TENSOR ANALYTICAL")
    lines += [
        "  &DFT",
        "    BASIS_SET_FILE_NAME BASIS_MOLOPT",
        "    POTENTIAL_FILE_NAME GTH_POTENTIALS",
    ]
    if spin:
        lines.append("    UKS TRUE")
    lines += [
        "    &MGRID",
        f"      CUTOFF {cutoff:g}  # Ry; confirm with a convergence test",
        "      REL_CUTOFF 60",
        "    &END MGRID",
        "    &KPOINTS",
        "      # Odd numbers, so that the grid contains gamma",
        f"      SCHEME MONKHORST-PACK {' '.join(map(str, odd_grid(structure, spacing)))}",
        "    &END KPOINTS",
        "    &SCF",
        "      EPS_SCF 1.0E-7",
        "      MAX_SCF 200",
    ]
    if metal:
        lines += ["      ADDED_MOS 30  # raise it if CP2K reports too few empty states",
                  "      &SMEAR", "        METHOD FERMI_DIRAC",
                  "        ELECTRONIC_TEMPERATURE [K] 300", "      &END SMEAR"]
    lines += [
        "      &DIAGONALIZATION", "      &END DIAGONALIZATION",
        "      &MIXING", "        METHOD BROYDEN_MIXING", "        ALPHA 0.2", "      &END MIXING",
        "    &END SCF",
        "    &XC", "      &XC_FUNCTIONAL PBE", "      &END XC_FUNCTIONAL", "    &END XC",
        "  &END DFT",
        "  &SUBSYS",
        "    &CELL",
    ]
    for name, row in zip("ABC", structure.lattice.matrix, strict=True):
        lines.append(f"      {name} " + " ".join(f"{x:.10f}" for x in row))
    lines += ["    &END CELL", "    &COORD", "      SCALED"]
    for site in structure:
        lines.append(f"      {site.specie.symbol} "
                     + " ".join(f"{x:.10f}" for x in site.frac_coords))
    lines.append("    &END COORD")
    for name in names:
        lines += [f"    &KIND {name}", "      BASIS_SET DZVP-MOLOPT-SR-GTH",
                  "      POTENTIAL GTH-PBE"]
        if spin:
            lines.append("      MAGNETIZATION 0.0  # starting moment: change it")
        lines.append("    &END KIND")
    lines += ["  &END SUBSYS", "&END FORCE_EVAL"]
    if run_type != "ENERGY_FORCE":
        lines += ["&MOTION", f"  &{run_type}", "    OPTIMIZER BFGS", "    MAX_ITER 200"]
        if run_type == "CELL_OPT" and slab:
            lines.append("    CONSTRAINT Z  # keeps the vacuum")
        lines += [f"  &END {run_type}", "&END MOTION"]
    return "\n".join(lines) + "\n"
