"""Sidebar sections and pages, in display order."""

from collections.abc import Callable
from typing import NamedTuple

import streamlit as st

from ui import dashboard
from ui.pages import (
    assistant,
    charge,
    cohesive,
    comparison,
    convergence,
    dynamical,
    electronic,
    formation,
    hubbard,
    lattice,
    literature,
    magnetic,
    materials,
    mechanical,
    optical,
    overview,
    papers,
    projects,
    quantum_espresso,
    resources,
    settings,
    software,
    structure,
    surface,
    thermodynamics,
    toolkit,
    transport,
    vasp,
    vesta,
    work_function,
    writing,
)


class Page(NamedTuple):
    title: str
    icon: str  # name from Google Material Symbols
    render: Callable[[], None]

    @property
    def slug(self) -> str:
        """Web address of the page, e.g. work-function."""
        return self.title.lower().replace(" ", "-")


SECTIONS: dict[str, list[Page]] = {
    "Overview": [
        Page("Dashboard", "dashboard", dashboard.render),
        Page("Calculation Overview", "checklist", overview.render),
        Page("Materials Toolkit", "construction", toolkit.render),
    ],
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
        Page("Hubbard U", "tune", hubbard.render),
    ],
    "Structure": [
        Page("Structure Analysis", "category", structure.render),
        Page("Lattice Scan", "straighten", lattice.render),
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
        Page("Cohesive Energy", "hub", cohesive.render),
        Page("Formation Energy", "science", formation.render),
        Page("Surface Energy", "layers", surface.render),
        Page("Work Function", "north_east", work_function.render),
        Page("Charge Density", "blur_on", charge.render),
        Page("Convergence Analysis", "trending_flat", convergence.render),
        Page("Thermodynamic Properties", "device_thermostat", thermodynamics.render),
    ],
    "Results": [
        Page("Material Comparison", "compare_arrows", comparison.render),
        Page("Scientific Writing", "edit_note", writing.render),
    ],
    "Manage": [
        Page("Research Project Manager", "assignment", projects.render),
        Page("Settings", "settings", settings.render),
    ],
}

PAGES = [page for pages in SECTIONS.values() for page in pages]


def show_page() -> None:
    """Draw the sidebar and the chosen page."""
    sections = {
        section: [
            st.Page(
                page.render,
                title=page.title,
                icon=f":material/{page.icon}:",
                url_path=page.slug,
                default=page.title == "Dashboard",
            )
            for page in pages
        ]
        for section, pages in SECTIONS.items()
    }
    # Pages need these objects to link to each other.
    st.session_state["pages"] = {page.title: page for pages in sections.values() for page in pages}
    st.navigation(sections, expanded=True).run()
