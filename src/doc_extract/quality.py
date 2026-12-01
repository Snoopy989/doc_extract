"""Checks that turn what we read into a list of issues for review.

Every check is a simple count, so the result is the same every time. Thresholds are
named constants at the top so they are easy to find and tune.
"""

from __future__ import annotations

import re

from .models import Issue, Severity

#: At least this share of a page's characters must be unreadable to call the page garbled.
GARBLED_SHARE = 0.05
#: A page needs at least this many characters before the garbled check is trusted.
GARBLED_MIN_CHARS = 20
#: Share of pages with no text at which a document counts as mostly empty.
MOSTLY_EMPTY_SHARE = 0.5
#: Documents shorter than this many pages are not expected to have an outline.
OUTLINE_MIN_PAGES = 10
#: Word files with fewer paragraphs than this are not expected to have headings.
HEADINGS_MIN_PARAGRAPHS = 50
#: A page with this many maths symbols is probably holding equations.
EQUATION_SYMBOLS = 15
#: This many neighbouring lines of mostly numbers look like a table.
TABLE_LINES = 4
TABLE_NUMBERS_PER_LINE = 3

_UNREADABLE = re.compile(r"[\ufffd\ue000-\uf8ff\x01-\x08\x0b\x0c\x0e-\x1f]|\(cid:\d+\)")
_MATH = re.compile(r"[\u2200-\u22ff\u2a00-\u2aff\u0391-\u03c9\u00b1]")
_NUMBER = re.compile(r"^[-+(]?\$?\d[\d,.]*%?\)?$")
_JUNK_TITLE = re.compile(
    r"^(untitled|microsoft word\s*-.*|.*\.(docx?|pdf|tex|indd|pptx?))$", re.IGNORECASE
)


def issue(code: str, severity: Severity, detail: str, pages: list[int] | None = None) -> Issue:
    return Issue(code, severity, detail, tuple(pages or ()))


def is_junk_title(title: str) -> bool:
    """True for titles that are really a file name or a program default."""
    return bool(_JUNK_TITLE.match(title.strip()))


def is_garbled(text: str) -> bool:
    if len(text) < GARBLED_MIN_CHARS:
        return False
    bad = sum(len(m.group(0)) for m in _UNREADABLE.finditer(text))
    return bad / len(text) >= GARBLED_SHARE


def has_equations(text: str) -> bool:
    return len(_MATH.findall(text)) >= EQUATION_SYMBOLS


def has_table(text: str) -> bool:
    run = 0
    for line in text.splitlines():
        numbers = sum(1 for token in line.split() if _NUMBER.match(token))
        run = run + 1 if numbers >= TABLE_NUMBERS_PER_LINE else 0
        if run >= TABLE_LINES:
            return True
    return False


def pages_text(label: str, pages: list[int], total: int) -> str:
    return f"{len(pages)} of {total} pages {label}"


def sort_issues(issues: list[Issue]) -> tuple[Issue, ...]:
    order = {"error": 0, "warning": 1, "info": 2}
    return tuple(sorted(issues, key=lambda i: (order[i.severity], i.code)))
