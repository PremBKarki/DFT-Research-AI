"""Results of automatic checks, shared by the VASP and Quantum ESPRESSO readers."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Finding:
    level: str  # "problem", "warning" or "good"
    text: str


def problem(text: str) -> Finding:
    return Finding("problem", text)


def warning(text: str) -> Finding:
    return Finding("warning", text)


def good(text: str) -> Finding:
    return Finding("good", text)
