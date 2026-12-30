"""Lattice scan, overview of all calculations, and backup."""

import io
import sqlite3
import zipfile

import numpy as np
import pytest

from database import backup, db
from tests.test_dft_pages import _open
from tests.test_energy import outcar, text
from tests.test_property_pages import _dataset
from tools import lattice_scan
from tools.energies import Total

EV_A3_TO_GPA = 160.2176634


def birch(volume, e0, v0, b0, slope):
    """The usual form of the third-order Birch-Murnaghan equation; b0 in eV per cubic angstrom."""
    s = (v0 / volume) ** (2 / 3)
    return e0 + 9 * v0 * b0 / 16 * ((s - 1) ** 3 * slope + (s - 1) ** 2 * (6 - 4 * s))


def crystal(a, energy, c=None, **options):
    cell = [[a, 0, 0], [0, a, 0], [0, 0, c or a]]
    return Total(f"a_{a:.3f}", {"Sc": 1, "N": 1}, energy, lattice=cell, grid=(8, 8, 8), **options)


def test_bulk_scan_returns_the_exact_parameters():
    sizes = np.linspace(4.3, 4.7, 9)
    runs = [crystal(a, birch(a**3, -18.0, 4.5**3, 200 / EV_A3_TO_GPA, 4.2)) for a in sizes]
    scan = lattice_scan.analyze(runs[::-1])
    assert scan.dimensions == 3 and scan.unit == "GPa"
    assert scan.a0 == pytest.approx(4.5, abs=1e-5)
    assert scan.e0 == pytest.approx(-18.0, abs=1e-6)
    assert scan.modulus == pytest.approx(200, rel=1e-4)
    assert scan.residual < 1e-3


def test_layer_scan_gives_the_stiffness_per_length():
    # E = E0 + K/2 (A - A0)^2 / A0 has the stiffness K at A0.
    # A parabola is not a Birch-Murnaghan curve, so the two agree only close to the minimum.
    area, stiffness = 3.2**2, 150 / 16.02176634
    runs = [crystal(a, -18 + stiffness / 2 * (a * a - area) ** 2 / area, c=20.0)
            for a in np.linspace(3.18, 3.22, 9)]
    scan = lattice_scan.analyze(runs)
    assert scan.dimensions == 2 and scan.unit == "N/m"
    assert scan.a0 == pytest.approx(3.2, abs=1e-4)
    assert scan.modulus == pytest.approx(150, rel=1e-3)


def test_scan_uses_the_sizes_near_the_minimum_and_warns():
    def energy(a):
        return birch(a**3, -18.0, 4.5**3, 1.2, 4.2)

    runs = [crystal(a, energy(a), ionic_steps=0) for a in np.linspace(3.9, 5.1, 13)]
    scan = lattice_scan.analyze(runs, 5)
    assert scan.used.sum() == 5 and len(scan.a) == 13
    assert "not relaxed at each size" in text(scan.findings, "warning")
    runs[6].energy -= 0.05  # as if the magnetic state changed at one size
    assert "The fit misses" in text(lattice_scan.analyze(runs, 10).findings, "warning")
    runs[3].grid = (4, 4, 4)
    assert "k-point grid differs" in text(lattice_scan.analyze(runs, 10).findings, "problem")


def test_scan_refuses_wrong_input():
    sizes = np.linspace(4.3, 4.7, 9)
    good = [crystal(a, (a - 4.5) ** 2) for a in sizes]
    cases = {
        "at least 5": good[:4],
        "edge of the scan": good[:5],
        "same lattice constant": [*good, crystal(4.5, 0.0)],
        "same in all runs": [crystal(4.5, i, c=5.0 + i) for i in range(5)],
        "shape of the cell jumps": [crystal(a, (a - 4.5) ** 2, c=5 + i % 2) for i, a in enumerate(sizes)],
    }
    for message, runs in cases.items():
        with pytest.raises(ValueError, match=message):
            lattice_scan.analyze(runs)
    good[2].lattice[1] = [0.5, 4.4, 0]
    with pytest.raises(ValueError, match="shape"):
        lattice_scan.analyze(good)


def test_lattice_page_leaves_out_an_unfinished_run(database):
    assert _open("lattice").info
    root = database.parent / "calculations" / "ScN" / "scan"
    for i in range(7):
        a = 3.1 + 0.03 * i
        outcar(root / f"{a:.2f}", {"Sc": 1, "N": 1}, -18 + 5 * (a - 3.19) ** 2, a=a)
    (root / "3.40").mkdir()
    (root / "3.40" / "OUTCAR").write_text(" vasp.6.4.2\n")
    app = _open("lattice")
    assert not app.exception
    assert any("3.40" in item.value for item in app.error)
    values = _dataset(app).set_index("Quantity")["Value"]
    assert float(values["Equilibrium lattice constant a"]) == pytest.approx(3.19, abs=1e-3)
    app.multiselect[0].set_value(app.multiselect[0].value[:3]).run()
    assert not app.exception and any("at least 5" in item.value for item in app.info)


def test_overview_shows_which_calculations_need_attention(database):
    assert _open("overview").info
    root = database.parent / "calculations"
    outcar(root / "good", {"N": 2, "Sc": 2}, -36.0)
    outcar(root / "stopped", {"Sc": 1, "N": 1}, -17.0)
    file = root / "stopped" / "OUTCAR"
    file.write_text(file.read_text().split(" General timing")[0])
    (root / "empty").mkdir()
    (root / "empty" / "OUTCAR").write_text(" vasp.6.4.2\n")
    app = _open("overview")
    assert not app.exception
    assert [metric.value for metric in app.metric] == ["3", "1", "2"]
    table = _dataset(app, "State").set_index("Calculation")
    assert table["State"].to_dict() == {
        "good": "OK", "stopped": "Did not finish", "empty": "OUTCAR has no total energy."}
    assert table["Material"]["good"] == "ScN"
    assert table["Energy (eV per f.u.)"]["good"] == pytest.approx(-18)
    app.toggle[0].set_value(True).run()
    assert "good" not in _dataset(app, "State")["Calculation"].tolist()


def test_backup_can_be_restored(database, tmp_path):
    db.add_project(database, "Sc4N3")
    for name in ("books/a.pdf", "jobs/x/INCAR", "jobs/x/POTCAR", "calculations/big/OUTCAR"):
        file = database.parent / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(name)
    with zipfile.ZipFile(io.BytesIO(backup.create(database))) as archive:
        assert set(archive.namelist()) == {database.name, "books/a.pdf", "jobs/x/INCAR"}
        archive.extractall(tmp_path / "restored")
    restored = tmp_path / "restored" / database.name
    assert db.list_projects(restored)[0]["name"] == "Sc4N3"
    connection = sqlite3.connect(restored)
    assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    connection.close()


def test_settings_offer_the_backup():
    app = _open("settings")
    assert not app.exception
    assert any(item.value == "Backup" for item in app.header)
