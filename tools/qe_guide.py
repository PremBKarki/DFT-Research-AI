"""How Quantum ESPRESSO solves DFT, step by step, and silicon as a practice example.

The order of the steps and the silicon results follow the study text "Computational Materials Science"
(Tri-Chandra Community, Kathmandu, second edition, 2026). The explanations are our own.
"""

from typing import NamedTuple

from tools.job_setup import Setup, qe_package

BOOK = "Computational Materials Science, Tri-Chandra Community, Kathmandu, second edition (2026)"
THEORY = "R. M. Martin, Electronic Structure: Basic Theory and Practical Methods, Cambridge University Press (2004)"


class Step(NamedTuple):
    title: str
    text: str
    latex: str  # empty if the step has no equation
    keywords: str  # settings of Quantum ESPRESSO
    here: str  # where this app helps


STEPS = [
    Step("Write the problem",
         "The nuclei are fixed. DFT replaces the wavefunction of all electrons by the density n(r). "
         "Kohn and Sham use independent electrons that have the same density. What is not known exactly "
         "goes into the exchange-correlation potential.",
         r"\begin{gathered}\left[-\nabla^2 + V_\mathrm{ext} + V_\mathrm{H}[n] + V_\mathrm{xc}[n]\right]\psi_i = "
         r"\varepsilon_i\psi_i \\ n(\mathbf{r}) = \sum_i f_i\,|\psi_i(\mathbf{r})|^2\end{gathered}",
         "ATOMIC_SPECIES (the pseudopotentials decide the functional), ATOMIC_POSITIONS, CELL_PARAMETERS",
         "Quantum ESPRESSO Workspace > Prepare input"),
    Step("Choose the numerical settings",
         "The orbitals are sums of plane waves up to the cut-off, and integrals over the Brillouin zone are "
         "sums over k-points. Raise one setting at a time until the energy stays the same, for example "
         "within 1 meV per atom. For a metal, test k-points and smearing together.",
         r"\begin{gathered}\psi_{n\mathbf{k}} = \sum_{|\mathbf{k}+\mathbf{G}|^2 < E_\mathrm{cut}} c_{n\mathbf{k}}(\mathbf{G})"
         r"\,e^{i(\mathbf{k}+\mathbf{G})\cdot\mathbf{r}} \\ E_\mathrm{cut}^{\rho} \geq 4E_\mathrm{cut}\end{gathered}",
         "ecutwfc, ecutrho (4x for norm-conserving, 8 to 12x for ultrasoft and PAW), K_POINTS, degauss",
         "Complete setup > Convergence tests; Convergence Analysis"),
    Step("Solve it self-consistently",
         "The potential depends on the density, and the density on the orbitals. pw.x starts from the atoms, "
         "solves the equations, mixes the new density with the old one and repeats until the change is small. "
         "Forces are more sensitive to an unfinished density than the energy, so use a smaller conv_thr for "
         "relaxations and phonons. pw.x uses an improved form of this mixing (Broyden).",
         r"n_\mathrm{in}^{(m+1)} = (1-\beta)\,n_\mathrm{in}^{(m)} + \beta\,n_\mathrm{out}^{(m)}",
         "calculation = 'scf', conv_thr, mixing_beta, electron_maxstep",
         "Quantum ESPRESSO Workspace > Check an output"),
    Step("Relax the structure",
         "Forces and stress show where the energy falls. The atoms, and the cell if you want, move until both "
         "are small. A finite cut-off causes an error in the stress, so calculate the final structure again "
         "with a new scf run. A fit of the energy at several volumes avoids this error.",
         r"\mathbf{F}_I = -\frac{\partial E}{\partial \mathbf{R}_I}",
         "calculation = 'relax' or 'vc-relax', forc_conv_thr, press_conv_thr; cell_dofree = '2Dxy' for a layer",
         "Complete setup > Relaxation"),
    Step("Calculate the properties",
         "Bands and DOS use the density of the scf run. Bands follow a line; the DOS needs a dense grid. "
         "Never use a line of k-points for the scf run. Phonons are the response to small displacements.",
         "",
         "'bands' and bands.x; 'nscf', dos.x and projwfc.x; ph.x, q2r.x and matdyn.x; hp.x for U",
         "Complete setup > Band structure, DOS; Electronic Properties; Hubbard U"),
    Step("Check and report",
         "A converged number can still be wrong, because the functional is an approximation. PBE gives "
         "band gaps that are too small. Report program version, functional, pseudopotential files, cut-offs, "
         "k-points, smearing, spin and the final structure.",
         "", "", "Calculation Overview; Material Comparison"),
]

# Part of the message of pw.x -> what helps
REMEDIES = {
    "charge is wrong": "For a metal, use occupations = 'smearing' or a larger nbnd.",
    "too many bands are not converged": "Try diagonalization = 'cg', and check the structure.",
    "s matrix not positive definite": "Atoms may be too close. Check units, positions and cell.",
    "not enough space allocated for radial fft": "The cell changed much during vc-relax. Start again from "
                                                 "the last structure, or set cell_factor above 2.",
}

# Silicon in the book: PBE, Si.pbe-rrkj.UPF. Quantity, value, settings
SILICON = [
    ("Lattice constant a", "5.476 Å", "Energy-volume fit, 30 Ry, 8 × 8 × 8. Experiment: about 5.431 Å"),
    ("Bulk modulus", "about 87 GPa", "The same fit. Experiment: about 98 GPa"),
    ("Band gap (indirect)", "0.60 eV", "Along the band path. Experiment: about 1.1 eV"),
    ("Direct gap at Γ", "about 2.57 eV", "Along the band path"),
    ("ecutwfc for 1 meV/atom", "30 Ry", "6 × 6 × 6, compared with 60 Ry"),
    ("k-points for 1 meV/atom", "10 × 10 × 10 or more", "8 × 8 × 8 is still off by about 1.5 meV/atom"),
]


def remedy(message: str) -> str:
    """Return what helps against an error message of pw.x, or an empty text."""
    text = message.lower()
    return next((help_ for part, help_ in REMEDIES.items() if part in text), "")


def silicon_package() -> dict[str, str]:
    """Return a complete practice calculation: tests, relaxation, scf, bands and DOS."""
    from pymatgen.core import Lattice, Structure

    a = 5.431
    cell = Lattice([[0, a / 2, a / 2], [a / 2, 0, a / 2], [a / 2, a / 2, 0]])
    structure = Structure(cell, ["Si", "Si"], [[0, 0, 0], [0.25, 0.25, 0.25]])
    setup = Setup(structure, 40, (10, 10, 10), metal=False, potentials={"Si": "Si.pbe-rrkj.UPF"}, cores=4)
    files = qe_package(setup, ["converge", "relax", "scf", "bands", "dos"])
    rows = "\n".join(f"  {name}: {value} ({how})" for name, value, how in SILICON)
    files["README.txt"] += f"""
Results to compare with
-----------------------
{rows}

Source: {BOOK}, with the norm-conserving file Si.pbe-rrkj.UPF. Another PBE pseudopotential also works: write its
name into POTENTIALS in run.sh and into every pw.in. Small differences are then normal.
"""
    return files
