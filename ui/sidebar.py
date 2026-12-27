"""Sidebar sections and pages, in display order."""

from collections.abc import Callable
from typing import NamedTuple

from ui import dashboard
from ui.components import planned_page
from ui.pages import projects, resources, settings, software


class Page(NamedTuple):
    title: str
    icon: str  # name from Google Material Symbols
    render: Callable[[], None]

    @property
    def slug(self) -> str:
        """Web address of the page, e.g. work-function."""
        return self.title.lower().replace(" ", "-")


def _planned(title: str, icon: str, phase: int, description: str) -> Page:
    return Page(title, icon, planned_page(title, phase, description))


SECTIONS: dict[str, list[Page]] = {
    "Overview": [Page("Dashboard", "dashboard", dashboard.render)],
    "Research": [
        _planned("AI Research Assistant", "chat", 2, "Ask questions about DFT and plan your research."),
        _planned("Literature Search", "search", 3, "Search academic papers by topic."),
        _planned("Research Paper Analyzer", "menu_book", 3, "Extract methods and results from PDF papers."),
        _planned("Materials Database", "database", 3, "Search Materials Project and JARVIS by chemical formula."),
        Page("Research Resources", "link", resources.render),
    ],
    "DFT software": [
        Page("DFT Software Center", "apps", software.render),
        _planned("VASP Workspace", "folder_open", 4, "Prepare VASP inputs and check outputs."),
        _planned("Quantum ESPRESSO Workspace", "folder_open", 4, "Prepare Quantum ESPRESSO inputs and check outputs."),
    ],
    "Structure": [
        _planned("Structure Analysis", "category", 4, "Lattice, symmetry, bonds and coordination."),
        _planned("VESTA Visualization", "view_in_ar", 4, "Prepare structures and volumetric data for VESTA."),
    ],
    "Properties": [
        _planned("Electronic Properties", "show_chart", 5, "Band structure, DOS and band gap."),
        _planned("Magnetic Properties", "explore", 5, "Magnetic moments and configurations."),
        _planned("Mechanical Properties", "compress", 5, "Elastic constants, moduli and mechanical stability."),
        _planned("Dynamical Properties", "waves", 5, "Phonon dispersion and dynamical stability."),
        _planned("Optical Properties", "light_mode", 5, "Dielectric function and derived optical spectra."),
        _planned("Transport Properties", "bolt", 5, "Conductivity, Seebeck coefficient and related properties."),
    ],
    "Energy and stability": [
        _planned("Cohesive Energy", "hub", 6, "Energy needed to separate a material into isolated atoms."),
        _planned("Formation Energy", "science", 6, "Energy relative to the elemental reference phases."),
        _planned("Surface Energy", "layers", 6, "Surface and cleavage energy from slab models."),
        _planned("Work Function", "north_east", 6, "Vacuum potential relative to the Fermi energy."),
        _planned("Charge Density", "blur_on", 6, "Charge density, Bader charges and electron localization."),
        _planned("Convergence Analysis", "trending_flat", 6, "ENCUT, k-point, energy and force convergence."),
        _planned("Thermodynamic Properties", "device_thermostat", 6, "Heat capacity, entropy and free energy."),
    ],
    "Results": [
        _planned("Material Comparison", "compare_arrows", 7, "Compare materials and the source of each result."),
        _planned("Scientific Writing", "edit_note", 8, "Drafts, LaTeX tables and equations, and references."),
    ],
    "Manage": [
        Page("Research Project Manager", "assignment", projects.render),
        Page("Settings", "settings", settings.render),
    ],
}

PAGES = [page for pages in SECTIONS.values() for page in pages]
