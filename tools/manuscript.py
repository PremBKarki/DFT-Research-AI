"""Manuscripts whose numbers and citations come only from saved data.

Text contains codes instead of values, and Python fills them in:

    [[R12]]      saved result 12, with its unit
    [[D12-15]]   size of the difference between results 12 and 15
    [[Q12-15]]   the same difference in percent of result 15
    [[P3]]       citation of saved paper 3; [[P3, P4]] cites both
"""

import re
from dataclasses import dataclass, field

from tools import material_comparison as mc
from tools import references
from tools.equations import EQUATIONS
from tools.findings import Finding, good, problem, warning

SECTIONS = (
    "Abstract", "Introduction", "Computational methods", "Results and discussion", "Conclusions"
)
_CODE = re.compile(r"\[\[(.*?)\]\]", re.S)
_PAIR = re.compile(r"([DQ])(\d+)\s*-\s*(\d+)")
_COMMAND = re.compile(r"\\([a-zA-Z@]+)")
# Text for an article needs no command that reads or writes files or changes LaTeX itself.
_ALLOWED = frozenset(
    "textit textbf emph textsubscript textsuperscript text textrm mathrm mathbf mathit mathcal "
    "cite ref eqref label subsection subsubsection paragraph begin end item footnote "
    "frac sqrt sum int prod partial nabla infty left right quad qquad cdot times pm mp approx "
    "sim simeq equiv neq ne leq geq le ge ll gg propto rightarrow to leftarrow leftrightarrow "
    "langle rangle vert Vert bar hat vec tilde overline ln exp log min max sin cos tan "
    "alpha beta gamma delta epsilon varepsilon zeta eta theta kappa lambda mu nu xi pi rho sigma "
    "tau phi varphi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Phi Psi Omega "
    "hbar AA degree circ dagger prime textdegree textmu ensuremath ldots dots cdots "
    "uparrow downarrow perp parallel in notag nonumber mathring angstrom S".split()
)
_ENVIRONMENTS = {"equation", "equation*", "align", "align*", "itemize", "enumerate"}


@dataclass
class Data:
    """What a manuscript may use: saved results and papers, by number."""

    results: dict[int, mc.Result] = field(default_factory=dict)
    papers: dict[int, dict] = field(default_factory=dict)  # rows, with "key" and "entry" added


def prepare_papers(rows: list[dict]) -> dict[int, dict]:
    """Add citation keys. Papers without BibTeX cannot be cited and are left out."""
    rows = sorted((r for r in rows if r["bibtex"]), key=lambda r: r["id"])  # keeps keys stable
    entries = references.unique_keys([r["bibtex"] for r in rows])
    return {
        row["id"]: {**row, "key": references.key(entry), "entry": entry}
        for row, entry in zip(rows, entries, strict=True) if references.key(entry)
    }


# Codes -----------------------------------------------------------------------------------


def _with_unit(shown: str, property: str) -> str:
    unit = mc.PROPERTIES[property].latex
    return f"{shown}~{unit}" if unit else shown


def _difference(data: Data, kind: str, first: int, second: int) -> str:
    a, b = data.results.get(first), data.results.get(second)
    if a is None or b is None:
        raise ValueError("a result that is not selected")
    if a.property != b.property or a.value is None or b.value is None:
        raise ValueError("two results that cannot be subtracted")
    size = abs(a.value - b.value)
    if kind == "D":
        return _with_unit(f"{size:.{mc.PROPERTIES[a.property].digits}f}", a.property)
    if not b.value:
        raise ValueError("a percentage of zero")
    return f"{100 * size / abs(b.value):.1f}\\%"


def _replace(code: str, data: Data) -> str:
    """Return the text for one code, or raise ValueError with the reason."""
    code = " ".join(code.split())
    if match := re.fullmatch(r"R(\d+)", code):
        result = data.results.get(int(match[1]))
        if result is None:
            raise ValueError("a result that is not selected")
        return _with_unit(mc.shown_latex(result), result.property)
    if match := _PAIR.fullmatch(code):
        return _difference(data, match[1], int(match[2]), int(match[3]))
    numbers = [re.fullmatch(r"P(\d+)", part.strip()) for part in code.split(",")]
    if all(numbers):
        papers = [data.papers.get(int(n[1])) for n in numbers]
        if None in papers:
            raise ValueError("a paper that is not selected")
        return "\\cite{" + ",".join(p["key"] for p in papers) + "}"
    raise ValueError("an unknown code")


def fill(text: str, data: Data) -> str:
    """Put values and citations in place of the codes."""
    def one(match: re.Match) -> str:
        try:
            return _replace(match[1], data)
        except ValueError:
            return f"\\textbf{{(missing: {mc.escape_latex(match[1])})}}"

    # An unescaped % would hide the rest of the line.
    return mc.latex_symbols(re.sub(r"(?<!\\)%", r"\\%", _CODE.sub(one, text)))


# Checks ----------------------------------------------------------------------------------


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", text))


def _loose_numbers(text: str, data: Data, notes: str) -> list[str]:
    """Numbers in the text that are not from a code, a method or the user's notes."""
    known = notes + " " + " ".join(
        f"{r.method} {r.note} {r.reference}" for r in data.results.values())
    text = _CODE.sub(" ", text)
    text = re.sub(r"\\(?:cite|ref|eqref|label|begin|end)\{[^}]*\}", " ", text)
    for result in data.results.values():
        if result.property == "Space group":
            text = text.replace(result.shown, " ")
    text = re.sub(r"[_^]\s*(?:\{[^{}]*\}|\S)", "", text)  # Sc$_2$C, C$_{11}$, m$^{-1}$
    text = re.sub(r"\b[A-Za-z]+\d\w*|\b[0-3]D\b", " ", text)  # Sc2C, HSE06, 2D
    found = re.findall(r"\d+(?:\.\d+)?", text.replace("{,}", ""))
    return sorted(set(found) - _numbers(known), key=float)


def check(text: str, data: Data, notes: str = "", labels: tuple[str, ...] = ()) -> list[Finding]:
    """Find invented numbers and citations, and LaTeX that would fail or is not allowed."""
    found = []
    for code in dict.fromkeys(_CODE.findall(text)):
        try:
            _replace(code, data)
        except ValueError as error:
            found.append(problem(f"[[{code}]] refers to {error}."))
    if "[[" in _CODE.sub("", text) or "]]" in _CODE.sub("", text):
        found.append(problem("A code is not closed: write it as [[R12]]."))
    keys = {p["key"] for p in data.papers.values()}
    for group in re.findall(r"\\cite\{([^}]*)\}", text):
        for name in map(str.strip, group.split(",")):
            if name not in keys:
                found.append(problem(f"\\cite{{{name}}} is not one of the selected papers."))
    for name in re.findall(r"\\(?:eq)?ref\{([^}]*)\}", text):
        if name not in labels and f"\\label{{{name}}}" not in text:
            found.append(problem(f"\\ref{{{name}}} has no matching table, figure or equation."))
    commands = sorted(set(_COMMAND.findall(text)) - _ALLOWED)
    if commands:
        listed = ", ".join("\\" + name for name in commands)
        found.append(problem(f"These LaTeX commands are not allowed in a section: {listed}."))
    environments = set(re.findall(r"\\(?:begin|end)\s*\{([^}]*)\}", text)) - _ENVIRONMENTS
    if environments or "^^" in text:
        found.append(problem("Only equations and lists may be written in a section. Tables and "
                             "figures are added by the app."))
    plain = re.sub(r"\\[\\{}$]", "", text)
    if plain.count("{") != plain.count("}"):
        found.append(problem("The curly brackets do not match."))
    if plain.count("$") % 2:
        found.append(problem("A $ sign is missing: formulas need one on each side."))
    if numbers := _loose_numbers(text, data, notes):
        found.append(warning(f"These numbers do not come from your data: {', '.join(numbers)}. "
                             "Check each one, or replace it by a code."))
    if re.search(r"\\bibitem|doi\.org|\bet al\b", text):
        found.append(warning("A reference is written as plain text. Use a code such as [[P3]], so "
                             "that it is certain to exist."))
    if not found:
        found.append(good("Every value and citation comes from your saved data."))
    return found


# Facts for the AI ------------------------------------------------------------------------


def facts(data: Data, labels: dict[str, str], analyses: list[dict]) -> dict:
    """Everything the writing agent may use, with the code for each item."""
    chosen = list(data.results.values())
    known = {_plain(a["title"]): a for a in analyses}
    papers = []
    for number, row in data.papers.items():
        item = {"code": f"[[P{number}]]", "title": row["title"], "authors": row["authors"],
                "year": row["year"], "content": None}
        if analysis := known.get(_plain(row["title"])):
            item["content"] = {
                group: [{k: v for k, v in entry.items() if k not in ("checked", "quote", "page")}
                        for entry in analysis[group] if entry["checked"]]
                for group in ("methods", "results", "conclusions")
            }
        papers.append(item)
    return {
        "results": [
            {"code": f"[[R{r.id}]]", "material": r.material, "property": r.property,
             "value": r.shown, "unit": mc.PROPERTIES[r.property].unit, "source": r.source,
             "method": r.method, "reference": r.reference, "form": r.form, "note": r.note}
            for r in mc.ordered(chosen)
        ],
        "papers": papers,
        "labels": labels,
        "checks": [f"{f.level}: {f.text}" for f in mc.assess(chosen)],
    }


def _plain(title: str) -> str:
    return re.sub(r"\W|<[^>]*>", "", title).lower()


# Document --------------------------------------------------------------------------------

PREAMBLE = r"""\documentclass[11pt]{article}
\usepackage[utf8]{inputenc}
\usepackage{amsmath,amssymb,booktabs,graphicx}
\usepackage[margin=2.5cm]{geometry}
"""


@dataclass
class Figure:
    file: str  # name below figures/
    caption: str  # plain text
    label: str
    content: bytes


def labels(equations: list[str], figures: list[tuple[str, str]], table: bool) -> dict[str, str]:
    """Return label -> what it shows. `figures` holds (label, caption)."""
    found = {EQUATIONS[name].label: f"Equation: {name}" for name in equations}
    found |= {label: f"Figure: {caption}" for label, caption in figures}
    if table:
        found["tab:comparison"] = "Table of all selected results with their sources"
    return found


def build(details: dict, data: Data, materials: list[str], figures: list[Figure]) -> dict:
    """Return the files of the manuscript: name -> bytes. Codes are filled in."""
    escape = mc.escape_latex
    cited = " ".join(details["sections"].values())
    parts = [PREAMBLE, f"\\title{{{escape(details['title'])}}}"]
    author = escape(details["authors"]) or "Author"
    if details["affiliation"]:
        author += f" \\\\ \\small {escape(details['affiliation'])}"
    parts += [f"\\author{{{author}}}", "\\date{\\today}", "", "\\begin{document}", "\\maketitle"]
    for name in SECTIONS:
        text = fill(details["sections"].get(name, "").strip(), data)
        shown = [text] if text else []
        if name == "Computational methods":
            shown += [equation_block(e) for e in details["equations"]]
        if name == "Results and discussion":
            if data.results:
                shown.append(mc.to_latex(list(data.results.values()), materials))
            shown += [_figure(f) for f in figures]
        if not shown:
            continue
        if name == "Abstract":
            parts.append("\\begin{abstract}\n" + text + "\n\\end{abstract}\n")
        else:
            parts.append(f"\\section{{{name}}}\n\n" + "\n\n".join(shown) + "\n")
    files = {f"figures/{f.file}": f.content for f in figures}
    used = [p for n, p in data.papers.items() if re.search(rf"\[\[[^\]]*\bP{n}\b[^\]]*\]\]", cited)
            or p["key"] in re.findall(r"[^{},\s]+", " ".join(re.findall(r"\\cite\{(.*?)\}", cited)))]
    if used:
        parts += ["\\bibliographystyle{unsrt}", "\\bibliography{references}"]
        files["references.bib"] = ("\n\n".join(references.clean(p["entry"]) for p in used)
                                   + "\n").encode()
    parts += ["\\end{document}", ""]
    return {"manuscript.tex": "\n".join(parts).encode(), **files}


def equation_block(name: str) -> str:
    equation = EQUATIONS[name]
    return (f"\\begin{{equation}}\n  {equation.latex}\n  \\label{{{equation.label}}}\n"
            f"\\end{{equation}}\n{equation.where}")


def _figure(figure: Figure) -> str:
    return (f"\\begin{{figure}}[htbp]\n\\centering\n"
            f"\\includegraphics[width=0.75\\textwidth]{{figures/{figure.file}}}\n"
            f"\\caption{{{mc.escape_latex(figure.caption)}}}\n\\label{{{figure.label}}}\n"
            "\\end{figure}")


def report_sections(data: Data) -> dict[str, str]:
    """Texts of a report that only lists data, written without AI."""
    chosen = list(data.results.values())
    methods: dict[tuple, None] = dict.fromkeys(
        ("This work" if r.source == mc.USER else r.source, r.method or "method not stated", r.reference or "no reference given")
        for r in mc.ordered(chosen))
    lines = [f"  \\item {mc.escape_latex('; '.join(m))}" for m in methods]
    checks = [f"  \\item {mc.escape_latex(f.text)}" for f in mc.assess(chosen)]
    materials = ", ".join(mc.formula_latex(m) for m in dict.fromkeys(r.material for r in chosen))
    return {
        "Abstract": f"This report lists {len(chosen)} saved results for {materials}. It was "
                    "produced from the stored data by a program, without interpretation.",
        "Computational methods": "The results come from these sources:\n\\begin{itemize}\n"
                                 + "\n".join(lines) + "\n\\end{itemize}",
        "Results and discussion": "Table~\\ref{tab:comparison} lists all results. A dash means that "
                                  "no result is saved.\n\n\\subsection*{Automatic checks}\n"
                                  "\\begin{itemize}\n" + "\n".join(checks) + "\n\\end{itemize}",
    }
