"""Total and projected density of states from vasprun.xml or DOSCAR."""

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from tools import qe_files, vasp_text
from tools.findings import Finding, good, warning
from tools.vasp_reader import open_vasprun, run_settings


@dataclass
class Dos:
    energies: np.ndarray  # eV, relative to the Fermi energy
    fermi: float  # eV, as in the file
    total: dict[str, np.ndarray]  # spin -> states/eV/cell
    # element -> orbital (s, p, d, f) -> spin -> states/eV/cell
    projected: dict[str, dict[str, dict[str, np.ndarray]]]
    at_fermi: dict[str, float]  # states/eV/cell
    settings: dict = field(default_factory=dict)
    source: str = "vasprun.xml"

    @property
    def polarization(self) -> float | None:
        """(up - down) / (up + down) at the Fermi energy, or None without spin or states."""
        if len(self.at_fermi) != 2 or sum(self.at_fermi.values()) < 1e-3:
            return None
        up, down = self.at_fermi["up"], self.at_fermi["down"]
        return (up - down) / (up + down)


def read_dos(folder: Path) -> Dos:
    path = folder / "vasprun.xml"
    if not path.is_file():
        return _from_text(folder)
    data = open_vasprun(path, dos=True)
    if getattr(data, "tdos", None) is None or data.efermi is None:
        raise ValueError("vasprun.xml has no density of states.")
    fermi = float(data.efermi)
    energies = np.array(data.tdos.energies) - fermi
    total = _spins(data.tdos.densities)
    projected: dict = {}
    if data.pdos:
        complete = data.complete_dos
        for element in complete.structure.composition.elements:
            projected[element.symbol] = {
                orbital.name: _spins(dos.densities)
                for orbital, dos in complete.get_element_spd_dos(element).items()
            }
    return Dos(
        energies,
        fermi,
        total,
        projected,
        {spin: float(np.interp(0.0, energies, values)) for spin, values in total.items()},
        run_settings(data),
    )


def _from_text(folder: Path) -> Dos:
    if (folder / "DOSCAR").is_file():
        source = "DOSCAR and OUTCAR"
        run = vasp_text.read_run(folder)
        settings = run.settings
        energies, fermi, total, projected = vasp_text.read_doscar(folder, run)
    elif any(folder.glob("*.dos")):
        source, settings = "dos.x of Quantum ESPRESSO", qe_files.read_run(folder)["settings"]
        energies, fermi, total, projected = qe_files.read_dos(folder)
    else:
        raise ValueError("vasprun.xml, or DOSCAR with OUTCAR and POSCAR, or the files of dos.x with "
                         "data-file-schema.xml are needed for the density of states.")
    energies = energies - fermi
    at_fermi = {spin: float(np.interp(0.0, energies, values)) for spin, values in total.items()}
    return Dos(energies, fermi, total, projected, at_fermi, settings, source)


def _spins(densities: dict) -> dict[str, np.ndarray]:
    names = {1: "up", -1: "down"} if len(densities) == 2 else {1: "all"}
    return {names[int(spin)]: np.array(values) for spin, values in densities.items()}


def assess(dos: Dos) -> list[Finding]:
    found = []
    level = sum(dos.at_fermi.values())
    if level > 0.05:
        found.append(good(f"There are states at the Fermi energy ({level:.2f} states/eV/cell), "
                          "as in a metal."))
    else:
        found.append(good("There are almost no states at the Fermi energy. Use the band "
                          "structure for the size of the gap: broadening changes it in the DOS."))
    if (value := dos.polarization) is not None and abs(value) > 0.01:
        found.append(good(f"Spin polarization at the Fermi energy: {100 * value:.0f} %."))
    if not dos.projected:
        found.append(warning("There is no projected DOS. In VASP set LORBIT = 11; in Quantum "
                             "ESPRESSO run projwfc.x."))
    else:
        found.append(warning("Projected DOS counts states inside spheres around the atoms, so its "
                             "sum is smaller than the total DOS."))
    step = float(np.median(np.diff(dos.energies)))
    if step > 0.05:
        found.append(warning(f"The energy step is {step:.2f} eV. Use a finer grid (VASP: "
                             "NEDOS = 3001; dos.x: DeltaE = 0.01)."))
    if dos.settings.get("ISMEAR") not in (-5, -4) and (dos.settings.get("SIGMA (eV)") or 0) > 0.1:
        found.append(warning("SIGMA is above 0.1 eV, which hides details of the DOS."))
    return found


def projected_at_fermi(dos: Dos) -> dict:
    """Return element -> orbital -> spin -> states/eV/cell at the Fermi energy."""
    return {
        element: {
            orbital: {s: round(float(np.interp(0.0, dos.energies, v)), 4) for s, v in spins.items()}
            for orbital, spins in orbitals.items()
        }
        for element, orbitals in dos.projected.items()
    }
