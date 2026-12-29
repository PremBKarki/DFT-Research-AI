"""Checked facts about VASP settings and DFT that are given to the AI with a question.

Small local models often state the meaning of a setting wrongly. Only facts that a question needs
are added. They follow the VASP manual and textbooks; they are not taken from any model.
"""

import re

FACTS = {
    r"ENCUT|cut-?off": "ENCUT is the kinetic-energy cutoff of the plane-wave basis in eV. Total energies "
    "can only be compared at the same ENCUT. It needs a convergence test; for a changing cell use "
    "about 1.3 times the largest ENMAX.",
    r"ISMEAR|SIGMA|smearing|tetrahedron": "ISMEAR = -5 is the tetrahedron method with Bloechl "
    "corrections (no smearing width): good for the DOS and accurate total energies, but its forces are "
    "wrong for metals, so never relax a metal with it, and it does not work with k-points on lines. "
    "ISMEAR = -1 is Fermi-Dirac, 0 is Gaussian (safe default, needed for band paths), 1 or higher is "
    "Methfessel-Paxton: only for metals, wrong for semiconductors and insulators. SIGMA is the width "
    "in eV.",
    r"ISIF": "ISIF = 2 relaxes only the atoms. ISIF = 3 relaxes atoms, cell shape and cell volume, so for "
    "a slab with vacuum do not use it: the vacuum collapses; use ISIF = 2. ISIF = 4 relaxes "
    "atoms and shape at fixed volume.",
    r"IBRION|NSW|EDIFFG|relax": "IBRION = 2 is conjugate gradient, 1 is quasi-Newton, 0 is molecular "
    "dynamics, -1 keeps the atoms fixed; 5 to 8 calculate phonons at the zone centre. NSW is the "
    "largest number of ionic steps. A negative EDIFFG is a limit for the forces in eV/angstrom, a "
    "positive one a limit for the energy change in eV.",
    r"EDIFF\b|electronic convergence": "EDIFF is the limit of the energy change in eV that ends the "
    "electronic loop.",
    r"LDAU|Hubbard|DFT ?\+ ?U|Dudarev|\bU value": "LDAUTYPE = 2 is the Dudarev approach: only the "
    "difference U - J matters. LDAUTYPE = 1 is the Liechtenstein approach, where U and J count "
    "separately. LDAUL is the angular momentum l (2 for d, 3 for f, -1 for no U). LMAXMIX must be 4 for "
    "d and 6 for f electrons. Energies with different U must not be compared. DFT + U can stop in "
    "metastable states.",
    r"MAGMOM|ISPIN|magnet": "ISPIN = 2 is spin-polarized. MAGMOM gives the starting moment of each atom: "
    "one value per atom, or three with spin-orbit coupling or non-collinear moments. It is only a "
    "start; compare several orders.",
    r"LSORBIT|spin.orbit": "LSORBIT = .TRUE. switches on spin-orbit coupling and needs the "
    "non-collinear program vasp_ncl.",
    r"ICHARG|band structure": "ICHARG = 11 keeps the charge density of CHGCAR fixed, for DOS and band "
    "structure after a static run. It cannot be used for hybrid functionals; there the path is added "
    "to KPOINTS with zero weight.",
    r"LORBIT": "LORBIT = 11 writes the DOS and moments of each atom and orbital.",
    r"IVDW|van der Waals|dispersion": "IVDW = 11 is DFT-D3 with zero damping, 12 is DFT-D3 with "
    "Becke-Johnson damping, 1 or 10 is DFT-D2, 20 is Tkatchenko-Scheffler.",
    r"LDIPOL|IDIPOL|work function": "The work function is the vacuum level minus the Fermi energy. For a "
    "slab with two different surfaces, LDIPOL = .TRUE. and IDIPOL = 3 correct the dipole along c. "
    "LVHAR = .TRUE. writes the electrostatic potential to LOCPOT.",
    r"band ?gap|\bPBE\b|functional|HSE": "LDA and GGA functionals such as PBE usually give band gaps that "
    "are too small. PBE usually gives slightly too large lattice constants, LDA too small ones. "
    "Hybrid functionals such as HSE06 or GW give better gaps.",
    r"Born|elastic|mechanical(ly)? stab|\bC11\b|\bC44\b": "A cubic crystal is mechanically stable if "
    "C11 - C12 > 0, C11 + 2 C12 > 0 and C44 > 0. A hexagonal layer is stable if C11 > |C12| and "
    "C66 = (C11 - C12)/2 > 0. Its elastic constants are in N/m.",
    r"imaginary|phonon": "Imaginary phonon frequencies, often printed as negative numbers, mean that a "
    "structure is dynamically unstable if they stay after convergence. Very small ones of acoustic "
    "branches near the zone centre are often numerical.",
    r"cohesive": "Cohesive energy = (sum of the energies of isolated atoms - total energy) / number of "
    "atoms. Positive means bound.",
    r"formation energy|convex hull|above hull": "Formation energy = (total energy - sum of the energies "
    "of the elements in their stable phases) / number of atoms. Negative means stable against the "
    "elements only; stability against all phases needs an energy above the hull of zero.",
}


def for_question(question: str) -> str:
    """Return the facts for the settings and topics named in a question, or an empty text."""
    lines = [f"- {fact}" for pattern, fact in FACTS.items() if re.search(pattern, question, re.I)]
    if not lines:
        return ""
    return ("\n\nChecked background facts. They are right; use them where they help, and never "
            "contradict them:\n" + "\n".join(lines))
