"""Workflows in which several agents work together. Shown on the AI Research Assistant page."""

import sqlite3
from pathlib import Path

import streamlit as st

from core import workflow_manager, workflows
from core.config import get_settings
from core.llm import LLMError, get_provider
from database import workflows as saved
from tools import calculation_summary, literature_search, materials_database
from tools.vasp_reader import find_folders
from tools.web import ServiceError
from ui.components import escape, log, show_findings, show_unknown_numbers, show_wrong_signs, storage_errors

COMPUTERS = ("Laptop (about 8 cores)", "Workstation (Linux)", "Computing cluster (HPC)")
MAX_FOLDERS = 6


@storage_errors
def render() -> None:
    settings = get_settings()
    st.write("Several agents look at the same data, each from its own field. The Research Agent "
             "then combines their reports into one answer.")
    try:
        provider = get_provider(settings)
    except LLMError as error:
        provider = None
        st.info(f"{error} You can collect the data, but not ask the agents.")
    kind = st.selectbox("Workflow", ["Explain calculations", "Plan a study", "Earlier results"],
                        key="workflow")
    if kind == "Explain calculations":
        _calculations(settings.database_path, provider)
    elif kind == "Plan a study":
        _study(settings, provider)
    else:
        _earlier(settings.database_path)


def _calculations(path: Path, provider) -> None:
    root = path.parent / "calculations"
    folders = find_folders(root, calculation_summary.MARKERS) if root.exists() else []
    names = {str(folder.relative_to(root)): folder for folder in folders}
    if not names:
        st.info(f"Copy a calculation folder with {' or '.join(calculation_summary.MARKERS)} into "
                f"{root} and reload this page.")
        return
    chosen = st.multiselect("Calculations", names, max_selections=MAX_FOLDERS, key="wf_folders")
    if st.button("Read the folders", type="primary", disabled=not chosen):
        summaries, errors = [], []
        with st.spinner("Reading files..."):
            for name in chosen:
                try:
                    summaries.append(calculation_summary.collect(names[name], name))
                except ValueError as error:
                    errors.append(str(error))
        st.session_state["wf_calculations"] = (summaries, errors)
    summaries, errors = st.session_state.get("wf_calculations", ([], []))
    for error in errors:
        st.error(escape(error))
    if not summaries:
        return
    st.write("**Read:** " + escape(", ".join(s.name for s in summaries)))
    for summary in summaries:
        show_findings(summary.findings)
    facts = workflows.calculation_facts(summaries)
    suggested = workflows.calculation_agents(summaries)
    modules = st.multiselect("Agents", suggested, suggested, key=f"wf_agents_{'-'.join(suggested)}",
                             format_func=workflow_manager.agent_name)
    goal = st.text_input("Question", "What do these results show, can I trust them, and what "
                         "should I calculate next?", key="wf_question")
    title = "Calculations: " + ", ".join(s.name for s in summaries)
    _ask(path, provider, title, goal, facts,
         workflows.calculation_tasks(facts, modules, goal), "calculations")


def _study(settings, provider) -> None:
    left, right = st.columns(2)
    formula = left.text_input("Material", placeholder="Sc4N3", key="wf_formula")
    computer = right.selectbox("Computer", COMPUTERS, key="wf_computer")
    topic = left.text_input("Search papers for", placeholder="Sc4N3 MXene first-principles",
                            key="wf_topic")
    if st.button("Search databases and papers", type="primary",
                 disabled=not (formula.strip() and topic.strip())):
        st.session_state.pop("wf_study", None)
        _search(settings, formula.strip(), topic.strip())
    if "wf_study" not in st.session_state:
        st.caption("Searching is free and sends only the formula and the search words.")
        return
    name, found, service, papers = st.session_state["wf_study"]
    facts = workflows.study_facts(name, computer, found, service, papers)
    st.write(f"**{escape(name)}:** {len(found.materials)} database entries, "
             f"{len(facts['papers'])} papers from {service}.")
    for problem in found.problems:
        st.warning(escape(problem))
    if not found.materials:
        st.info("No database entry. The material may be new, or known under another composition.")
    _references(facts)
    goal = st.text_area("Goal of the study", key="wf_goal", placeholder="For example: is a "
                        "single layer stable and magnetic, and how does termination change it?")
    question = goal.strip() and f"Plan this study step by step: {goal.strip()}"
    _ask(settings.database_path, provider, f"Study plan: {name}", question, facts,
         workflows.study_tasks(facts, goal.strip()), "study")


def _search(settings, formula: str, topic: str) -> None:
    def papers():
        try:
            return literature_search.search(topic, settings.openalex_api_key)
        except ServiceError as error:
            raise LLMError(str(error)) from error

    try:
        materials_database.reduced_formula(formula)
    except ValueError as error:
        st.error(str(error))
        return
    results, errors = {}, []
    with st.spinner("Searching three databases and the literature..."):
        for step, result, error in workflow_manager.parallel(
                {"entries": lambda: materials_database.search(formula), "papers": papers}):
            results[step] = result
            errors += [error] if error else []
    service, found = results["papers"] or ("no service", [])
    entries = results["entries"] or materials_database.SearchResult([], errors)
    if results["entries"] and errors:
        entries = materials_database.SearchResult(entries.materials, entries.problems + errors)
    st.session_state["wf_study"] = (formula, entries, service, found)


def _references(facts: dict) -> None:
    if lines := workflows.study_references(facts):
        with st.expander(f"Papers [1] to [{len(lines)}]"):
            st.markdown("\n\n".join(escape(line) for line in lines))


def _ask(path, provider, title, goal, facts, tasks, key) -> None:
    with st.expander("Data sent to the agents"):
        st.json(facts, expanded=False)
    names = ", ".join(workflow_manager.agent_name(task.module) for task in tasks)
    count = len(tasks) + 1
    if tasks:
        st.write(f"**{count} AI requests:** {names}, then Research.")
    if st.button(f"Ask the agents ({count} {'free' if get_settings().local_ai else 'paid'} requests)", key=f"wf_run_{key}",
                 disabled=provider is None or not goal or not tasks):
        outcome = workflow_manager.Outcome(goal, facts)
        st.session_state.pop(f"wf_result_{key}", None)
        try:
            with st.status("The agents are working. This can take a few minutes; stay on this "
                           "page.") as status:
                workflow_manager.run(provider, outcome, tasks, status.write)
                failed = any(r.error for r in [*outcome.reports, outcome.summary] if r)
                status.update(label="Finished with errors" if failed else "Finished",
                              state="error" if failed else "complete")
        finally:
            # Also when the page is left early: finished reports have been paid for.
            if any(report.text for report in outcome.reports):
                _save(path, title, outcome, key)
        if not any(report.text for report in outcome.reports):
            for error in dict.fromkeys(report.error for report in outcome.reports):
                st.error(error)
    if f"wf_result_{key}" in st.session_state:
        number, facts_then = st.session_state[f"wf_result_{key}"]
        if facts_then == facts:
            _show(path, number)


def _save(path, title, outcome, key) -> None:
    try:
        number = saved.save(path, title, outcome.as_dict())
    except (sqlite3.Error, OSError):
        log.exception("Could not save a workflow result")
        st.error("The result could not be saved. Copy it before you leave this page.")
        for report in filter(None, [outcome.summary, *outcome.reports]):
            st.markdown(report.text)
    else:
        st.session_state[f"wf_result_{key}"] = (number, outcome.facts)


def _earlier(path: Path) -> None:
    titles = saved.titles(path)
    if not titles:
        st.info("No results yet. Every finished workflow is saved here.")
        return
    number = st.selectbox("Result", titles, format_func=titles.get, key="wf_earlier")
    _show(path, number)


def _show(path: Path, number: int) -> None:
    title, date, outcome = saved.load(path, number)
    st.divider()
    st.subheader(title)
    st.caption(f"Written by AI agents on {date} and saved. AI answers can be wrong.")
    summary = outcome["summary"]
    if summary and summary["text"]:
        _text(summary, outcome["facts"])
    else:
        st.error("There is no combined answer. "
                 + (summary["error"] if summary else "The workflow was interrupted."))
    if any("[" in r["text"] for r in outcome["reports"]):
        _references(outcome["facts"])
    for report in outcome["reports"]:
        with st.expander(f"{report['agent']} Agent" + (" (failed)" if report["error"] else "")):
            if report["error"]:
                st.error(report["error"])
            else:
                _text(report, outcome["facts"])
    st.download_button("Download as Markdown", workflow_manager.to_markdown(title, date, outcome),
                       f"workflow_{number}.md", key=f"wf_download_{number}")


def _text(report: dict, facts: dict) -> None:
    st.markdown(report["text"])
    show_unknown_numbers(report["unknown"])
    show_wrong_signs(report.get("signs", []))  # older saved reports have no such list
    if wrong := workflows.unknown_references(report["text"], facts):
        st.error(f"The text cites papers that are not in the list: {', '.join(wrong)}.")
