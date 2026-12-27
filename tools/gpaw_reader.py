"""Read the text output of GPAW and prepare Python scripts. Scripts are never run here."""

import re

from tools.code_run import NUMBER, CodeRun, elements, is_slab, last, longest
from tools.findings import warning
from tools.structure_analyzer import kpoint_grid

NAME = "GPAW"
KINDS = {"Single point": "", "Relax atoms": "atoms", "Relax atoms and cell": "cell"}
ABOUT = ("GPAW gives energies in eV **relative to isolated reference atoms**, so they cannot be "
         "compared with totals of other codes, and they are not formation energies. The value used "
         "is \"Extrapolated\", for zero electronic temperature.")


def read_output(text: str) -> CodeRun:
    if not re.search(r"^\s*\|__ \|.*\|_____\|", text, re.M):
        raise ValueError("This is not a text output file of GPAW.")
    text = re.sub(r"\x1b\[[\d;]*m", "", text)  # colours
    run = CodeRun(NAME)
    if match := re.search(r"^\s*\|__ \|.*\|_____\|\s+(\d\S*)", text, re.M):
        run.version = match[1]
    energies = list(re.finditer(rf"^\s*(?:Extrapolated|Zero Kelvin):\s*{NUMBER}", text, re.M | re.I))
    run.energies = [float(match[1]) for match in energies]
    # GPAW prints energies only after a converged loop, so iterations after them are open.
    iterations = [match.start() for match in re.finditer(r"^\|?iter:", text, re.M)]
    ended = energies[-1].start() if energies else -1
    if re.search(r"did not converge", text[max(ended, 0):], re.I):
        run.scf_converged = run.finished = False
    elif iterations and iterations[-1] > ended:
        run.finished = False
        run.notes.append(warning("The last scf loop has no final energy. The values belong to the "
                                 "step before it."))
    elif iterations and energies:
        run.scf_converged = True
    if blocks := re.findall(r"^Positions:\s*\n((?:\s*\d+\s+[A-Z][a-z]?.*\n)+)", text, re.M):
        run.atoms = len(blocks[-1].strip().splitlines())
    levels = re.findall(r"^Fermi levels?:\s*(.+)$", text, re.M)
    if levels:
        values = re.findall(NUMBER, levels[-1])
        if len(values) == 1:
            run.fermi = float(values[0])
        elif len(values) == 2:
            run.notes.append(warning(f"The moment is fixed, so each spin has its own Fermi level: "
                                     f"{values[0]} and {values[1]} eV."))
    if match := list(re.finditer(rf"^(?:Gap: {NUMBER} eV|No gap\s*$)", text, re.M)):
        run.metal = match[-1][1] is None
        run.gap = None if run.metal else float(match[-1][1])
    moment = re.findall(r"^Total magnetic moment:\s*(.+)$", text, re.M | re.I)
    if moment:
        run.magnetization = float(re.findall(NUMBER, moment[-1])[-1])
    if blocks := re.findall(r"^Forces\b.*eV/Ang.*\n((?:.*\S.*\n?)+)", text, re.M):
        rows = [re.findall(r"[-+]?\d+\.\d+", line)[:3] for line in blocks[-1].splitlines()]
        run.max_force = longest([[float(x) for x in row] for row in rows if len(row) == 3])
    if (reference := last(rf"reference = {NUMBER}\)", text)) is not None:
        run.steps = [{"Reference energy of the atoms (eV)": reference}]
    return run


def make_input(structure, kind: str, cutoff: float, spacing: float, spin: bool, metal: bool) -> str:
    """Return a Python script. The plane-wave cutoff is in eV."""
    elements(structure)  # refuses partial occupation
    name, slab, mode = structure.composition.reduced_formula, is_slab(structure), KINDS[kind]
    lines = [f'"""GPAW template for {name}: {kind.lower()}. Review every value.', "",
             "Run it on Linux with:  mpiexec -n 8 gpaw python script.py", '"""', "",
             "from ase import Atoms"]
    if mode == "cell":
        lines.append("from ase.filters import FrechetCellFilter")
    if mode:
        lines.append("from ase.optimize import BFGS")
    lines += ["from gpaw import GPAW, PW, FermiDirac", "", "atoms = Atoms(",
              f"    {[site.specie.symbol for site in structure]},", "    cell=["]
    lines += [f"        [{', '.join(f'{x:.10f}' for x in row)}]," for row in structure.lattice.matrix]
    lines += ["    ],", "    scaled_positions=["]
    lines += [f"        [{', '.join(f'{x:.10f}' for x in site.frac_coords)}]," for site in structure]
    lines += ["    ],", "    pbc=True,", ")"]
    if spin:
        lines += ["# Starting moment of each atom: change these values.",
                  f"atoms.set_initial_magnetic_moments({[1.0] * len(structure)})"]
    lines += [
        "", "atoms.calc = GPAW(",
        f"    mode=PW({cutoff:g}),  # eV; confirm with a convergence test",
        '    xc="PBE",',
        f'    kpts={{"size": {kpoint_grid(structure, spacing)}, "gamma": True}},',
        f"    occupations=FermiDirac({0.05 if metal else 0.01}),  # eV",
        f'    txt="{name}.txt",', ")",
    ]
    if mode == "cell":
        mask = ", mask=[1, 1, 0, 0, 0, 1]" if slab else ""
        if slab:
            lines.append("# The mask keeps the vacuum: only the layer's own plane is relaxed.")
        lines.append(f'BFGS(FrechetCellFilter(atoms{mask}), logfile="{name}.log", '
                     f'trajectory="{name}.traj").run(fmax=0.01, steps=200)')
    elif mode:
        lines.append(f'BFGS(atoms, logfile="{name}.log", trajectory="{name}.traj")'
                     ".run(fmax=0.01, steps=200)")
    lines += ['print("Energy relative to reference atoms (eV):", atoms.get_potential_energy())',
              f'atoms.calc.write("{name}.gpw")']
    return "\n".join(lines) + "\n"
