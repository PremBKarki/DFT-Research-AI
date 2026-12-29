"""Workflows of several agents, against the simulated server or a stand-in."""

import json
import threading

import pytest
from streamlit.testing.v1 import AppTest

from core import workflow_manager, workflows
from core.llm import Completion, LLMError
from core.workflow_manager import Outcome, Task
from database import db, manuscripts, results
from database import workflows as saved
from tests.test_codes import LAYER
from tests.test_energy import outcar
from tools import literature_search, material_comparison, materials_database
from tools.calculation_summary import collect
from tools.dft_facts import for_question
from tools.literature_search import Paper
from tools.materials_database import Material, SearchResult
from tools.number_check import input_problems, unknown_numbers, wrong_signs
from tools.web import ServiceError


class Stand:
    """Answers with 7.5, which is in no facts, and fails for chosen roles."""

    def __init__(self, fail=()):
        self.fail, self.calls, self.lock = fail, [], threading.Lock()

    def stream(self, system, messages):
        with self.lock:
            self.calls.append((system, messages[0]["content"]))
        if any(word in system for word in self.fail):
            raise LLMError("No credit.")
        yield "The gap is 1.23 eV, not 7.5 eV."
        yield Completion("model", 1, 1, False)


TASKS = [Task("electronic_agent", "Report", {"gap": 1.2345}),
         Task("magnetic_agent", "Report", {"gap": 1.2345})]


def test_reports_are_combined_and_unknown_numbers_marked():
    provider, steps = Stand(), []
    outcome = Outcome("What now?", {"gap": 1.2345})
    workflow_manager.run(provider, outcome, TASKS, steps.append)
    assert [r.agent for r in outcome.reports] == ["Electronic", "Magnetic"]
    assert outcome.reports[0].unknown == outcome.summary.unknown == ["7.5"]
    system, content = provider.calls[-1]
    assert system.startswith("You coordinate a team")
    assert '"Electronic"' in content and content.endswith("What now?")
    assert steps[-1] == "Research Agent: ready"


def test_one_failing_agent_does_not_stop_the_others():
    provider = Stand(fail=["magnet"])
    outcome = Outcome("What now?", {})
    workflow_manager.run(provider, outcome, TASKS)
    assert [bool(r.error) for r in outcome.reports] == [False, True]
    assert "without a report: Magnetic" in provider.calls[-1][1]
    text = workflow_manager.to_markdown("Title", "2026-12-27", outcome.as_dict())
    assert "No report: No credit." in text


def test_nothing_is_combined_if_every_agent_fails():
    provider = Stand(fail=[""])
    outcome = Outcome("What now?", {})
    workflow_manager.run(provider, outcome, TASKS)
    assert outcome.summary is None and len(provider.calls) == 2


def test_finished_reports_survive_an_interruption():
    outcome = Outcome("What now?", {})

    def leave(text):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        workflow_manager.run(Stand(), outcome, TASKS, leave)
    assert outcome.reports and outcome.summary is None


@pytest.mark.parametrize(
    ("answer", "found"),
    [
        ("The gap is 0.51 eV or 513 meV.", []),  # 0.5134
        ("E = -7,236.2 Ry", []),
        ("Sc$_2$C and Sc4N3 in 2D with HSE06, see [15]", []),
        ("Use 3 layers and a 12 x 12 x 1 grid", []),
        ("```\nENCUT = 520\n```", []),
        ("Raise ENCUT to 520 eV", ["520"]),
        ("The gap is 0.52 eV", ["0.52"]),
        ("\n\n*Written by claude-opus-5-6.*", []),
    ],
)
def test_unknown_numbers(answer, found):
    assert unknown_numbers(answer, '{"gap": 0.5134, "energy": -7236.20221}') == found


@pytest.mark.parametrize(
    ("answer", "found"),
    [
        ("The formation energy is -0.35 eV/atom.", []),
        ("The formation energy is $-0.35$ or −352 meV.", []),
        ("The formation energy is 0.35 eV/atom.", ["0.35"]),
        ("| Formation energy | 352 meV |", ["352"]),
        ("The gap is -1.20 eV.", ["-1.20"]),
        ("The gap is minus 1.2 eV.", ["-1.2"]),
        ("E = - 1.2 eV", ["-1.2"]),
        # Right, although the sign is not written
        ("It lies 0.35 eV/atom below the elements.", []),
        ("The energy is lowered by 0.35 eV.", []),
        ("Its magnitude is 0.35 eV.", []),
        # A dash that is not a minus sign
        ("- 1.2 eV is the gap", []),
        ("Between 0.35-1.2 eV or 0.35 – 1.2 eV below zero", []),
        ("With PBE-1.2 and ± 0.35", []),
        # Both signs are known, or the number is in no data
        ("The moments are 2.5 and -2.5.", []),
        ("The gap is -7.7 eV.", []),
        # The word "below" in another sentence does not count.
        ("It is below. The formation energy is 0.35 eV.", ["0.35"]),
    ],
)
def test_wrong_signs(answer, found):
    known = '{"formation": -0.352, "gap": 1.2, "moments": [2.5, -2.5], "date": "2026-12-29"}'
    assert wrong_signs(answer, known) == found


def test_dates_and_exponents_are_not_negative_facts():
    assert wrong_signs("In 29 runs with 15 atoms", "2026-12-29, run-15") == []
    assert wrong_signs("The strain is 0.02", '{"strain": 2e-2}') == []


def test_reports_name_wrong_signs():
    outcome = Outcome("Is it stable?", {"energy": -7.5})
    workflow_manager.run(Stand(), outcome, [Task("structure_agent", "Is it?", {"energy": -7.5})])
    assert outcome.reports[0].signs == outcome.summary.signs == ["7.5"]
    assert outcome.reports[0].unknown == ["1.23"]


def test_unit_prefixes_count_only_with_a_unit():
    known = '{"a": 3.2, "gap": 0.32}'
    assert unknown_numbers("The gap is 320 meV, 32 % of the total.", known) == []
    assert unknown_numbers("It has 320 atoms in 32 cells.", known) == ["320", "32"]


def test_incar_of_the_ai_is_checked():
    bad = "Use:\n```\nENCUT = 520\nISMEAR = -5\nIBRION = 2\nNSW = 50\nEDIFFG = -0.01\n```"
    assert any("inaccurate forces" in text for text in input_problems(bad))
    assert input_problems("```\nENCUT = 520\nISMEAR = 0\nSIGMA = 0.05\n```\n```\n&SYSTEM\n```") == []


def test_checked_facts_follow_the_question():
    assert "tetrahedron" in for_question("What does ISMEAR = -5 do?")
    assert "Dudarev" not in for_question("What does ISMEAR = -5 do?")
    assert for_question("Hello") == ""


def _calculations(database):
    for name in ("Sc2N", "Sc2N-b"):
        folder = database.parent / "calculations" / name
        outcar(folder, {"Sc": 2, "N": 1}, -10.5)
        (folder / "POSCAR").write_text(LAYER)
    return [collect(database.parent / "calculations" / n, n) for n in ("Sc2N", "Sc2N-b")]


def test_agents_follow_from_the_results(database):
    summaries = _calculations(database)
    chosen = workflows.calculation_agents(summaries)
    assert chosen[0] == "vasp_agent" and chosen[-1] == "material_comparison_agent"
    assert "structure_agent" in chosen and "phonon_agent" not in chosen
    facts = workflows.calculation_facts(summaries)
    assert facts["calculations"][0]["total_energy"]["energy_eV_per_cell"] == -10.5


ENTRY = Material("JARVIS", "JVASP-1", "https://example.org", "bulk", "OptB88vdW", "R-3m",
                 3.3, 3.3, 18.0, 3, -0.5, 0.0, 0.0)
PAPER = Paper("Sc2N layers", "A. Author", 2024, "Journal", "10.1/x", "https://doi.org/10.1/x", 3,
              "We study Sc2N.", False)


def _facts():
    withdrawn = Paper("Withdrawn", "", 2020, "", "", "", None, "", True)
    return workflows.study_facts("Sc2N", "Laptop", SearchResult([ENTRY], []), "OpenAlex",
                                 [withdrawn, PAPER])


def test_study_facts_and_citations():
    facts = _facts()
    assert [p["title"] for p in facts["papers"]] == ["Sc2N layers"]
    assert workflows.study_references(facts)[0].startswith("[1] A. Author, Sc2N layers")
    assert workflows.unknown_references("Known [1], unknown [2] and [1-3].", facts) == ["[2]", "[3]"]
    modules = [t.module for t in workflows.study_tasks(facts, "Is it magnetic?")]
    assert modules == ["material_comparison_agent", "literature_agent", "dft_software_agent"]
    facts["papers"] = []
    assert len(workflows.study_tasks(facts, "goal")) == 2


def test_installation_paths_are_not_sent():
    assert all(isinstance(row["found"], bool) for row in workflows.package_facts())


def _open(workflow=None):
    def page():
        from ui.pages import assistant

        assistant.render()

    app = AppTest.from_function(page, default_timeout=60).run()
    app.radio(key="assistant_view").set_value("Workflows").run()
    return app.selectbox(key="workflow").select(workflow).run() if workflow else app


def _press(app, label):
    next(b for b in app.button if b.label.startswith(label)).click()
    return app.run()


def test_calculation_workflow_on_the_page(claude, database):
    _calculations(database)
    app = _open()
    app.multiselect(key="wf_folders").select("Sc2N").run()
    app = _press(app, "Read the folders")
    assert not app.exception
    assert not claude.requests  # nothing is sent before the user agrees
    app = _press(app, "Ask the agents")
    assert not app.exception
    chosen = app.multiselect[1].value
    assert len(claude.requests) == len(chosen) + 1
    assert len(saved.titles(database)) == 1
    title, _, outcome = saved.load(database, 1)
    assert title == "Calculations: Sc2N" and outcome["summary"]["text"]
    app = _open("Earlier results")
    assert app.subheader[0].value == "Calculations: Sc2N"


def test_study_workflow_on_the_page(claude, database, monkeypatch):
    monkeypatch.setattr(materials_database, "search", lambda f: SearchResult([ENTRY], []))
    monkeypatch.setattr(literature_search, "search", lambda q, key="": ("OpenAlex", [PAPER]))
    app = _open("Plan a study")
    app.text_input(key="wf_formula").set_value("Sc2N")
    app.text_input(key="wf_topic").set_value("Sc2N").run()
    app = _press(app, "Search databases")
    app.text_area(key="wf_goal").set_value("Is it magnetic?").run()
    app = _press(app, "Ask the agents")
    assert not app.exception
    assert len(claude.requests) == 4
    assert list(saved.titles(database).values())[0].startswith("Study plan: Sc2N")


def test_study_goes_on_without_papers_and_without_key(monkeypatch):
    def down(query, key=""):
        raise ServiceError("Crossref cannot be reached.")

    monkeypatch.setattr(materials_database, "search", lambda f: SearchResult([ENTRY], []))
    monkeypatch.setattr(literature_search, "search", down)
    app = _open("Plan a study")
    app.text_input(key="wf_formula").set_value("Sc2N")
    app.text_input(key="wf_topic").set_value("Sc2N").run()
    app = _press(app, "Search databases")
    assert not app.exception
    assert "Crossref cannot be reached" in app.warning[0].value
    assert next(b for b in app.button if b.label.startswith("Ask the agents")).disabled


def test_failed_workflow_is_explained_and_not_saved(claude, database, monkeypatch):
    _calculations(database)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setattr("core.workflow_manager.load_agent", lambda module: _Broken)
    app = _open()
    app.multiselect(key="wf_folders").select("Sc2N").run()
    app = _press(_press(app, "Read the folders"), "Ask the agents")
    assert not app.exception
    assert "No credit" in app.error[0].value
    assert not saved.titles(database)


class _Broken:
    @staticmethod
    def respond(provider, facts, question):
        raise LLMError("No credit.")


def test_all_sections_are_drafted_and_kept(claude, database):
    results.save(database, [material_comparison.make("Sc2C", "Band gap", 1.8, "Calculated by you")])
    number = manuscripts.create(database, "Sc2C")
    row = results.load(database)[0]
    manuscripts.update(database, number, materials=["Sc2C"], sources=[row.source], forms=[row.form])

    def page():
        from ui.pages import writing

        writing.render()

    app = AppTest.from_function(page, default_timeout=60).run()
    app = _press(app, "Draft all 5")
    assert not app.exception
    assert len(claude.requests) == 5
    assert len(manuscripts.load(database)[number]["drafts"]) == 5
    assert not manuscripts.load(database)[number]["sections"]
    app = _press(app, "Use this draft")
    kept = manuscripts.load(database)[number]
    assert len(kept["drafts"]) == 4 and len(kept["sections"]) == 1


def test_draft_in_a_manuscript_of_an_earlier_version_stays_there(claude, database):
    number = manuscripts.create(database, "Old")
    old = {k: v for k, v in manuscripts.EMPTY.items() if k != "drafts"} | {"title": "Old"}
    with db.connect(database) as connection:
        connection.execute("UPDATE manuscripts SET data = ?", (json.dumps(old),))

    def page():
        from ui.pages import writing

        writing.render()

    app = _press(AppTest.from_function(page, default_timeout=60).run(), "Write a draft")
    assert not app.exception
    assert manuscripts.load(database)[number]["drafts"]
    assert manuscripts.EMPTY["drafts"] == {}
    app = _press(app, "Discard")
    assert not manuscripts.load(database)[number]["drafts"]
