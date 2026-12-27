"""DFT packages known to the app (reviewed December 2026).

Access terms can change: always confirm them on the official website.
"""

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
