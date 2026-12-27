"""Find numbers in an AI answer that do not come from the data it was given."""

import re

_SCALES = (1, 1e3, 1e-3, 1e2, 1e-2)  # eV and meV, fractions and percent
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
        if not any(abs(fact * scale - value) <= margin for fact in facts for scale in _SCALES):
            found.append(shown)
    return list(dict.fromkeys(found))
