"""Workflows in which several agents work on the same facts.

Plain Python is enough here: the specialists do not depend on each other, so they work at the
same time, and the Research Agent then combines their reports. One failing agent does not stop
the others. Every request costs money, so pages show the plan and wait for approval.
"""

import json
import logging
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field

from core.agent_manager import AGENTS, load_agent
from core.llm import LLMError, Provider
from tools.number_check import unknown_numbers, wrong_signs

log = logging.getLogger("dft.workflow")
WORKERS = 4  # requests at the same time; more would reach the API's rate limits sooner


@dataclass(frozen=True)
class Task:
    module: str
    question: str
    facts: dict


@dataclass
class Report:
    agent: str
    text: str = ""
    error: str = ""
    unknown: list[str] = field(default_factory=list)  # numbers that are not in the facts
    signs: list[str] = field(default_factory=list)  # numbers with the opposite sign in the facts


@dataclass
class Outcome:
    goal: str
    facts: dict
    reports: list[Report] = field(default_factory=list)
    summary: Report | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def agent_name(module: str) -> str:
    return next(agent.name for agent in AGENTS if agent.module == module)


def parallel(jobs: dict[str, Callable[[], object]]) -> Iterator[tuple[str, object, str]]:
    """Run jobs at the same time. Yields (name, result, error text) as each one ends."""
    pool = ThreadPoolExecutor(WORKERS)
    try:
        names = {pool.submit(job): name for name, job in jobs.items()}
        for future in as_completed(names):
            try:
                yield names[future], future.result(), ""
            except LLMError as error:
                yield names[future], None, str(error)
            except Exception:  # noqa: BLE001 - the other jobs must go on
                log.exception("Workflow step failed: %s", names[future])
                yield names[future], None, "An unexpected error occurred. See logs/app.log."
    finally:
        # If the page is left, requests that have not started are not sent.
        pool.shutdown(cancel_futures=True)


def run(provider: Provider, outcome: Outcome, tasks: list[Task],
        progress: Callable[[str], None] = lambda text: None) -> None:
    """Fill in the outcome. Reports are added as they arrive, so none is lost on interruption."""

    def job(task: Task) -> Callable[[], None]:
        def work() -> None:
            facts = json.dumps(task.facts, ensure_ascii=False, default=str)
            text = load_agent(task.module).respond(provider, facts, task.question)
            outcome.reports.append(Report(
                agent_name(task.module), text,
                unknown=unknown_numbers(text, facts + task.question),
                signs=wrong_signs(text, facts + task.question)))
        return work

    for name, _, error in parallel({agent_name(t.module): job(t) for t in tasks}):
        if error:
            outcome.reports.append(Report(name, error=error))
        progress(f"{name} Agent: {error or 'ready'}")
    order = [agent_name(task.module) for task in tasks]
    outcome.reports.sort(key=lambda report: order.index(report.agent))
    if not any(report.text for report in outcome.reports):
        return
    progress("Research Agent: combining the reports")
    outcome.summary = Report("Research")
    known = json.dumps(outcome.facts, ensure_ascii=False, default=str)
    try:
        text = load_agent("research_agent").combine(
            provider, known, outcome.goal,
            {report.agent: report.text for report in outcome.reports if report.text},
            [report.agent for report in outcome.reports if report.error])
    except LLMError as error:
        outcome.summary.error = str(error)
        progress(f"Research Agent: {error}")
    else:
        outcome.summary.text = text
        outcome.summary.unknown = unknown_numbers(text, known + outcome.goal)
        outcome.summary.signs = wrong_signs(text, known + outcome.goal)
        progress("Research Agent: ready")


def to_markdown(title: str, date: str, outcome: dict) -> str:
    """Return a saved run as one document."""
    parts = [f"# {title}", f"Written by AI agents on {date}. Check it before you use it."]
    summary = outcome["summary"]
    if summary and summary["text"]:
        parts += ["## Summary", summary["text"]]
    parts += [f"**Question:** {outcome['goal']}"]
    for report in outcome["reports"]:
        parts += [f"## {report['agent']} Agent", report["text"] or f"No report: {report['error']}"]
    parts += ["## Data", "```json", json.dumps(outcome["facts"], ensure_ascii=False, indent=2),
              "```"]
    return "\n\n".join(parts) + "\n"
