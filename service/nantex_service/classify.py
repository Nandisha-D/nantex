"""Guesses what kind of document was compiled. Only the label is ever recorded."""

import re

_CLASS = re.compile(r"\\documentclass(?:\s*\[[^\]]*\])?\s*\{([^}]+)\}")
_HEADING = re.compile(r"\\(?:cv|res(?:ume)?)?(?:section|chapter)\*?\s*(?:\[[^\]]*\])?\s*\{((?:[^{}]|\{[^{}]*\})*)\}", re.I)
_RESUME_CLASS = re.compile(r"cv|resume|résumé", re.I)
_RESUME_HEADING = re.compile(
    r"\b(experience|education|skills|employment|projects|certifications?|achievements|summary)\b", re.I
)
_REPORT_CLASSES = {"report", "book", "memoir", "scrreprt", "scrbook", "thesis"}


def classify(files: dict[str, str]) -> str:
    text = "\n".join(files.values())
    text = re.sub(r"(?<!\\)%.*", "", text)
    match = _CLASS.search(text)
    name = match.group(1).strip().lower() if match else ""
    if _RESUME_CLASS.search(name):
        return "resume"
    headings = {
        word.lower() for heading in _HEADING.findall(text) for word in _RESUME_HEADING.findall(heading)
    }
    if len(headings & {"experience", "education", "skills", "employment"}) >= 2:
        return "resume"
    if name in _REPORT_CLASSES or "\\tableofcontents" in text or "\\begin{abstract}" in text:
        return "report"
    return "other"
