"""Prepare VASP input templates and check input files before a run."""

import re
import warnings

import numpy as np

from tools.findings import Finding, good, problem, warning
from tools.structure_analyzer import kpoint_grid, layer, open_axes

KINDS = (
    "Relaxation",
    "Static",
    "Density of states",
    "Band structure",
    "Elastic constants",
    "Optical properties",
    "Work function",
)


def mixing(structure) -> int:
    """LMAXMIX for the elements: 6 with f electrons, 4 with d electrons, else the default 2."""
    blocks = {element.block for element in structure.composition.elements}
    return 6 if "f" in blocks else 4 if "d" in blocks else 2


def make_incar(structure, kind: str, encut: int, spin: bool, metal: bool, vdw: bool) -> str:
    """Return an INCAR template with a comment on every choice."""
    if kind not in KINDS:
        raise ValueError(f"Unknown calculation: {kind}")
    slab = layer(structure)[1] is not None
    lines = [
        f"SYSTEM = {structure.composition.reduced_formula} {kind.lower()}",
        f"ENCUT  = {encut}        # eV; confirm with a convergence test, never below ENMAX",
        "PREC   = Accurate",
        f"EDIFF  = {'1E-7' if kind == 'Elastic constants' else '1E-6'}       # eV; electronic convergence",
        "LREAL  = .FALSE.    # exact; Auto is faster for large cells",
        "LASPH  = .TRUE.     # non-spherical parts inside the atoms; same value in all runs",
    ]
    if (value := mixing(structure)) > 2:
        lines.append(f"LMAXMIX = {value}         # needed for DFT + U and for runs with ICHARG = 11")
    if kind == "Density of states":
        lines += [
            "ICHARG = 11         # keeps the charge; needs CHGCAR from a static run",
            "ISMEAR = 0          # Gaussian smearing; tetrahedra need a layer or a crystal\nSIGMA  = 0.05       # eV"
            if sum(open_axes(structure)) > 1 else
            "ISMEAR = -5         # tetrahedron method; needs a dense k-point grid",
            "NEDOS  = 3001",
            "LORBIT = 11         # DOS for each atom and orbital",
        ]
    elif kind == "Band structure":
        lines += [
            "ICHARG = 11         # keeps the charge; needs CHGCAR from a static run",
            "ISMEAR = 0          # -5 does not work with k-points on lines",
            "SIGMA  = 0.05       # eV",
            "LORBIT = 11",
        ]
    elif metal and kind in ("Relaxation", "Elastic constants"):
        lines += ["ISMEAR = 1          # for metals only", "SIGMA  = 0.1        # eV"]
    else:
        lines += ["ISMEAR = 0          # Gaussian smearing", "SIGMA  = 0.05       # eV"]
    if kind == "Relaxation":
        lines += ["IBRION = 2", "NSW    = 100", "EDIFFG = -0.01      # eV/A; largest force"]
        if slab:
            lines += [
                "ISIF   = 2          # atoms only; ISIF = 3 would also shrink the vacuum",
                "# For a and b: compare the energy at several in-plane lattice constants.",
            ]
        else:
            lines.append("ISIF   = 2          # atoms only; ISIF = 3 would also shrink the vacuum"
                         if any(open_axes(structure)) else
                         "ISIF   = 3          # atoms, cell shape and volume")
    elif kind == "Elastic constants":
        lines += [
            "IBRION = 6          # small displacements and strains; many calculations",
            "ISIF   = 3          # needed for the elastic constants",
            "NFREE  = 2",
            "POTIM  = 0.015      # step size",
            "NSW    = 1",
            "# Start from a fully relaxed structure. Test a higher ENCUT: stress converges slowly.",
        ]
        if slab:
            lines.append("# For a layer, only C11, C22, C12 and C66 have a meaning.")
    else:
        lines += ["IBRION = -1", "NSW    = 0"]
    if kind == "Optical properties":
        lines += [
            "LOPTICS = .TRUE.    # leaves out free electrons, so not enough for metals",
            "CSHIFT = 0.1",
            "NEDOS  = 3001",
            "# NBANDS = 2 to 3 times the value in OUTCAR of the static run; test convergence",
        ]
    if kind == "Work function":
        lines.append("LVHAR  = .TRUE.     # writes the electrostatic potential to LOCPOT")
    if kind == "Static":
        lines += ["LORBIT = 11", "LCHARG = .TRUE.     # CHGCAR for DOS and band structure",
                  "# LAECHG = .TRUE.   # for Bader charges", "# LELF = .TRUE.     # for the ELF"]
    if spin:
        order = " ".join(site.specie.symbol for site in structure)
        lines.append("ISPIN  = 2")
        if len(order) < 200:
            lines.append(f"# MAGMOM = one starting moment per atom, in this order: {order}")
        lines.append("# Compare several magnetic orders; one start can miss the ground state.")
    if vdw:
        lines.append("IVDW   = 12         # DFT-D3 with Becke-Johnson damping")
    if slab:
        lines.append("# If the two surfaces differ, add: LDIPOL = .TRUE. and IDIPOL = 3")
    return "\n".join(lines) + "\n"


def make_kpoints(structure, spacing: float) -> str:
    grid = " ".join(map(str, kpoint_grid(structure, spacing)))
    return f"Spacing {spacing:g} 1/A; confirm with a convergence test\n0\nGamma\n{grid}\n0 0 0\n"


def band_path(structure) -> list[list[tuple[str, tuple[float, float, float]]]]:
    """Return the connected parts of the path, each with (name, fractional coordinates)."""
    periodic = [axis for axis, empty in enumerate(open_axes(structure)) if not empty]
    if not periodic:
        raise ValueError("There is vacuum on all sides, as for a molecule. It has energy levels, but no bands.")
    if len(periodic) < 3:
        return [_flat_path(structure.lattice, periodic)]
    from pymatgen.symmetry.bandstructure import HighSymmKpath

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        path = HighSymmKpath(structure)
    turn = _own_basis(path.prim, structure)
    if turn is None:
        raise ValueError("The special points are defined for the standard primitive cell. "
                         "Download it from Structure Analysis (Cell: Primitive), repeat the "
                         "static run with it, and use it here.")
    names = {name: tuple(float(x) for x in turn @ np.array(point))
             for name, point in path.kpath["kpoints"].items()}
    return [[(name.lstrip("\\"), names[name]) for name in part] for part in path.kpath["path"]]


def _own_basis(standard, structure) -> np.ndarray | None:
    """Return the matrix that writes k-points of the standard primitive cell in the basis of this cell.

    None if this is not a primitive cell. The atoms are compared too, because a lattice can have more
    symmetry than its crystal.
    """
    if len(standard) != len(structure):
        return None
    if np.allclose(standard.lattice.matrix, structure.lattice.matrix, atol=0.01):
        return np.eye(3)
    kinds = np.array([[one.species == two.species for two in standard] for one in structure])
    for _, _, whole in structure.lattice.find_all_mappings(standard.lattice, ltol=0.002, atol=0.2):
        if abs(abs(np.linalg.det(whole)) - 1) > 0.01:
            continue
        back = np.linalg.inv(whole)
        places = structure.frac_coords @ back
        for start in standard.frac_coords:
            away = places[:, None] - places[0] - (standard.frac_coords[None] - start)
            near = np.linalg.norm((away - np.round(away)) @ standard.lattice.matrix, axis=2) < 0.05
            if ((near & kinds).sum(axis=1) == 1).all():
                return back
    return None


def make_band_kpoints(structure, points: int = 40) -> str:
    """Return a KPOINTS file with lines between the special points of the structure."""
    parts = band_path(structure)
    title = "Band structure path"
    if [name for name, _ in parts[0]] == _OBLIQUE:
        title += " of an oblique layer; the band edges can lie beside it, so compare with the DOS"
    lines = [title, str(points), "Line-mode", "Reciprocal"]
    for part in parts:
        for first, last in zip(part, part[1:], strict=False):
            for name, point in (first, last):
                x, y, z = (float(value) for value in point)
                lines.append(f"{x:11.8f} {y:11.8f} {z:11.8f}  ! {name}")
            lines.append("")
    return "\n".join(lines)


_OBLIQUE = ["Gamma", "X", "H", "Y", "Gamma"]


def _flat_path(lattice, periodic: list[int]) -> list[tuple[str, tuple[float, float, float]]]:
    """Return the path of a wire or layer whose periodic axes are the given ones."""
    if len(periodic) == 1:
        end = tuple(0.5 if axis == periodic[0] else 0.0 for axis in range(3))
        return [("Gamma", (0, 0, 0)), ("Z", end)]
    first, second = periodic
    angle = lattice.angles[3 - first - second]
    path = []
    for name, (x, y, _) in _layer_path(lattice.abc[first], lattice.abc[second], angle):
        point = [0.0, 0.0, 0.0]
        point[first], point[second] = x, y
        path.append((name, tuple(point)))
    return path


def _layer_path(a: float, b: float, gamma: float) -> list[tuple[str, tuple[float, float, float]]]:
    equal = abs(a - b) < 0.01
    start, m = ("Gamma", (0, 0, 0)), ("M", (0.5, 0, 0))
    if equal and abs(gamma - 120) < 0.1:
        return [start, m, ("K", (1 / 3, 1 / 3, 0)), start]
    if equal and abs(gamma - 60) < 0.1:
        return [start, m, ("K", (2 / 3, 1 / 3, 0)), start]
    if abs(gamma - 90) < 0.1:
        if equal:
            return [start, ("X", (0.5, 0, 0)), ("M", (0.5, 0.5, 0)), start]
        return [start, ("X", (0.5, 0, 0)), ("S", (0.5, 0.5, 0)), ("Y", (0, 0.5, 0)), start]
    # Oblique or centred: these points keep their symmetry for every angle; corners of the zone do not.
    return [start, ("X", (0.5, 0, 0)), ("H", (0.5, 0.5, 0)), ("Y", (0, 0.5, 0)), start]


def check_inputs(
    incar: str | None, kpoints: str | None, structure, potentials: list[dict]
) -> list[Finding]:
    """Check input files. Anything that is missing is skipped."""
    found: list[Finding] = []
    tags = _read_incar(incar, found) if incar is not None else None
    slab = structure is not None and layer(structure)[1] is not None
    if tags is not None:
        found += _check_incar(tags, structure, slab, potentials)
    if kpoints is not None:
        found += _check_kpoints(kpoints, slab, tags or {})
    if structure is not None and potentials:
        wanted = list(dict.fromkeys(site.specie.symbol for site in structure))
        given = [potential["element"] for potential in potentials]
        if wanted != given:
            found.append(problem(f"POTCAR has {' '.join(given)}, but POSCAR has "
                                 f"{' '.join(wanted)}. The order must be the same."))
        if len({potential["functional"] for potential in potentials}) > 1:
            found.append(problem("The POTCAR files were made for different functionals."))
    if found or incar is None:
        return found
    return [good("No common problems were found in the input files.")]


def _read_incar(text: str, found: list[Finding]) -> dict[str, str] | None:
    """Return the tags as text. Comments start with # or !, and ; separates tags."""
    tags: dict[str, str] = {}
    text = re.sub(r"\\\s*\n", " ", text)
    for line in text.splitlines():
        for part in re.split(r"[#!]", line)[0].split(";"):
            if "=" in part:
                name, value = (piece.strip() for piece in part.split("=", 1))
                if name.upper() in tags:
                    found.append(warning(f"INCAR sets {name.upper()} more than once."))
                tags.setdefault(name.upper(), value)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            from pymatgen.io.vasp import Incar

            Incar(tags).check_params()
        except (ValueError, TypeError):
            found.append(problem("INCAR has a value that could not be understood."))
    unknown = [str(w.message) for w in caught if "Cannot find" in str(w.message)]
    found += [warning(f"INCAR: {text}") for text in unknown]
    return tags


def _value(tags: dict, name: str, default: float | None = None) -> float | None:
    try:
        return float(tags[name].split()[0].replace("d", "e").replace("D", "E"))
    except (KeyError, ValueError, IndexError):
        return default


def _check_incar(tags, structure, slab: bool, potentials) -> list[Finding]:
    found = []
    steps = _value(tags, "NSW", 0)
    relaxes = steps > 0 and _value(tags, "IBRION", 0) in (1, 2, 3)
    smearing = _value(tags, "ISMEAR", 1)
    cutoff = _value(tags, "ENCUT")
    if cutoff is None:
        found.append(warning("INCAR has no ENCUT. VASP then uses the POTCAR value, so "
                             "energies of different materials cannot be compared."))
    needed = max((p["enmax"] for p in potentials if p["enmax"]), default=None)
    if cutoff is not None and needed is not None:
        if cutoff < needed:
            found.append(problem(f"ENCUT ({cutoff:g} eV) is below the recommended "
                                 f"{needed:g} eV of the POTCAR."))
        elif _value(tags, "ISIF", 2) >= 3 and relaxes and cutoff < 1.3 * needed:
            found.append(warning(f"When the cell changes, ENCUT should be about 1.3 times "
                                 f"ENMAX: {1.3 * needed:.0f} eV here."))
    if relaxes and _value(tags, "ISIF", 2) >= 3 and structure is not None and any(open_axes(structure)) and (
        "LATTICE_CONSTRAINTS" not in tags
    ):
        found.append(problem("ISIF >= 3 also relaxes the vacuum of a slab, which can "
                             "collapse. Use ISIF = 2, or a method that keeps c fixed."))
    if relaxes and smearing == -5:
        found.append(warning("ISMEAR = -5 gives inaccurate forces for metals. Use it for a "
                             "relaxation only if the material is an insulator."))
    if steps > 0 and _value(tags, "IBRION") == -1:
        found.append(warning("NSW is above 0, but IBRION = -1 keeps the atoms fixed."))
    if relaxes and _value(tags, "EDIFFG", 0) >= 0:
        found.append(warning("EDIFFG is not negative, so the relaxation stops by energy. A "
                             "negative value, e.g. -0.01, stops by force."))
    if (electronic := _value(tags, "EDIFF")) is not None and electronic > 1e-5:
        found.append(warning(f"EDIFF = {electronic:g} is loose. Use 1E-6 or smaller for "
                             "accurate forces and properties."))
    if _value(tags, "ICHARG", 0) >= 10 and steps > 0:
        found.append(problem("ICHARG >= 10 keeps the charge fixed, so atoms must not move."))
    collinear = not re.match(r"\.?T", tags.get("LNONCOLLINEAR", "F"), re.I) and not re.match(
        r"\.?T", tags.get("LSORBIT", "F"), re.I
    )
    if _value(tags, "ISPIN", 1) == 2 and "MAGMOM" not in tags:
        found.append(warning("ISPIN = 2 without MAGMOM starts from 1 Bohr magneton per atom. "
                             "Set MAGMOM to test specific magnetic orders."))
    if "MAGMOM" in tags and structure is not None and collinear:
        if (count := _count(tags["MAGMOM"])) != len(structure):
            found.append(problem(f"MAGMOM has {count} values for {len(structure)} atoms."))
    return found + _check_hubbard(tags, structure)


def _check_hubbard(tags, structure) -> list[Finding]:
    """Check the tags of DFT + U."""
    if not re.match(r"\.?T", tags.get("LDAU", "F").strip(), re.I):
        if any(tag in tags for tag in ("LDAUU", "LDAUTYPE", "LDAUL")):
            return [warning("INCAR has tags for U, but LDAU = .TRUE. is missing, so VASP uses no U.")]
        return []
    found = []
    if _value(tags, "LDAUTYPE", 2) == 3:
        found.append(warning("LDAUTYPE = 3 adds a potential to calculate U. It is not a run with U: use "
                             "LDAUTYPE = 2 for that."))
    if structure is not None:
        symbols = [site.specie.symbol for site in structure]
        # The response calculation splits one element into two species, which is not visible here.
        species = 1 + sum(a != b for a, b in zip(symbols, symbols[1:], strict=False))
        for tag in ("LDAUL", "LDAUU", "LDAUJ"):
            if tag not in tags:
                found.append(warning(f"{tag} is missing, so VASP uses its default. Set LDAUL, LDAUU and "
                                     "LDAUJ."))
            elif (count := _count(tags[tag])) != species and _value(tags, "LDAUTYPE", 2) != 3:
                found.append(problem(f"{tag} has {count} values, but POSCAR has {species} species."))
    shells = [int(word) for word in tags.get("LDAUL", "").split() if re.fullmatch(r"-?\d", word)]
    needed = {2: 4, 3: 6}.get(max(shells, default=-1), 2)
    if _value(tags, "LMAXMIX", 2) < needed:
        found.append(warning(f"LMAXMIX should be {needed} for U on these electrons. Runs with a fixed "
                             "charge density (ICHARG = 11) are wrong without it."))
    return found


def _count(values: str) -> int:
    """Count values where 4*0.5 means four values."""
    words = re.sub(r"\s*\*\s*", "*", values).split()
    return sum(int(w.split("*")[0]) if re.match(r"\d+\*", w) else 1 for w in words)


def _check_kpoints(text: str, slab: bool, tags: dict) -> list[Finding]:
    lines = [line.split("!")[0].split("#")[0].strip() for line in text.splitlines()]
    if len(lines) < 4 or lines[1].split()[:1] != ["0"] or lines[2][:1].upper() not in "GM":
        return []  # line mode, explicit lists and generated grids are not checked
    try:
        grid = [int(word) for word in lines[3].split()[:3]]
    except ValueError:
        grid = []
    if len(grid) != 3 or min(grid) < 1:
        return [problem("Line 4 of KPOINTS must have three whole numbers.")]
    found = []
    if slab and grid[2] > 1:
        found.append(warning("KPOINTS uses several points along the vacuum. One is enough."))
    if _value(tags, "ISMEAR") == -5 and grid[0] * grid[1] * grid[2] < 4:
        found.append(problem("ISMEAR = -5 needs a denser k-point grid."))
    return found
