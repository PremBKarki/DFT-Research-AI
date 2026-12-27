"""Sidebar sections and pages, in display order."""

from collections.abc import Callable
from typing import NamedTuple

from ui import dashboard
from ui.components import planned_page
from ui.pages import (
    assistant,
    dynamical,
    electronic,
    literature,
    magnetic,
    materials,
    mechanical,
    optical,
    papers,
    projects,
    quantum_espresso,
    resources,
    settings,
    software,
    structure,
    transport,
    vasp,
    vesta,
)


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
        Page("AI Research Assistant", "chat", assistant.render),
        Page("Literature Search", "search", literature.render),
        Page("Research Paper Analyzer", "menu_book", papers.render),
        Page("Materials Database", "database", materials.render),
        Page("Research Resources", "link", resources.render),
    ],
    "DFT software": [
        Page("DFT Software Center", "apps", software.render),
        Page("VASP Workspace", "folder_open", vasp.render),
        Page("Quantum ESPRESSO Workspace", "folder_open", quantum_espresso.render),
    ],
    "Structure": [
        Page("Structure Analysis", "category", structure.render),
        Page("VESTA Visualization", "view_in_ar", vesta.render),
    ],
    "Properties": [
        Page("Electronic Properties", "show_chart", electronic.render),
        Page("Magnetic Properties", "explore", magnetic.render),
        Page("Mechanical Properties", "compress", mechanical.render),
        Page("Dynamical Properties", "waves", dynamical.render),
        Page("Optical Properties", "light_mode", optical.render),
        Page("Transport Properties", "bolt", transport.render),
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
