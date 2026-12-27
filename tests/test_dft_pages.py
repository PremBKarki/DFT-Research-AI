"""Phase 4 pages and agents."""

import json

from streamlit.testing.v1 import AppTest

from agents import vasp_agent
from core.config import get_settings
from core.llm import get_provider
from core.software_registry import DFT_CODES, FILES, packages
from tests.test_dft_files import outcar


def _open(name):
    def page(name):
        from importlib import import_module

        import_module(f"ui.pages.{name}").render()

    return AppTest.from_function(page, args=(name,), default_timeout=60).run()


def _press(app, label):
    next(button for button in app.button if button.label == label).click()
    return app.run()


def _calculation(database, **options):
    folder = database.parent / "calculations" / "Sc2C"
    folder.mkdir(parents=True)
    outcar(folder, **options)


def test_vasp_folder_is_checked_without_ai(database):
    _calculation(database, scf="", end="")
    app = _press(_open("vasp"), "Check")
    assert not app.exception
    assert len(app.error) == 3
    values = app.dataframe[0].value.set_index("Quantity")["Value"]
    assert values["Total energy (sigma to 0)"] == "-10.500000"
    assert values["Energy per atom"] == "-5.250000"


def test_vasp_agent_answers_from_the_report(claude, database):
    _calculation(database)
    app = _press(_press(_open("vasp"), "Check"), "Ask")
    assert not app.exception
    assert any("Written by claude-opus-5-6" in item.value for item in app.markdown)
    body = claude.requests[0]["body"]
    assert body["system"].startswith(vasp_agent.ROLE)
    facts = json.loads(body["messages"][0]["content"].split("<facts>\n")[1].split("\n</facts>")[0])
    assert facts["runs"][0]["energies"] == [-10.0, -10.5]


def test_every_package_has_file_details():
    assert set(FILES) == {code[0] for code in DFT_CODES}
    assert len(packages()) == len(DFT_CODES)


def test_agents_use_the_shared_rules(claude):
    from agents import dft_software_agent, quantum_espresso_agent, structure_agent, vesta_agent

    provider = get_provider(get_settings())
    for agent in (dft_software_agent, quantum_espresso_agent, structure_agent, vesta_agent):
        assert agent.respond(provider, "{}", "Hello")
        assert "never estimate it" in claude.requests[-1]["body"]["system"]
