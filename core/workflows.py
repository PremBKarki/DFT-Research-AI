"""The workflows themselves: which facts are collected and which agents receive them."""

import re

from core.software_registry import packages
from core.workflow_manager import Task
from tools import energies, materials_database
from tools.calculation_summary import Summary, relative_energies
from tools.literature_search import Paper
from tools.material_comparison import PROPERTIES

# group of properties -> agent that knows it
_SPECIALISTS = {
    "Crystal structure": "structure_agent",
    "Electronic": "electronic_agent",
    "Magnetic": "magnetic_agent",
    "Mechanical": "mechanical_agent",
    "Phonons": "phonon_agent",
    "Optical": "optical_agent",
}
MAX_ENTRIES, MAX_PAPERS = 25, 12

_REVIEW = ("Report on these results from the point of view of your field: what they show, whether "
           "they can be trusted, and what is missing. Use at most 200 words. The researcher's "
           "question to the whole team is: ")


def calculation_facts(summaries: list[Summary]) -> dict:
    relative, checks = relative_energies(summaries)
    return {
        "calculations": [
            {
                "name": s.name, "formula": s.formula, "form": s.form, "method": s.method,
                "code": s.code or None,
                "results": [
                    {"property": key, "value": value, "unit": PROPERTIES[key].unit,
                     "note": s.notes.get(key, "")}
                    for key, value in s.values.items()
                ],
                "total_energy": energies.facts(s.total) if s.total else None,
                "findings": [f.text for f in s.findings],
            }
            for s in summaries
        ],
        "energy_above_lowest_meV_per_atom": relative or None,
        "energy_comparison_checks": [f.text for f in checks],
    }


def calculation_agents(summaries: list[Summary]) -> list[str]:
    """Return the agents whose field appears in the results."""
    groups = {PROPERTIES[key].group for s in summaries for key in s.values}
    chosen = ["vasp_agent"] if any(s.total for s in summaries) else []
    if any(s.code == "Quantum ESPRESSO" for s in summaries):
        chosen.append("quantum_espresso_agent")
    chosen += [module for group, module in _SPECIALISTS.items() if group in groups]
    if len(summaries) > 1:
        chosen.append("material_comparison_agent")
    return chosen


def calculation_tasks(facts: dict, modules: list[str], goal: str) -> list[Task]:
    return [Task(module, _REVIEW + goal, facts) for module in modules]


def study_facts(
    formula: str, computer: str, found: materials_database.SearchResult, service: str,
    papers: list[Paper],
) -> dict:
    """Facts for planning. Entries closest to the convex hull come first."""
    entries = sorted(found.materials,
                     key=lambda m: (m.hull_distance is None, m.hull_distance or 0.0))
    usable = [p for p in papers if not p.retracted][:MAX_PAPERS]
    return {
        "material": formula,
        "computer": computer,
        "database_entries": [
            {
                "source": m.source, "entry": m.entry, "kind": m.kind, "method": m.method,
                "space_group": m.space_group, "a_angstrom": m.a, "b_angstrom": m.b,
                "c_angstrom": m.c, "atoms_in_cell": m.atoms,
                "formation_energy_eV_per_atom": m.formation_energy,
                "energy_above_hull_eV_per_atom": m.hull_distance, "band_gap_eV": m.band_gap,
            }
            for m in entries[:MAX_ENTRIES]
        ],
        "database_problems": found.problems,
        "database_entries_left_out": max(0, len(entries) - MAX_ENTRIES),
        "paper_search": service,
        "papers": [
            {"number": n, "title": p.title, "authors": p.authors[:200], "year": p.year,
             "journal": p.venue, "doi": p.doi, "abstract": p.abstract[:2500] or None}
            for n, p in enumerate(usable, start=1)
        ],
    }


def package_facts() -> list[dict]:
    """The package list. The path on this computer stays private."""
    return [row | {"found": row["found"] is not None} for row in packages()]


def study_tasks(facts: dict, goal: str) -> list[Task]:
    databases = {key: value for key, value in facts.items() if key != "papers"}
    literature = {key: facts[key] for key in ("material", "paper_search", "papers")}
    tasks = [
        Task("material_comparison_agent",
             "Describe the known phases of this material in the database entries, which one to "
             "start from, and what the databases do not cover, such as single layers. The "
             f"researcher's goal is: {goal}", databases),
        Task("dft_software_agent",
             "Which package suits this study on the stated computer, and why? The researcher's "
             f"goal is: {goal}",
             {"material": facts["material"], "computer": facts["computer"],
              "packages": package_facts()}),
    ]
    if facts["papers"]:
        tasks.insert(1, Task("literature_agent", goal, literature))
    return tasks


def study_references(facts: dict) -> list[str]:
    return [
        f"[{p['number']}] {p['authors'] or 'Unknown authors'}, {p['title']}, "
        f"{p['journal'] or 'no journal'} ({p['year'] or 'no year'})"
        + (f", doi:{p['doi']}" if p["doi"] else "")
        for p in facts.get("papers", [])
    ]


def unknown_references(text: str, facts: dict) -> list[str]:
    """Return citations such as [15] that are not in the list of papers."""
    if "papers" not in facts:
        return []
    known = {p["number"] for p in facts["papers"]}
    wrong = []
    for group in re.findall(r"\[(\d+(?:\s*[,–-]\s*\d+)*)\](?!\()", text):
        for part in group.split(","):
            first, _, second = part.replace("–", "-").partition("-")
            numbers = range(int(first), min(int(second or first), int(first) + 100) + 1)
            wrong += [f"[{n}]" for n in numbers if n not in known]
    return list(dict.fromkeys(wrong))
