"""Equations that this program really uses, ready for a manuscript."""

from typing import NamedTuple


class Equation(NamedTuple):
    label: str
    latex: str
    where: str  # explanation of the symbols, in LaTeX


EQUATIONS = {
    "Cohesive energy": Equation(
        "eq:cohesive",
        r"E_\mathrm{coh} = \frac{\sum_i n_i E_i^\mathrm{atom} - E_\mathrm{total}}{N}",
        r"Here $n_i$ is the number of atoms of element $i$ in the cell, $E_i^\mathrm{atom}$ the "
        r"energy of an isolated atom, $E_\mathrm{total}$ the total energy of the cell and $N$ the "
        r"number of atoms. A positive value means that the material is bound."),
    "Formation energy": Equation(
        "eq:formation",
        r"\Delta E_f = \frac{E_\mathrm{total} - \sum_i n_i \mu_i}{N}",
        r"Here $E_\mathrm{total}$ is the total energy of the cell, $n_i$ the number of atoms of "
        r"element $i$, $\mu_i$ the energy per atom of the element in its reference phase and $N$ "
        r"the number of atoms."),
    "Surface energy": Equation(
        "eq:surface",
        r"\gamma = \frac{E_\mathrm{slab} - n E_\mathrm{bulk}}{2A}",
        r"Here $E_\mathrm{slab}$ is the energy of the slab, $E_\mathrm{bulk}$ the energy per "
        r"formula unit of the bulk, $n$ the number of formula units in the slab and $A$ the area "
        r"of one surface."),
    "Work function": Equation(
        "eq:workfunction",
        r"\Phi = V_\mathrm{vac} - E_\mathrm{F}",
        r"Here $V_\mathrm{vac}$ is the electrostatic potential in the vacuum and $E_\mathrm{F}$ "
        r"the Fermi energy."),
    "Moduli (Hill averages)": Equation(
        "eq:moduli",
        r"B = \frac{B_V + B_R}{2}, \quad G = \frac{G_V + G_R}{2}, \quad "
        r"E = \frac{9BG}{3B + G}, \quad \nu = \frac{3B - 2G}{2(3B + G)}",
        r"Here $B$, $G$ and $E$ are the bulk, shear and Young's modulus, $\nu$ is Poisson's ratio, "
        r"and $V$ and $R$ mark the Voigt and Reuss bounds."),
    "Elastic constants of a layer": Equation(
        "eq:layer",
        r"C_{ij}^\mathrm{2D} = L_z C_{ij}, \quad "
        r"Y_x^\mathrm{2D} = \frac{C_{11}^\mathrm{2D} C_{22}^\mathrm{2D} - "
        r"\left(C_{12}^\mathrm{2D}\right)^2}{C_{22}^\mathrm{2D}}",
        r"Here $L_z$ is the height of the cell, which removes the dependence on the vacuum, and "
        r"$Y_x^\mathrm{2D}$ is the in-plane Young's modulus along $x$ of a layer whose shear and "
        r"stretch are not coupled."),
    "Optical constants": Equation(
        "eq:optical",
        r"n = \sqrt{\frac{|\varepsilon| + \varepsilon_1}{2}}, \quad "
        r"k = \sqrt{\frac{|\varepsilon| - \varepsilon_1}{2}}, \quad "
        r"R = \frac{(n-1)^2 + k^2}{(n+1)^2 + k^2}, \quad \alpha = \frac{2Ek}{\hbar c}",
        r"Here $\varepsilon = \varepsilon_1 + i\varepsilon_2$ is the dielectric function, $n$ the "
        r"refractive index, $k$ the extinction coefficient, $R$ the reflectivity, $\alpha$ the "
        r"absorption coefficient and $E$ the photon energy."),
    "Vibrational free energy": Equation(
        "eq:free",
        r"F(T) = \sum_\lambda \left[ \frac{\hbar\omega_\lambda}{2} + k_\mathrm{B} T \ln\left(1 - "
        r"e^{-\hbar\omega_\lambda / k_\mathrm{B} T}\right) \right]",
        r"Here $\omega_\lambda$ is the frequency of phonon mode $\lambda$ and $T$ the "
        r"temperature. The volume is fixed (harmonic approximation)."),
    "Mobility of a 2D semiconductor": Equation(
        "eq:mobility",
        r"\mu = \frac{e\hbar^3 C^\mathrm{2D}}{k_\mathrm{B} T\, m^* m_d E_1^2}",
        r"Here $C^\mathrm{2D}$ is the elastic constant, $m^*$ the effective mass along the "
        r"transport direction, $m_d$ the mean effective mass and $E_1$ the deformation "
        r"potential."),
}
