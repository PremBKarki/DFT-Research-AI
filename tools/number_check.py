"""Find numbers in an AI answer that do not come from the data it was given."""

import re

_PREFIXED = re.compile(r"[\s~\\,]*(?:\\(?:mathrm|text)\{)?\s*[mkMGTμµ]?(?:eV|W|J|V|Pa|Hz|S|T)(?![a-z])")
_PERCENT = re.compile(r"\s*(?:\\?%|percent)")
_SMALL = 12  # whole numbers up to here are mostly counts, steps and k-point divisions


def unknown_numbers(answer: str, known: str) -> list[str]:
    """Return numbers of the answer that no known number gives by rounding or a unit prefix.

    A match does not prove that a statement is right. Code blocks are skipped, because
    recommended input files contain settings instead of results.
    """
    facts = {abs(float(n)) for n in re.findall(r"\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", known)}
    text = re.sub(r"```.*?(?:```|\Z)|`[^`]*`", " ", answer, flags=re.S)
    text = re.sub(r"^\*Written by .*\*$", " ", text, flags=re.M)
    text = re.sub(r"\[\d+(?:\s*[,–-]\s*\d+)*\]", " ", text)  # citations such as [3]
    text = re.sub(r"[_^]\s*(?:\{[^{}]*\}|\S)", " ", text)  # Sc$_2$C, m$^{-1}$
    text = re.sub(r"(?<=\d)(?:,|\{,\})(?=\d{3}\b)", "", text)  # 1,000
    text = re.sub(r"\b[0-3]D\b|\b[A-Za-z]+\d\w*", " ", text)  # 2D, Sc2C, HSE06
    found = []
    for match in re.finditer(r"(?<![\w.])\d+(?:\.\d+)?", text):
        shown = match[0]
        value, digits = float(shown), len(shown.partition(".")[2])
        if not digits and value <= _SMALL:
            continue
        margin = 0.5 * 10**-digits + 1e-9 * value
        scales = [1.0]
        if _PREFIXED.match(text, match.end()):  # eV and meV, GPa and TPa
            scales += [1e3, 1e-3]
        if _PERCENT.match(text, match.end()):
            scales.append(1e2)
        elif value <= 1:
            scales.append(1e-2)  # a percentage given as a fraction
        if not any(abs(fact * scale - value) <= margin for fact in facts for scale in scales):
            found.append(shown)
    return list(dict.fromkeys(found))


def input_problems(answer: str) -> list[str]:
    """Check INCAR files that the AI wrote with the same rules as the user's own files."""
    from tools.vasp_inputs import check_inputs

    found = []
    for block in re.findall(r"```[^\n]*\n(.*?)(?:```|\Z)", answer, flags=re.S):
        tags = re.findall(r"^[ \t]*([A-Z][A-Z_]{3,})[ \t]*=", block, re.M)
        # Quantum ESPRESSO files have & sections and lower-case names.
        if len({"ENCUT", "ISMEAR", "EDIFF", "IBRION", "ISIF", "NSW", "ISPIN", "PREC"} & set(tags)) >= 2:
            found += [f.text for f in check_inputs(block, None, None, []) if f.level != "good"]
    return list(dict.fromkeys(found))
