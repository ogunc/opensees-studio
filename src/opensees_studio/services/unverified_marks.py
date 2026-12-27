"""The mark "not yet verified" on the chapters of the report (:mod:`core.unverified`)."""

from __future__ import annotations

import html
import re
from typing import Any

from opensees_studio.core.i18n import resource
from opensees_studio.core.unverified import (
    NOTICE,
    Module,
    modules_of_case,
    modules_of_chapter,
)

_HEADING = re.compile(r"<h([23])(?:\s[^>]*)?>(.*?)</h\1>", re.S)

SPANISH_UNVERIFIED: dict[str, str] = resource("es_unverified")
"""The mark's words and the modules' titles in Spanish."""


def _note(modules: tuple[Module, ...]) -> str:
    # A run of text per title, so the report's translation finds each by itself.
    titles = "; ".join(f"<span>{html.escape(m.title)}</span>" for m in modules)
    return f"<p class='note'><b>{NOTICE}</b> {titles}.</p>"


def mark_chapters(body: str, project: Any) -> str:
    """``body`` with the mark under each heading whose chapter shows a marked module."""
    cases = {
        f"Results — {case.name or case.id}": modules_of_case(case.type)
        for case in project.analyses
        if modules_of_case(case.type)
    }

    def mark(match: re.Match[str]) -> str:
        heading = html.unescape(re.sub(r"<[^>]+>", "", match.group(2)))
        modules = modules_of_chapter(heading, project) or cases.get(heading, ())
        return match.group(0) + (_note(modules) if modules else "")

    return _HEADING.sub(mark, body)


__all__ = ["SPANISH_UNVERIFIED", "mark_chapters"]
