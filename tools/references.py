"""BibTeX records: safe keys, clean titles and simple reading of fields."""

import re
import unicodedata

from tools.material_comparison import latex_symbols
from tools.materials_database import _ELEMENTS

_KEY = re.compile(r"\s*@\w+\s*\{\s*([^,\s]+)\s*,")


def key(entry: str) -> str | None:
    match = _KEY.match(entry)
    return match[1] if match else None


def unique_keys(entries: list[str]) -> list[str]:
    """Give every entry its own plain key: doi.org can give two papers the same one."""
    used: set[str] = set()
    result = []
    for entry in entries:
        if match := _KEY.match(entry):
            plain = unicodedata.normalize("NFKD", match[1]).encode("ascii", "ignore").decode()
            base = name = re.sub(r"[^\w:.+/-]", "", plain) or "ref"
            count = 1
            while name.lower() in used:  # BibTeX ignores upper and lower case here
                count += 1
                name = f"{base}_{count}"
            used.add(name.lower())
            entry = entry[: match.start(1)] + name + entry[match.end(1) :]
        result.append(entry)
    return result


def fields(entry: str) -> dict[str, str]:
    """Read the fields of one entry. Nested braces are allowed."""
    found: dict[str, str] = {}
    match = _KEY.match(entry)
    place = match.end() if match else len(entry)
    while part := re.compile(r"[\s,]*([\w-]+)\s*=\s*").match(entry, place):
        start = place = part.end()
        if start >= len(entry):
            break
        opening = entry[start]
        if opening in '{"':
            depth, place = 0, start + 1
            while place < len(entry):
                char = entry[place]
                if char == "\\":
                    place += 1
                elif depth == 0 and char == ("}" if opening == "{" else '"'):
                    break
                elif char in "{}":
                    depth += 1 if char == "{" else -1
                place += 1
            found[part[1].lower()] = entry[start + 1 : place]
            place += 1
        else:
            place = re.compile(r"[^,}\s]*").match(entry, start).end()
            found[part[1].lower()] = entry[start:place]
    return found


# Only these are printed by common styles; links and ISSN would only cause problems.
_KEEP = ("author", "title", "journal", "booktitle", "publisher", "editor", "volume", "number",
         "pages", "year", "month", "doi", "note")


def clean(entry: str) -> str:
    """Rewrite an entry so that LaTeX prints it correctly."""
    values = fields(entry)
    kind = re.match(r"\s*@(\w+)", entry)
    lines = [f"@{kind[1].lower() if kind else 'misc'}{{{key(entry)},"]
    for name in _KEEP:
        if not (value := " ".join(values.get(name, "").split())):
            continue
        if name == "month" and re.fullmatch(r"[A-Za-z]{3}", value):
            lines.append(f"  {name} = {value.lower()},")
            continue
        if name != "doi":
            value = _text(value)
        if name in ("title", "booktitle"):
            value = _protect(value)
        lines.append(f"  {name} = {{{value}}},")
    return "\n".join([*lines, "}"])


def _text(value: str) -> str:
    # Some records write < and > as {$\less$} and {$\greater$}.
    value = re.sub(r"\{?\$\\less\$\}?", "<", value)
    value = re.sub(r"\{?\$\\greater\$\}?", ">", value)
    value = re.sub(r"\s*<(sub|sup)>\s*(.*?)\s*</\1>(\s+(?:[A-Z][a-z]?)+\b)?", _script, value)
    value = re.sub(r"</?[a-zA-Z][^<>]*>", "", value).replace("&amp;", "&")
    value = value.replace("\u2010", "-").replace("\u2011", "-").replace("\u2013", "--")
    value = re.sub(r"(?<!\\)([&%#])", r"\\\1", value)
    return latex_symbols(value)


def _script(match: re.Match) -> str:
    script = f"$_{{{match[2]}}}$" if match[1] == "sub" else f"$^{{{match[2]}}}$"
    following = match[3] or ""
    # Publishers put spaces inside formulas: "Ti <sub>3</sub> AlC" is Ti3AlC.
    symbols = re.findall(r"[A-Z][a-z]?", following)
    return script + (following.strip() if set(symbols) <= _ELEMENTS | {"T"} else following)


def _protect(title: str) -> str:
    """Keep capitals as in MXene, DFT and Sc2C; styles write other words in lower case."""
    def word(match: re.Match) -> str:
        text = match[0]
        inner = re.search(r"\w[^\W\d_]*[A-Z]|^[A-Z]$|[A-Za-z]\d|[A-Z][a-z]?\$_|\d[A-Z]", text)
        return f"{{{text}}}" if inner and "{\\" not in text else text

    return re.sub(r"[^\s,()\-]+", word, title)
