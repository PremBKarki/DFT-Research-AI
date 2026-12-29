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
    on_path: bool = False  # the k-points lie on lines, as for a band structure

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
    _check_steps(energies, total, data.parameters.get("NSW") or 0, data.parameters.get("NELECT"))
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
        on_path=getattr(data.kpoints.style, "name", "").lower().startswith("line"),
    )


def _from_text(folder: Path) -> Dos:
    if (folder / "DOSCAR").is_file():
        source = "DOSCAR and OUTCAR"
        run = vasp_text.read_run(folder)
        settings = run.settings
        on_path = vasp_text.line_mode(folder)
        energies, fermi, total, projected = vasp_text.read_doscar(folder, run)
        _check_steps(energies - fermi, total, run.steps, run.electrons)
    elif any(folder.glob("*.dos")):
        source, run = "dos.x of Quantum ESPRESSO", qe_files.read_run(folder)
        settings, on_path = run["settings"], run["is_path"]
        energies, fermi, total, projected = qe_files.read_dos(folder)
    else:
        raise ValueError("vasprun.xml, or DOSCAR with OUTCAR and POSCAR, or the files of dos.x with "
                         "data-file-schema.xml are needed for the density of states.")
    energies = energies - fermi
    at_fermi = {spin: float(np.interp(0.0, energies, values)) for spin, values in total.items()}
    return Dos(energies, fermi, total, projected, at_fermi, settings, source, on_path)


def _check_steps(energies: np.ndarray, total: dict, steps: float, electrons: float | None) -> None:
    """Refuse the DOS of a relaxation: VASP divides it by the largest number of steps, NSW."""
    if steps <= 1 or not electrons:
        return
    filled = np.where(energies <= 0, sum(total.values()), 0.0)
    if (counted := float(np.trapezoid(filled, energies))) < 0.5 * electrons:
        raise ValueError(
            f"This run moves atoms (NSW = {steps:g}). VASP then divides the density of states by NSW: it "
            f"adds up to {counted:.1f} instead of {electrons:g} electrons here. Use the DOS of a static "
            "run (NSW = 0) of the relaxed structure.")


def _spins(densities: dict) -> dict[str, np.ndarray]:
    names = {1: "up", -1: "down"} if len(densities) == 2 else {1: "all"}
    return {names[int(spin)]: np.array(values) for spin, values in densities.items()}


def gap_beside_fermi(dos: Dos) -> tuple[float, float] | None:
    """Return the ends of an empty energy range that starts or ends close to the Fermi energy.

    VASP often places the Fermi energy at a band edge of a semiconductor. Smearing then gives
    states at this energy, although the material is not a metal.
    """
    empty = sum(dos.total.values()) < 0.01
    reach = max(0.3, 3 * abs(dos.settings.get("SIGMA (eV)") or 0))
    edges = np.flatnonzero(np.diff(np.concatenate([[0], empty.astype(int), [0]])))
    for start, end in zip(edges[::2], edges[1::2] - 1, strict=True):
        low, high = float(dos.energies[start]), float(dos.energies[end])
        inside = start > 0 and end < len(empty) - 1  # not the empty ends of the energy range
        if inside and high - low >= 0.1 and min(abs(low), abs(high)) <= reach:
            return low, high
    return None


def assess(dos: Dos) -> list[Finding]:
    found = []
    level = sum(dos.at_fermi.values())
    beside = gap_beside_fermi(dos)
    if level > 0.05 and beside:
        found.append(warning(f"The Fermi energy lies next to an empty range from {beside[0]:.2f} to "
                             f"{beside[1]:.2f} eV. VASP often places it at a band edge of a "
                             "semiconductor, and smearing then shows states there. The DOS cannot "
                             "tell whether this is a metal: use the gap from the band structure."))
    elif level > 0.05:
        found.append(good(f"There are states at the Fermi energy ({level:.2f} states/eV/cell), "
                          "as in a metal."))
    else:
        found.append(good("There are almost no states at the Fermi energy. Use the band "
                          "structure for the size of the gap: broadening changes it in the DOS."))
    if (value := dos.polarization) is not None and abs(value) > 0.01:
        found.append(good(f"Spin polarization at the Fermi energy: {100 * value:.0f} %."))
    if dos.on_path:
        found.append(warning("The k-points of this run lie on lines, as for a band structure. Its DOS and "
                             "Fermi energy are not those of the crystal. Use a run with a regular, "
                             "dense k-point grid."))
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
