"""Write manuscripts and reports from saved results and papers."""

import io
import re
import zipfile
from functools import partial

import streamlit as st

from core import workflow_manager
from core.agent_manager import load_agent
from core.config import get_settings
from core.llm import LLMError, get_provider
from database import library, manuscripts, results
from tools import latex, literature_search, manuscript, references
from tools import material_comparison as mc
from tools.equations import EQUATIONS
from tools.web import ServiceError
from ui.components import choose_ai, escape, show_findings, storage_errors
from ui.pages.comparison import build_plot
from ui.plots import export


@storage_errors
def render() -> None:
    st.title("Scientific Writing")
    st.write("Write a manuscript from your saved results and papers. Values and citations are "
             "inserted by the program, so they always match your data.")
    path = get_settings().database_path
    saved = manuscripts.load(path)
    with st.expander("New manuscript", expanded=not saved):
        with st.form(f"new_manuscript_{len(saved)}"):
            title = st.text_input("Title", max_chars=300)
            if st.form_submit_button("Create", type="primary"):
                try:
                    st.session_state["manuscript_open"] = manuscripts.create(path, title)
                except ValueError as error:
                    st.error(str(error))
                else:
                    st.rerun()
    if not saved:
        return
    if "manuscript_open" in st.session_state:
        st.session_state["manuscript"] = st.session_state.pop("manuscript_open")
    number = st.selectbox("Manuscript", saved, key="manuscript",
                          format_func=lambda n: f"{saved[n]['title']} (#{n})")
    details = saved[number]
    all_results = results.load(path)
    papers = manuscript.prepare_papers(library.references(path))
    data = _data(details, all_results, papers)
    content, write, equations, bibliography, finish = st.tabs(
        ["1. Content", "2. Write", "Equations", "References", "3. Check and export"]
    )
    with content:
        _content(path, number, details, all_results, papers)
    with write:
        _write(path, number, details, data)
    with equations:
        _equations()
    with bibliography:
        _bibliography(path, papers)
    with finish:
        _finish(number, details, data)


def _data(details, all_results, papers) -> manuscript.Data:
    chosen = {r.id: r for r in all_results
              if r.material in details["materials"] and r.source in details["sources"]
              and r.form in details["forms"]}
    return manuscript.Data(chosen, {n: papers[n] for n in details["papers"] if n in papers})


def _slug(text: str) -> str:
    return re.sub(r"\W+", "-", text.lower()).strip("-")


def _figures(details, data) -> list[tuple[str, str, str]]:
    """Return (property, label, caption) of the figures that have data."""
    return [
        (key, f"fig:{_slug(key)}", f"{mc.label(key)} of the compared materials.")
        for key in details["figures"]
        if any(r.property == key and r.value is not None for r in data.results.values())
    ]


def _labels(details, data) -> dict[str, str]:
    figures = [(label, caption) for _, label, caption in _figures(details, data)]
    return manuscript.labels(details["equations"], figures, bool(data.results))


# Content ---------------------------------------------------------------------------------


def _content(path, number, details, all_results, papers) -> None:
    materials = list(dict.fromkeys(r.material for r in all_results))
    if not materials:
        st.info("No results saved yet. Add some on the Material Comparison page.")
    if not papers:
        st.info("No papers with BibTeX yet. Save some in Literature Search, or add a DOI under "
                "References.")
    numeric = [k for k in mc.PROPERTIES if any(r.property == k and r.value is not None
                                               for r in all_results)]

    def kept(name: str, options) -> list:
        return [item for item in details[name] if item in options]

    with st.form(f"content_{number}"):
        title = st.text_input("Title", details["title"], max_chars=300)
        left, right = st.columns(2)
        authors = left.text_input("Authors", details["authors"], max_chars=500)
        affiliation = right.text_input("Affiliation", details["affiliation"], max_chars=500)
        changes = {
            "materials": st.multiselect("Materials", materials, kept("materials", materials)),
            "sources": left.multiselect("Sources of results", mc.SOURCES,
                                        details["sources"] or list(mc.SOURCES)),
            "forms": right.multiselect("Bulk or layer", mc.FORMS,
                                       details["forms"] or list(mc.FORMS)),
            "papers": st.multiselect(
                "Papers that may be cited", papers, kept("papers", papers),
                format_func=lambda n: f"{papers[n]['title']} ({papers[n]['year'] or 'no year'})"),
            "figures": st.multiselect("Figures: properties to plot", numeric,
                                      kept("figures", numeric)),
            "equations": st.multiselect("Equations for the methods section", list(EQUATIONS),
                                        kept("equations", EQUATIONS)),
        }
        if st.form_submit_button("Save content", type="primary"):
            if not title.strip():
                st.error("Enter a title.")
            else:
                manuscripts.update(path, number, title=title.strip(), authors=authors.strip(),
                                   affiliation=affiliation.strip(), **changes)
                st.rerun()


# Write -----------------------------------------------------------------------------------


def _write(path, number, details, data) -> None:
    name = st.selectbox("Section", manuscript.SECTIONS, key=f"section_{number}")
    stored = details["sections"].get(name, "")
    labels = _labels(details, data)
    _codes(data, labels)
    # The key contains the stored text, so that the box follows a restored or new draft.
    text = st.text_area("Text (LaTeX)", stored, height=320,
                        key=f"text_{number}_{name}_{hash(stored)}",
                        placeholder="Write here, for example: The formation energy is [[R12]] "
                                    "[[P3]].")
    left, right = st.columns(2)
    if left.button("Save text", type="primary", key=f"save_{number}", disabled=text == stored):
        manuscripts.write_section(path, number, name, text)
        st.rerun()
    if name in details["previous"] and right.button("Restore the previous version",
                                                   key=f"restore_{number}"):
        manuscripts.write_section(path, number, name, details["previous"][name])
        st.rerun()
    if text.strip():
        _preview(text, data, details["notes"].get(name, ""), labels)
    st.divider()
    _draft(path, number, name, details, data, labels, text)


def _codes(data, labels) -> None:
    with st.expander("Codes you can insert"):
        st.markdown("`[[R12]]` inserts a value with its unit, `[[D12-15]]` the size of the "
                    "difference between two results, `[[Q12-15]]` the same in percent of the "
                    "second, and `[[P3]]` a citation.")
        if data.results:
            st.dataframe(
                [{"Code": f"[[R{r.id}]]", "Material": r.material, "Property": mc.label(r.property),
                  "Value": r.shown, "Source": r.source, "Method": r.method,
                  "Reference": r.reference}
                 for r in mc.ordered(list(data.results.values()))], hide_index=True)
        if data.papers:
            st.dataframe([{"Code": f"[[P{n}]]", "Paper": p["title"], "Year": str(p["year"] or "")}
                          for n, p in data.papers.items()], hide_index=True)
        if labels:
            st.dataframe([{"Code": f"\\ref{{{label}}}", "Shows": shows}
                          for label, shows in labels.items()], hide_index=True)
        if not data.results and not data.papers:
            st.info("Choose materials and papers under Content first.")


def _preview(text, data, notes, labels) -> None:
    show_findings(manuscript.check(text, data, notes, tuple(labels)))
    with st.container(border=True):
        st.caption("Preview with values. The PDF shows the final layout.")
        st.markdown(readable(manuscript.fill(text, data)))


def readable(text: str) -> str:
    """Show LaTeX text roughly as Markdown. Formulas between $ stay as they are."""
    text = re.sub(r"\\(?:sub)*section\*?\{([^}]*)\}", r"\n\n**\1**\n\n", text)
    text = re.sub(r"\\cite\{([^}]*)\}", r"[\1]", text)
    text = re.sub(r"\\(?:eq)?ref\{([^}]*)\}", r"(\1)", text)
    text = re.sub(r"\\(?:textbf)\{([^{}]*)\}", r"**\1**", text)
    text = re.sub(r"\\(?:textit|emph)\{([^{}]*)\}", r"*\1*", text)
    text = re.sub(r"\\begin\{(equation|align)\*?\}(.*?)\\end\{\1\*?\}",
                  lambda m: "$$" + re.sub(r"\\label\{[^}]*\}", "", m[2]).strip() + "$$", text,
                  flags=re.S)
    text = re.sub(r"\\(?:begin|end)\{(?:itemize|enumerate)\}", "", text)
    text = re.sub(r"\s*\\item\s*", "\n- ", text)
    text = re.sub(r"\\text\{\\AA(?:\{\})?\}|\\AA(?:\{\})?", "Å", text)
    text = re.sub(r"\\ensuremath\{((?:[^{}]|\{[^{}]*\})*)\}", r"$\1$", text)
    # Text from outside must not become a link, an image or HTML.
    text = text.replace("](", "] (").replace("<", "&lt;")
    return re.sub(r"\\([%&#])", r"\1", text).replace("~", " ")


def _draft(path, number, name, details, data, labels, text) -> None:
    st.subheader("Ask the AI for a draft")
    choose_ai("writing")
    try:
        provider = get_provider(get_settings())
    except LLMError as error:
        st.info(f"{error} You can write the text yourself; everything else works without it.")
        return
    analyses = [row["data"] for row in library.analyses(get_settings().database_path).values()]
    facts = manuscript.facts(data, labels, analyses)
    with st.form(f"draft_{number}_{name}"):
        notes = st.text_area("Your notes", details["notes"].get(name, ""), height=120,
                             placeholder="Aim, k-points, what to stress, what to leave out")
        left, right = st.columns(2)
        new = left.form_submit_button("Write a draft")
        revise = right.form_submit_button("Revise the text above", disabled=not text.strip())
    with st.expander("Data sent with your request"):
        st.json(facts, expanded=False)
    if new or revise:
        notes = notes.strip()
        manuscripts.update(path, number, notes=details["notes"] | {name: notes})
        details["notes"] = details["notes"] | {name: notes}
        try:
            with st.spinner("Writing. This can take a few minutes..."):
                new_draft = load_agent("writing_agent").draft(
                    provider, name, facts, notes, text if revise else "")
            # Drafts cost money, so they are saved at once.
            manuscripts.save_draft(path, number, name, new_draft)
            details["drafts"] = details["drafts"] | {name: new_draft}
        except LLMError as error:
            st.error(str(error))
    _draft_all(path, number, details, provider, facts)
    if name not in details["drafts"]:
        return
    draft, model = details["drafts"][name]
    st.write(f"**Draft by {model}.** Nothing is changed until you accept it.")
    _preview(draft, data, details["notes"].get(name, ""), labels)
    left, right = st.columns(2)
    if left.button("Use this draft", key=f"use_{number}"):
        manuscripts.write_section(path, number, name, draft, model)
        manuscripts.save_draft(path, number, name, None)
        st.rerun()
    if right.button("Discard this draft", key=f"discard_{number}"):
        manuscripts.save_draft(path, number, name, None)
        st.rerun()
    st.caption("Using it replaces the section. You can restore the previous version.")


def _draft_all(path, number, details, provider, facts) -> None:
    """Draft every section that has neither text nor a draft, all at the same time."""
    empty = [s for s in manuscript.SECTIONS
             if not details["sections"].get(s) and s not in details["drafts"]]
    if waiting := [s for s in manuscript.SECTIONS if s in details["drafts"]]:
        st.info(f"Drafts that wait for your decision: {', '.join(waiting)}.")
    if len(empty) < 2:
        return

    def job(section: str) -> None:
        draft = load_agent("writing_agent").draft(
            provider, section, facts, details["notes"].get(section, ""))
        manuscripts.save_draft(path, number, section, draft)

    if st.button(f"Draft all {len(empty)} empty sections ({len(empty)} AI requests)",
                 key=f"draft_all_{number}", disabled=not facts["results"]):
        with st.status("Writing. This can take a few minutes; stay on this page.") as status:
            errors = {}
            for section, _, error in workflow_manager.parallel(
                    {section: partial(job, section) for section in empty}):
                status.write(f"{section}: {error or 'ready'}")
                errors |= {section: error} if error else {}
            status.update(label="Finished", state="error" if errors else "complete")
        if errors:
            st.session_state[f"draft_errors_{number}"] = errors
        st.rerun()
    for section, error in st.session_state.pop(f"draft_errors_{number}", {}).items():
        st.error(f"{section}: {error}")


# Equations and references ----------------------------------------------------------------


def _equations() -> None:
    st.write("These are the formulas that this program uses. Choose the ones for your manuscript "
             "under Content, or copy the LaTeX code.")
    name = st.selectbox("Equation", list(EQUATIONS))
    st.latex(EQUATIONS[name].latex)
    st.markdown(EQUATIONS[name].where)
    st.code(manuscript.equation_block(name), language="latex")


def _bibliography(path, papers) -> None:
    with st.form("add_doi", clear_on_submit=True):
        doi = st.text_input("Add a paper by DOI", placeholder="10.1103/PhysRevLett.77.3865")
        if st.form_submit_button("Add") and doi.strip():
            _add_doi(path, re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", doi.strip(), flags=re.I))
    if not papers:
        st.info("No papers with BibTeX yet.")
        return
    st.dataframe([{"Key": p["key"], "Title": p["title"], "Authors": p["authors"],
                   "Year": str(p["year"] or ""), "Journal": p["venue"], "DOI": p["doi"]}
                  for p in papers.values()], hide_index=True)
    text = "\n\n".join(references.clean(p["entry"]) for p in papers.values()) + "\n"
    st.download_button("Download all as BibTeX", text, "references.bib", key="writing_bib")
    with st.expander("BibTeX"):
        st.code(text, language="bibtex")
    st.caption("The records come from doi.org. Check them: publishers make mistakes too.")


def _add_doi(path, doi: str) -> None:
    try:
        with st.spinner("Getting BibTeX from doi.org..."):
            entry = literature_search.bibtex(doi)
    except ServiceError as error:
        st.error(str(error))
        return
    values = {k: " ".join(re.sub(r"<[^>]*>|[{}]", "", v).split())
              for k, v in references.fields(entry).items()}
    if not values.get("title"):
        st.error("The record of this DOI has no title.")
        return
    year = values.get("year", "")
    paper = literature_search.Paper(
        title=values["title"], authors=values.get("author", "").replace(" and ", "; "),
        year=int(year) if year.isdigit() else None, venue=values.get("journal", ""), doi=doi,
        url=f"https://doi.org/{doi}", citations=None, abstract="", retracted=False)
    known = {row["doi"].lower() for row in library.references(path) if row["bibtex"]}
    if doi.lower() in known or not library.save_reference(path, paper, entry):
        st.info("This paper is already saved.")
    else:
        st.rerun()


# Export ----------------------------------------------------------------------------------


def _files(details, data, report: bool = False) -> dict[str, bytes]:
    if report:
        numeric = [k for k in mc.PROPERTIES if len({r.material for r in data.results.values() if
                                                    r.property == k and r.value is not None}) > 1]
        details = details | {"title": f"Data report: {details['title']}", "figures": numeric,
                             "equations": [], "sections": manuscript.report_sections(data)}
    chosen = list(data.results.values())
    materials = [m for m in details["materials"] if any(r.material == m for r in chosen)]
    figures = [
        manuscript.Figure(f"{_slug(key)}.pdf", caption, label,
                          export(_for_paper(build_plot(chosen, materials, key)), "pdf"))
        for key, label, caption in _figures(details, data)
    ]
    files = manuscript.build(details, data, materials, figures)
    if chosen:
        files["results.csv"] = mc.to_csv(mc.details(chosen))
    return files


def _for_paper(plot):
    for line in plot.lines:
        line.name = "This work" if line.name == mc.USER else line.name
    return plot


def _zip(files: dict[str, bytes]) -> bytes:
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return target.getvalue()


def _finish(number, details, data) -> None:
    st.subheader("Manuscript")
    labels = tuple(_labels(details, data))
    blocked = False
    for name in manuscript.SECTIONS:
        text = details["sections"].get(name, "")
        if not text.strip():
            st.caption(f"{name}: empty")
            continue
        findings = manuscript.check(text, data, details["notes"].get(name, ""), labels)
        blocked |= any(f.level == "problem" for f in findings)
        st.write(f"**{name}**")
        show_findings(findings)
    if data.results:
        with st.expander("Checks of the selected results"):
            show_findings(mc.assess(list(data.results.values())))
    if drafted := [n for n in manuscript.SECTIONS if n in details["models"]]:
        st.info(f"Drafted with AI: {', '.join(drafted)}. Many journals ask you to state this. You "
                "are responsible for every statement.")
    if blocked:
        st.error("Correct the problems above before you export the manuscript.")
    elif not any(text.strip() for text in details["sections"].values()):
        st.info("Write at least one section first.")
    else:
        _downloads(f"manuscript_{number}", "manuscript", details, data, False)
    st.subheader("Data report")
    st.write("Lists all selected results, sources, checks and plots. No AI is used.")
    if data.results:
        _downloads(f"report_{number}", "report", details, data, True)
    else:
        st.info("Choose materials under Content first.")


def _downloads(key, name, details, data, report: bool) -> None:
    left, right = st.columns(2)
    left.download_button("LaTeX files (ZIP)", lambda: _zip(_files(details, data, report)),
                         f"{name}.zip", key=f"{key}_zip", on_click="ignore")
    if not latex.available():
        right.caption("To create a PDF here, install [MiKTeX](https://miktex.org/). You can also "
                      "upload the ZIP file to Overleaf.")
        return
    if right.button("Create PDF", key=f"{key}_make"):
        st.session_state.pop(f"{key}_pdf", None)
        try:
            with st.spinner("Running LaTeX..."):
                files = _files(details, data, report)
                st.session_state[f"{key}_pdf"] = (files["manuscript.tex"], latex.to_pdf(files))
        except latex.LatexError as error:
            st.error(escape(str(error)))
    if f"{key}_pdf" in st.session_state:
        source, pdf = st.session_state[f"{key}_pdf"]
        # Do not offer an old PDF after the text or the data changed.
        if source == _files(details, data, report)["manuscript.tex"]:
            right.download_button("Download PDF", pdf, f"{name}.pdf", key=f"{key}_pdf_file",
                                  on_click="ignore")
