"""Development phases, the catalogue of agents, and loading of working agents.

An agent's module (agents/<module>.py) is created in the phase that implements it,
so there are never empty modules that look functional.
"""

from dataclasses import dataclass
from importlib import import_module
from types import ModuleType

from core.config import CURRENT_PHASE

PHASES = (
    "Project foundation",
    "AI integration",
    "Literature and databases",
    "Structure and DFT software",
    "Physical properties",
    "Energy calculations",
    "Research comparison",
    "Scientific writing",
    "Final integration",
)


@dataclass(frozen=True)
class AgentInfo:
    name: str
    module: str
    pages: tuple[str, ...]  # dashboard pages where the agent appears
    phase: int
    capabilities: tuple[str, ...]


AGENTS = (
    AgentInfo(
        "Research",
        "research_agent",
        ("AI Research Assistant",),
        2,
        (
            "Explain DFT theory and computational physics",
            "Answer scientific questions",
            "Coordinate research workflows",
        ),
    ),
    AgentInfo(
        "Literature",
        "literature_agent",
        ("Literature Search", "Research Paper Analyzer", "Research Resources"),
        3,
        (
            "Search academic literature through permitted services",
            "Extract methods and results from papers",
            "Organize references and identify research gaps",
            "Interpret results with pages from uploaded books",
        ),
    ),
    AgentInfo(
        "Scientific Writing",
        "writing_agent",
        ("Scientific Writing",),
        8,
        (
            "Draft manuscript sections from actual data",
            "Prepare LaTeX equations and tables",
            "Prepare BibTeX references",
        ),
    ),
    AgentInfo(
        "VASP",
        "vasp_agent",
        ("VASP Workspace",),
        4,
        (
            "Prepare INCAR, POSCAR and KPOINTS files (never POTCAR)",
            "Read OUTCAR, OSZICAR, vasprun.xml and POTCAR metadata",
            "Identify convergence problems",
        ),
    ),
    AgentInfo(
        "Quantum ESPRESSO",
        "quantum_espresso_agent",
        ("Quantum ESPRESSO Workspace",),
        4,
        (
            "Prepare input templates",
            "Read SCF and NSCF outputs",
            "Analyze electronic structures",
        ),
    ),
    AgentInfo(
        "ABINIT",
        "abinit_agent",
        ("DFT Software Center",),
        9,
        (
            "Support ABINIT input and output analysis",
        ),
    ),
    AgentInfo(
        "GPAW",
        "gpaw_agent",
        ("DFT Software Center",),
        9,
        (
            "Support GPAW calculations and output analysis",
        ),
    ),
    AgentInfo(
        "CP2K",
        "cp2k_agent",
        ("DFT Software Center",),
        9,
        (
            "Support CP2K input and output analysis",
        ),
    ),
    AgentInfo(
        "WIEN2k",
        "wien2k_agent",
        ("DFT Software Center",),
        9,
        (
            "Document WIEN2k workflows and analyze available outputs",
        ),
    ),
    AgentInfo(
        "DFT Software",
        "dft_software_agent",
        ("DFT Software Center",),
        4,
        (
            "Identify installed software",
            "Explain differences between packages",
            "Help select a suitable package",
        ),
    ),
    AgentInfo(
        "VESTA",
        "vesta_agent",
        ("VESTA Visualization",),
        4,
        (
            "Prepare CIF, POSCAR and CONTCAR files for VESTA",
            "Prepare volumetric data for visualization",
        ),
    ),
    AgentInfo(
        "Structure",
        "structure_agent",
        ("Structure Analysis", "Lattice Scan", "Materials Toolkit"),
        4,
        (
            "Analyze lattice parameters, volume and symmetry",
            "Calculate bond distances and coordination",
            "Generate primitive cells, conventional cells and supercells",
        ),
    ),
    AgentInfo(
        "Toolkit Planner",
        "toolkit_planner",
        ("Materials Toolkit",),
        4,
        (
            "Turn a goal into commands of the Materials Toolkit",
            "Let the app check each command before the user starts it",
        ),
    ),
    AgentInfo(
        "Electronic",
        "electronic_agent",
        ("Electronic Properties",),
        5,
        (
            "Analyze band structure, DOS and PDOS",
            "Determine the band gap and metallic or semiconducting behavior",
        ),
    ),
    AgentInfo(
        "Magnetic",
        "magnetic_agent",
        ("Magnetic Properties",),
        5,
        (
            "Analyze total and atomic magnetic moments",
            "Compare magnetic configurations",
        ),
    ),
    AgentInfo(
        "Mechanical",
        "mechanical_agent",
        ("Mechanical Properties",),
        5,
        (
            "Calculate bulk, shear and Young's modulus and Poisson's ratio",
            "Assess mechanical stability",
        ),
    ),
    AgentInfo(
        "Elastic Tensor",
        "elastic_agent",
        ("Mechanical Properties",),
        5,
        (
            "Process elastic tensors",
            "Apply stability criteria for each crystal symmetry",
        ),
    ),
    AgentInfo(
        "Phonon",
        "phonon_agent",
        ("Dynamical Properties",),
        5,
        (
            "Analyze phonon dispersion and phonon DOS",
            "Identify imaginary frequencies and assess dynamical stability",
        ),
    ),
    AgentInfo(
        "Optical",
        "optical_agent",
        ("Optical Properties",),
        5,
        (
            "Analyze the dielectric function",
            "Calculate refractive index, extinction, reflectivity, absorption and energy loss",
        ),
    ),
    AgentInfo(
        "Transport",
        "transport_agent",
        ("Transport Properties",),
        5,
        (
            "Analyze conductivity, Seebeck coefficient and thermal conductivity",
            "Support Boltzmann transport workflows",
        ),
    ),
    AgentInfo(
        "Cohesive Energy",
        "cohesive_energy_agent",
        ("Cohesive Energy",),
        6,
        (
            "Calculate cohesive energy from isolated-atom energies",
            "Report energy per atom and per formula unit",
        ),
    ),
    AgentInfo(
        "Formation Energy",
        "formation_energy_agent",
        ("Formation Energy",),
        6,
        (
            "Calculate formation energy from elemental reference energies",
            "Compare structures and assess thermodynamic stability",
        ),
    ),
    AgentInfo(
        "Surface Energy",
        "surface_energy_agent",
        ("Surface Energy",),
        6,
        (
            "Calculate surface and cleavage energy",
            "Analyze slab models",
        ),
    ),
    AgentInfo(
        "Work Function",
        "work_function_agent",
        ("Work Function",),
        6,
        (
            "Calculate the work function from the vacuum potential and Fermi energy",
        ),
    ),
    AgentInfo(
        "Charge Density",
        "charge_density_agent",
        ("Charge Density",),
        6,
        (
            "Analyze charge density and charge density difference",
            "Read Bader analysis and electron localization function data",
        ),
    ),
    AgentInfo(
        "Convergence",
        "convergence_agent",
        ("Convergence Analysis",),
        6,
        (
            "Analyze ENCUT, k-point, energy and force convergence",
            "Create convergence plots",
        ),
    ),
    AgentInfo(
        "Hubbard U",
        "hubbard_agent",
        ("Hubbard U",),
        6,
        (
            "Calculate U by linear response with VASP or hp.x",
            "Prepare DFT + U in the form of Dudarev",
        ),
    ),
    AgentInfo(
        "Thermodynamics",
        "thermodynamics_agent",
        ("Thermodynamic Properties",),
        6,
        (
            "Analyze heat capacity, entropy and free energy where data permits",
        ),
    ),
    AgentInfo(
        "Material Comparison",
        "material_comparison_agent",
        ("Material Comparison",),
        7,
        (
            "Compare Sc4N3, Sc2N, Sc3N2, Sc2C, Sc3C2, Sc4C3 and other materials",
            "Separate experimental, published, database and user-calculated results",
        ),
    ),
)


def load_agent(module: str) -> ModuleType:
    """Return the module of a working agent."""
    agent = next((agent for agent in AGENTS if agent.module == module), None)
    if agent is None or agent.phase > CURRENT_PHASE:
        raise ValueError(f"Agent not available: {module}")
    return import_module(f"agents.{module}")
