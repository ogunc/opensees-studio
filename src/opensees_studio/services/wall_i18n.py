"""The wall checks' own words in Spanish, for the report and the Concrete Walls dialog.

A check of :mod:`services.concrete_walls`, :mod:`services.ordinary_walls` or
:mod:`services.coupling_beams` is named ``"Shear, Story1"``: the part before the
comma is looked up, the member's label stays. No Qt.
"""

from __future__ import annotations

import re

from opensees_studio.core.i18n import resource

_TEXTS = resource("es_walls")

SPANISH_WALLS: dict[str, str] = _TEXTS["SPANISH_WALLS"]

_PATTERNS: list[tuple[re.Pattern[str], str]] = [(re.compile(p), r) for p, r in _TEXTS["_PATTERNS"]]


def wall_phrase(text: str) -> str | None:
    """``text`` in Spanish, or None when it is not one of the wall checks' own."""
    if text in SPANISH_WALLS:
        return SPANISH_WALLS[text]
    for pattern, spanish in _PATTERNS:
        if pattern.match(text):
            return pattern.sub(spanish, text)
    head, comma, label = text.rpartition(", ")
    if comma and head in SPANISH_WALLS:
        return f"{SPANISH_WALLS[head]}, {label}"
    head, bracket, unit = text.rpartition(" [")
    if bracket and head in SPANISH_WALLS:
        return f"{SPANISH_WALLS[head]} [{unit}"
    return None


__all__ = ["SPANISH_WALLS", "wall_phrase"]
