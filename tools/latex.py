"""Turn LaTeX files into a PDF with an installed MiKTeX or TeX Live."""

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class LatexError(Exception):
    """A problem in words that can be shown to the user."""


def available() -> bool:
    return shutil.which("pdflatex") is not None and shutil.which("bibtex") is not None


def _run(program: str, *options: str, folder: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            [shutil.which(program), *options], cwd=folder, capture_output=True, timeout=120,
            stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
            creationflags=_NO_WINDOW,
        )
    except subprocess.TimeoutExpired as error:
        raise LatexError("LaTeX needed more than two minutes and was stopped.") from error
    except OSError as error:
        raise LatexError("LaTeX could not be started.") from error


def to_pdf(files: dict[str, bytes], name: str = "manuscript") -> bytes:
    """Build <name>.tex in a temporary folder. LaTeX may not start other programs."""
    if not available():
        raise LatexError("pdflatex and bibtex were not found. Install MiKTeX or TeX Live.")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        for path, content in files.items():
            target = Path(folder) / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        options = ["-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", f"{name}.tex"]
        if "MiKTeX" in _run("pdflatex", "--version", folder=folder).stdout:
            options.insert(0, "-disable-installer")  # never install packages unasked
        steps = ["pdflatex", *(["bibtex", "pdflatex"] if "references.bib" in files else []),
                 "pdflatex"]
        for step in steps:
            if step == "bibtex":
                result = _run("bibtex", name, folder=folder)
                if result.returncode > 1:  # 1 means warnings
                    raise LatexError(f"BibTeX failed: {result.stdout.strip()[-400:]}")
                continue
            result = _run("pdflatex", *options, folder=folder)
            if result.returncode:
                raise LatexError(_reason(result.stdout))
        return (Path(folder) / f"{name}.pdf").read_bytes()


def _reason(output: str) -> str:
    if match := re.search(r"File `([^']+)' not found", output):
        return (f"LaTeX needs {match[1]}, which is not installed. Add its package with the MiKTeX "
                "Console or tlmgr.")
    error = re.search(r"^! (.+)$", output, re.M)
    line = re.search(r"^l\.(\d+) (.*)$", output, re.M)
    text = error[1] if error else "unknown error"
    return f"LaTeX stopped: {text}" + (f" (line {line[1]}: {line[2].strip()})" if line else "")
