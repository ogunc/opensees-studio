"""The seismic storey checks chapter of the report, and its Spanish.

Printed when the project has storeys and the results of its equivalent lateral
force cases (:mod:`services.storey_checks`): the spectrum scaling, then one
table per direction with its notes. :data:`SPANISH_STOREY` and
:data:`STOREY_PATTERNS` are its Spanish, which ``report_i18n`` reads; the
Results panel's Seismic checks tab uses them too (:func:`translated_table`).

No Qt.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Any

from opensees_studio.core import Project
from opensees_studio.core.i18n import resource
from opensees_studio.services.result_tables import ResultTable

_TEXTS = resource("es_report_storey_checks")
"""Its words in Spanish, data (``data/i18n/es_report_storey_checks.json``)."""

#: The chapter's words in the report's Spanish.
SPANISH_STOREY: dict[str, str] = _TEXTS["SPANISH_STOREY"]


def _es(text: str) -> str:
    return SPANISH_STOREY.get(text, text)


Rule = tuple[re.Pattern[str], str, dict[str, str]]


def _rules(key: str) -> list[Rule]:
    return [
        (re.compile(rule["pattern"]), rule["template"], rule["translate"]) for rule in _TEXTS[key]
    ]


#: The phrases that carry numbers or names: pattern, template ``{n}`` for
#: group n, and which groups are themselves translated (and how).
STOREY_PATTERNS: list[Rule] = _rules("patterns")
_EXEMPTION: list[Rule] = _rules("exemption")
_REDUNDANCY: list[Rule] = _rules("redundancy")


def _apply(rules: list[Rule], text: str) -> str | None:
    for pattern, template, translate in rules:
        match = pattern.match(text)
        if match:
            groups = [match.group(0), *match.groups()]
            parts = [
                _TRANSLATORS[translate[str(i)]](g) if str(i) in translate else g
                for i, g in enumerate(groups)
            ]
            return template.format(*parts)
    return None


def _exemption(text: str) -> str:
    found = _apply(_EXEMPTION, text)
    return _es(text) if found is None else found


def _redundancy(text: str) -> str:
    found = _apply(_REDUNDANCY, text)
    return _es(text) if found is None else found


_TRANSLATORS: dict[str, Callable[[str], str]] = {
    "phrase": _es,
    "exemption": _exemption,
    "redundancy": _redundancy,
}


def storey_phrase(text: str) -> str | None:
    """``text`` in Spanish when it is one of this chapter's phrases, else None."""
    if text in SPANISH_STOREY:
        return SPANISH_STOREY[text]
    return _apply(STOREY_PATTERNS, text)


def translated_table(table: ResultTable, language: str) -> ResultTable:
    """``table`` with its title, columns, notes and words in ``language``."""
    from opensees_studio.services.report_i18n import translate

    if language != "es":
        return table
    return ResultTable(
        translate(table.title, language),
        [translate(c, language) for c in table.columns],
        [[translate(v, language) if isinstance(v, str) else v for v in row] for row in table.rows],
        [translate(n, language) for n in table.notes],
    )


def storey_checks_section(
    project: Project,
    results: Mapping[int, Any],
    result_table: Callable[[ResultTable], str],
) -> str:
    """``<h2>`` with the scaling and the per-direction tables; '' when nothing applies."""
    from opensees_studio.services.storey_checks import storey_check_tables

    tables = storey_check_tables(project, results)
    if not tables:
        return ""
    return "<h2>Seismic storey checks</h2>" + "".join(result_table(t) for t in tables)


__all__ = [
    "SPANISH_STOREY",
    "STOREY_PATTERNS",
    "storey_checks_section",
    "storey_phrase",
    "translated_table",
]
