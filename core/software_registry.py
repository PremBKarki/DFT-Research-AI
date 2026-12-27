"""DFT packages known to the app (reviewed December 2026).

Access terms can change: always confirm them on the official website.
"""

import shutil

_OPEN = "Open source"
_PW = "Plane waves"
_LAPW = "All-electron (L)APW"
_NAO = "Numerical atomic orbitals"

# (name, basis or method, access, address)
DFT_CODES = [
    ("VASP", _PW + " (PAW)", "Paid licence", "https://www.vasp.at/"),
    ("Quantum ESPRESSO", _PW, _OPEN, "https://www.quantum-espresso.org/"),
    ("ABINIT", _PW, _OPEN, "https://www.abinit.org/"),
    ("CASTEP", _PW, "Free academic licence; commercial otherwise", "https://www.castep.org/"),
    ("GPAW", "Real-space grid, plane waves or atomic orbitals (PAW)", _OPEN, "https://gpaw.readthedocs.io/"),
    ("CP2K", "Mixed Gaussian and plane waves", _OPEN, "https://www.cp2k.org/"),
    ("SIESTA", _NAO, _OPEN, "https://siesta-project.org/siesta/"),
    ("OpenMX", _NAO, _OPEN, "https://www.openmx-square.org/"),
    ("ABACUS", "Plane waves or numerical atomic orbitals", _OPEN, "https://abacus.deepmodeling.com/"),
    ("FHI-aims", "All-electron, numerical atomic orbitals", "Licence required; academic fee is voluntary", "https://fhi-aims.org/"),
    ("WIEN2k", _LAPW, "Paid licence", "http://www.wien2k.at/"),
    ("Elk", _LAPW, _OPEN, "https://elk.sourceforge.io/"),
    ("exciting", _LAPW, _OPEN, "https://exciting-code.org/"),
    ("FLEUR", _LAPW, _OPEN, "https://www.flapw.de/"),
    ("DFTB+", "Density functional tight binding (approximate DFT)", _OPEN, "https://dftbplus.org/"),
    ("ONETEP", "Linear-scaling, localized orbitals", "Academic licence; commercial otherwise", "https://onetep.org/"),
    ("CRYSTAL", "Gaussian orbitals", "Paid licence", "https://www.crystal.unito.it/"),
    ("JDFTx", _PW, _OPEN, "https://jdftx.org/"),
    ("BigDFT", "Wavelets", _OPEN, "https://bigdft.org/"),
    ("Octopus", "Real-space grid", _OPEN, "https://octopus-code.org/"),
]

CODE_NAMES = tuple(code[0] for code in DFT_CODES) + ("Other",)

# name -> (commands to look for, input files, main output files)
FILES = {
    "VASP": (("vasp_std", "vasp"), "INCAR, POSCAR, KPOINTS, POTCAR", "OUTCAR, OSZICAR, vasprun.xml"),
    "Quantum ESPRESSO": (("pw.x",), "*.in, *.UPF", "*.out, data-file-schema.xml"),
    "ABINIT": (("abinit",), "*.abi, pseudopotentials", "*.abo, *.nc"),
    "CASTEP": (("castep.mpi", "castep.serial"), "*.cell, *.param", "*.castep"),
    "GPAW": (("gpaw",), "Python script", "*.txt, *.gpw"),
    "CP2K": (("cp2k.psmp", "cp2k"), "*.inp", "*.out"),
    "SIESTA": (("siesta",), "*.fdf, pseudopotentials", "*.out, *.XV"),
    "OpenMX": (("openmx",), "*.dat", "*.out"),
    "ABACUS": (("abacus",), "INPUT, STRU, KPT", "OUT.* folder"),
    "FHI-aims": (("aims.x",), "control.in, geometry.in", "aims.out"),
    "WIEN2k": (("run_lapw",), "case.struct, case.in*", "case.scf, case.output*"),
    "Elk": (("elk",), "elk.in", "INFO.OUT"),
    "exciting": (("exciting_smp", "exciting_mpismp"), "input.xml", "INFO.OUT, info.xml"),
    "FLEUR": (("fleur", "fleur_MPI"), "inp.xml", "out, out.xml"),
    "DFTB+": (("dftb+",), "dftb_in.hsd", "detailed.out, results.tag"),
    "ONETEP": (("onetep",), "*.dat", "*.out"),
    "CRYSTAL": (("crystal", "crystalOMP"), "*.d12", "*.out"),
    "JDFTx": (("jdftx",), "*.in", "*.out"),
    "BigDFT": (("bigdft",), "input.yaml", "log.yaml"),
    "Octopus": (("octopus",), "inp", "static/info"),
}


def packages() -> list[dict]:
    """Return all packages; "found" is the command's path on this computer, or None."""
    rows = []
    for name, method, access, url in DFT_CODES:
        commands, inputs, outputs = FILES[name]
        rows.append(
            {
                "name": name,
                "method": method,
                "access": access,
                "url": url,
                "inputs": inputs,
                "outputs": outputs,
                "found": next(filter(None, map(shutil.which, commands)), None),
            }
        )
    return rows
