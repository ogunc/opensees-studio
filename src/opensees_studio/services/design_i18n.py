"""The design checks' own words in Spanish, for the calculation memory.

The design engine (:mod:`core.design`, :mod:`services.steel_design`) names its
limit states, its calculation steps and its notes in English. The memory prints
them in the reader's language: :func:`translate_design` rewrites one of those
strings through an exact table, then through patterns for the strings that
carry numbers, then through the phrases inside an equation name
("F2-2 inelastic LTB" → "F2-2 PLT inelástico"). Clause numbers, symbols and
formulas stay as they are; what the tables do not know stays in English, as in
:mod:`services.report_i18n`. The texts are data, ``data/i18n/es_design.json``.
No Qt.
"""

from __future__ import annotations

import re

from opensees_studio.core.i18n import resource
from opensees_studio.services.steel_joints_i18n import joint_phrase
from opensees_studio.services.wall_i18n import wall_phrase

_TEXTS = resource("es_design")

#: Whole strings: limit states, calculation steps, statuses, member notes.
SPANISH_DESIGN: dict[str, str] = _TEXTS["phrases"]

#: Phrases inside an equation or a step name, after its clause number. Longest first.
_PHRASES: tuple[tuple[str, str], ...] = tuple((en, es) for en, es in _TEXTS["inside"])
_PHRASE = re.compile(
    r"\b(" + "|".join(re.escape(en) for en, _ in _PHRASES) + r")\b",
)
_PHRASE_ES = dict(_PHRASES)
_ABOUT = re.compile(r"\babout ([xyz])\b")
_FROM = re.compile(r"^(\S+) from ")
_TO = re.compile(r"\b([A-Z]\d[\w.-]*) to ([A-Z]\d[\w.-]*)")

#: Strings that carry numbers or names: pattern and replacement.
_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(pattern), repl) for pattern, repl in _TEXTS["patterns"]
]


def _phrases(text: str) -> str:
    """``text`` with its known phrases, ``about x`` and a leading ``from`` in Spanish."""
    out = _PHRASE.sub(lambda m: _PHRASE_ES[m.group(1)], text)
    out = _ABOUT.sub(_TEXTS["about"], out)
    out = _TO.sub(_TEXTS["to"], out)
    return _FROM.sub(_TEXTS["from"], out)


def translate_design(text: str, language: str = "en") -> str:
    """One string of the design engine in ``language`` (unchanged in English)."""
    if language != "es" or not text:
        return text
    if text in SPANISH_DESIGN:
        return SPANISH_DESIGN[text]
    wall = wall_phrase(text)
    if wall is not None:
        return wall
    joint = joint_phrase(text)
    if joint is not None:
        return joint
    for pattern, repl in _PATTERNS:
        if pattern.match(text):
            return pattern.sub(repl, text)
    if " - " in text:  # "Major flexure - F2-1 yielding": each side on its own
        return " - ".join(translate_design(part, language) for part in text.split(" - "))
    return _phrases(text)


__all__ = ["SPANISH_DESIGN", "translate_design"]
