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


_WSL = "Linux, macOS; Windows through WSL"
_BASIC = "energy, forces, stress, bands, DOS, magnetism"
_SOURCE = "Compile with Fortran compiler, MPI, BLAS/LAPACK and FFT; some Linux packages exist"

# name -> (documentation, operating systems, properties, installation). Only main points: the
# documentation is the reference. Links were tested in December 2026.
DETAILS = {
    "VASP": ("https://www.vasp.at/wiki/", "Linux",
             _BASIC + ", phonons, elastic constants, optics, hybrids, GW, molecular dynamics",
             "Compile the licensed source; POTCAR files come with the licence"),
    "Quantum ESPRESSO": ("https://www.quantum-espresso.org/documentation/", _WSL,
                         _BASIC + ", phonons, electron-phonon coupling, optics, hybrids",
                         _SOURCE + "; also on conda-forge"),
    "ABINIT": ("https://docs.abinit.org/", _WSL,
               _BASIC + ", phonons, elastic and dielectric response, GW", _SOURCE
               + "; also on conda-forge"),
    "CASTEP": ("https://www.castep.org/", "Linux, macOS, Windows",
               _BASIC + ", phonons, optics, NMR, molecular dynamics",
               "Compile the licensed source, or use Materials Studio"),
    "GPAW": ("https://gpaw.readthedocs.io/", _WSL,
             _BASIC + ", optics, GW, Bethe-Salpeter equation, molecules",
             "pip or conda-forge with Python, ASE, libxc and BLAS, then gpaw install-data"),
    "CP2K": ("https://manual.cp2k.org/", _WSL,
             _BASIC + ", molecular dynamics, hybrids, large cells, liquids",
             "Linux packages, conda-forge, container images, or compile with its toolchain"),
    "SIESTA": ("https://docs.siesta-project.org/", _WSL,
               _BASIC + ", large cells, electron transport (TranSIESTA)", _SOURCE
               + "; also on conda-forge"),
    "OpenMX": ("https://www.openmx-square.org/openmx_man3.9/openmx3.9.html", "Linux",
               _BASIC + ", non-collinear magnetism, large cells, electron transport",
               "Compile with C and Fortran compilers, MPI, FFTW and ScaLAPACK"),
    "ABACUS": ("https://abacus.deepmodeling.com/", _WSL,
               _BASIC + ", hybrids, molecular dynamics, large cells",
               "conda, container images, or compile with CMake"),
    "FHI-aims": ("https://fhi-aims.org/", "Linux, macOS",
                 _BASIC + ", hybrids, GW, molecules", "Compile the licensed source with CMake"),
    "WIEN2k": ("http://www.wien2k.at/reg_user/textbooks/", "Linux",
               _BASIC + ", optics, X-ray spectra, electric field gradients, Hubbard U, mBJ gaps",
               "Compile the licensed source with Fortran and BLAS/LAPACK (siteconfig_lapw)"),
    "Elk": ("https://elk.sourceforge.io/elk.pdf", "Linux",
            _BASIC + ", non-collinear magnetism, phonons, optics", "Compile with Fortran"),
    "exciting": ("https://exciting-code.org/", "Linux, macOS",
                 _BASIC + ", optics, GW, Bethe-Salpeter equation", "Compile with Fortran"),
    "FLEUR": ("https://www.flapw.de/", "Linux, macOS",
              _BASIC + ", non-collinear magnetism, spin-orbit effects, thin films",
              "Compile with CMake, Fortran and libxml2"),
    "DFTB+": ("https://dftbplus-recipes.readthedocs.io/", _WSL,
              "energy, forces, bands, molecular dynamics of thousands of atoms, approximate",
              "conda-forge or compile; needs Slater-Koster parameter files for each element pair"),
    "ONETEP": ("https://docs.onetep.org/", "Linux", "energy, forces, DOS, optics of large systems",
               "Compile the licensed source"),
    "CRYSTAL": ("https://www.crystal.unito.it/documentation.html", "Linux, macOS, Windows",
                _BASIC + ", hybrids, phonons, elastic constants, true two-dimensional layers",
                "Download the licensed program or source"),
    "JDFTx": ("https://jdftx.org/", _WSL,
              _BASIC + ", solvation and electrochemistry, phonons", "Compile with CMake and GSL"),
    "BigDFT": ("https://l_sim.gitlab.io/bigdft-suite/", "Linux, macOS",
               "energy, forces, large systems, exact boundary conditions for layers",
               "Compile, or use its container images"),
    "Octopus": ("https://octopus-code.org/", "Linux, macOS",
                "energy, time-dependent DFT, optical spectra, laser fields",
                "Compile with Fortran, libxc and GSL; packages for some Linux systems"),
}


def packages() -> list[dict]:
    """Return all packages; "found" is the command's path on this computer, or None."""
    rows = []
    for name, method, access, url in DFT_CODES:
        commands, inputs, outputs = FILES[name]
        documentation, systems, properties, installation = DETAILS[name]
        rows.append(
            {
                "name": name,
                "method": method,
                "access": access,
                "url": url,
                "inputs": inputs,
                "outputs": outputs,
                "documentation": documentation,
                "systems": systems,
                "properties": properties,
                "installation": installation,
                "found": next(filter(None, map(shutil.which, commands)), None),
            }
        )
    return rows
