"""Find numbers in an AI answer that do not come from the data it was given."""

import re
from collections.abc import Iterator

_PREFIXED = re.compile(r"[\s~\\,]*(?:\\(?:mathrm|text)\{)?\s*[mkMGTμµ]?(?:eV|W|J|V|Pa|Hz|S|T)(?![a-z])")
_PERCENT = re.compile(r"\s*(?:\\?%|percent)")
_SMALL = 12  # whole numbers up to here are mostly counts, steps and k-point divisions
# A minus sign, but not the dash of a range (0.3-0.5), a name (PBE-0.5) or a list ("- 0.5").
_MINUS = re.compile(r"(?:(?<![\w.)\]}%$-])[-−–]|[=≈~<>]\s*[-−–]\s+|\bminus\s+)\$?$")
_NO_SIGN = re.compile(r"(?:[-−–±]|\\pm)\s*\$?$")  # a range or an error bar
# "0.3 eV below" and "lowered by 0.3 eV" are right for -0.3.
_DOWN = re.compile(
    r"\b(?:below|beneath|under|lower|less|small|decreas|reduc|drop|f[ae]ll|declin|shr[iau]nk|shorte|"
    r"contract|compress|releas|gain|los[est]|down|magnitude|absolute|negative|minus|opposite|"
    r"exothermic|stabili[sz])", re.I)


def unknown_numbers(answer: str, known: str) -> list[str]:
    """Return numbers of the answer that no known number gives by rounding or a unit prefix.

    A match does not prove that a statement is right. Code blocks are skipped, because
    recommended input files contain settings instead of results.
    """
    return list(dict.fromkeys(
        shown for shown, same, _, _ in _compare(answer, known) if not same))


def wrong_signs(answer: str, known: str) -> list[str]:
    """Return numbers of the answer that the data contain only with the opposite sign."""
    found = []
    for shown, same, text, start in _compare(answer, known):
        if not same or not float(shown):
            continue
        before = text[max(0, start - 20):start]
        if _MINUS.search(before):
            if min(same) >= 0:
                found.append(f"-{shown}")
        elif max(same) < 0 and not _NO_SIGN.search(before):
            first = max(text.rfind(end, 0, start) for end in (". ", "; ", "\n"))
            last = re.search(r"[.;]\s|\n|\Z", text[start:])
            if not _DOWN.search(text[first + 1:start + last.start()]):
                found.append(shown)
    return list(dict.fromkeys(found))


def _compare(answer: str, known: str) -> Iterator[tuple[str, list[float], str, int]]:
    """Yield each number of the answer, the known numbers it fits, the text and the position."""
    facts = {
        float(n.replace("−", "-"))
        for n in re.findall(r"(?:(?<![\w.)\]])[-−])?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", known)}
    text = re.sub(r"```.*?(?:```|\Z)|`[^`]*`", " ", answer, flags=re.S)
    text = re.sub(r"^\*Written by .*\*$", " ", text, flags=re.M)
    text = re.sub(r"\[\d+(?:\s*[,–-]\s*\d+)*\]", " ", text)  # citations such as [3]
    text = re.sub(r"[_^]\s*(?:\{[^{}]*\}|\S)", " ", text)  # Sc$_2$C, m$^{-1}$
    text = re.sub(r"(?<=\d)(?:,|\{,\})(?=\d{3}\b)", "", text)  # 1,000
    text = re.sub(r"\b[0-3]D\b|\b[A-Za-z]+\d\w*", " ", text)  # 2D, Sc2C, HSE06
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
        yield shown, [fact for fact in facts if any(
            abs(abs(fact) * scale - value) <= margin for scale in scales)], text, match.start()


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
