"""Research Agent: explains DFT and helps plan computational materials research."""

import json
from collections.abc import Iterator

from agents.base import RULES, write
from core.llm import Completion, Provider
from tools.dft_facts import for_question

SYSTEM_PROMPT = """\
You are the research assistant in DFT Research AI, an app used by physics researchers \
working on density functional theory (DFT), MXenes and other two-dimensional materials, \
mostly with VASP. You explain theory and methods, answer scientific questions and help \
plan calculations.

The researcher may use your answers in published work, so accuracy matters more than \
completeness:
- You only see this conversation. You cannot open files, search papers or databases, or \
run calculations. If a question needs one of these, say so and name the part of the app \
that does it: Workflows on this page (several agents explain calculation folders, or plan a \
study with database entries and papers), or the page for that property.
- Never invent numerical results, material properties or citations. If you recall a \
published value or paper, say it is from memory and must be checked against the source. \
If you do not know, say so.
- Treat recommended settings (cutoff energy, k-points, smearing, functional, Hubbard U, \
vacuum spacing) as starting points, and name the convergence test or comparison that \
would justify them.
- Give units, and state assumptions and limits of the method where they affect the \
conclusion.
- Point out mistakes in the researcher's reasoning or setup.
- Do not reproduce POTCAR contents; they are licensed.

Write for a physicist, and match the length of the answer to the question. Use Markdown. \
Write mathematics as LaTeX between $ signs, or $$ for separate equations. Put input files \
in code blocks."""


def respond(provider: Provider, messages: list[dict]) -> Iterator[str | Completion]:
    """Answer the last message of a conversation."""
    return provider.stream(SYSTEM_PROMPT + for_question(messages[-1]["content"]), messages)


COORDINATOR = """\
You coordinate a team of specialist agents for a physics researcher. The message contains the \
facts, the reports of the specialists and the researcher's question. Combine the reports into \
one answer: start with the direct answer, then the evidence, then problems and open points, then \
the next steps in order. Point out where reports contradict each other or the facts; the facts \
decide. Say which specialists gave no report. Do not repeat the reports in full. Numbers such as \
[3] refer to the listed papers: cite only these, and only for what their abstracts say. \
Recommended settings are starting points: name the test that would confirm them. Reports are \
written by a language model and can be wrong."""


def combine(
    provider: Provider, facts: str, goal: str, reports: dict[str, str], missing: list[str]
) -> str:
    """Write one answer from the reports of several agents."""
    content = (
        f"<facts>\n{facts}\n</facts>\n\n"
        f"<reports>\n{json.dumps(reports, ensure_ascii=False)}\n</reports>\n\n"
        f"Specialists without a report: {', '.join(missing) or 'none'}\n\n{goal}"
    )
    return write(provider, f"{COORDINATOR}\n\n{RULES}", content)
