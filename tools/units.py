"""Convert units that are common in DFT work. Constants: CODATA, from SciPy."""

import re
from functools import cache

# Other ways to write or say each unit, in small letters.
_ALIASES = {
    "eV": "ev, electron volt, electronvolt",
    "meV": "mev, milli electron volt, millielectronvolt, millielectron volt",
    "Ry": "ry, rydberg", "Ha": "ha, hartree", "J": "j, joule",
    "kJ/mol": "kj/mol, kilojoule per mole, kilojoule per mol",
    "kcal/mol": "kcal/mol, kilocalorie per mole, kilocalorie per mol",
    "cm⁻¹": "cm-1, cm^-1, cm⁻¹, 1/cm, wavenumber, inverse centimeter, inverse centimetre",
    "THz": "thz, terahertz", "K": "k, kelvin",
    "Å": "å, a, angstrom, ångström", "nm": "nm, nanometer, nanometre", "pm": "pm, picometer, picometre",
    "bohr": "bohr, a0",
    "GPa": "gpa, gigapascal", "kbar": "kbar, kilobar", "bar": "bar", "atm": "atm, atmosphere",
    "Pa": "pa, pascal", "eV/Å³": "ev/å³, ev/å3, ev/a3, ev/å^3, ev/a^3",
    "J/m²": "j/m2, j/m², j/m^2, joule per square meter, joule per square metre",
    "eV/Å²": "ev/å², ev/å2, ev/a2, ev/a^2, ev/å^2", "meV/Å²": "mev/å², mev/å2, mev/a2, mev/a^2",
    "eV/Å": "ev/å, ev/a, electron volt per angstrom", "Ry/bohr": "ry/bohr", "Ha/bohr": "ha/bohr, hartree/bohr",
}
_NAMES = {name: unit for unit, names in _ALIASES.items() for name in names.split(", ")}


@cache
def tables() -> dict[str, dict[str, float]]:
    """Return the size of every unit in SI units, for each kind of quantity."""
    from scipy import constants as c

    ev, bohr = c.e, c.physical_constants["Bohr radius"][0]
    rydberg = c.physical_constants["Rydberg constant times hc in J"][0]
    angstrom = 1e-10
    return {
        # Per particle. Kelvin, cm⁻¹ and THz stand for kT, hc/λ and hν.
        "Energy": {"eV": ev, "meV": ev / 1000, "Ry": rydberg, "Ha": 2 * rydberg, "J": 1.0,
                   "kJ/mol": 1000 / c.N_A, "kcal/mol": 4184 / c.N_A, "cm⁻¹": 100 * c.h * c.c,
                   "THz": 1e12 * c.h, "K": c.k},
        "Length": {"Å": angstrom, "nm": 1e-9, "pm": 1e-12, "bohr": bohr},
        "Pressure": {"GPa": 1e9, "kbar": 1e8, "bar": 1e5, "atm": c.atm, "Pa": 1.0,
                     "eV/Å³": ev / angstrom**3},
        "Surface energy": {"J/m²": 1.0, "eV/Å²": ev / angstrom**2, "meV/Å²": ev / angstrom**2 / 1000},
        "Force": {"eV/Å": ev / angstrom, "Ry/bohr": rydberg / bohr, "Ha/bohr": 2 * rydberg / bohr},
    }


def find(text: str) -> str | None:
    """Return the unit with this name, or None."""
    text = " ".join(text.split())
    if text in _ALIASES:
        return text  # keeps eV and meV apart from other spellings
    text = text.lower()
    return _NAMES.get(text) or _NAMES.get(re.sub(r"s\b", "", text))


def convert(value: float, first: str, second: str) -> float:
    for sizes in tables().values():
        if first in sizes and second in sizes:
            return value * sizes[first] / sizes[second]
    raise ValueError(f"{first} and {second} measure different quantities.")
