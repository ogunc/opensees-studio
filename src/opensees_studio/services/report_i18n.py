"""The report in Spanish: a translation of the words the report prints.

The report body is built in English (:mod:`services.report`); this module
rewrites its *text* — never tags, attributes or the embedded drawing — through
an exact-phrase table and a short list of patterns for the phrases that carry
numbers or names ("Results — DEAD", "Storey drift — limit 0.02, …"). A column
heading with a unit ("Elevation [m]") is translated without its unit. The texts
are data, ``data/i18n/es_report.json``: no Spanish in the source.

What the table does not know stays in English, so a section added to the
report later still prints, untranslated, until its phrases are added to
:data:`SPANISH`. User data (case, pattern, section and material names) is not
in the table and is never translated.
"""

from __future__ import annotations

import html
import re

from opensees_studio.core.i18n import resource

_TEXTS = resource("es_report")

SPANISH: dict[str, str] = _TEXTS["phrases"]
"""English phrase → Spanish, matched on a whole text run (or a heading without its unit)."""

#: Phrases that carry numbers or names: pattern and replacement.
_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(pattern), repl) for pattern, repl in _TEXTS["patterns"]
]


def _rc_summary(m: re.Match[str]) -> str:
    """The concrete frame check's summary line."""
    text: str = _TEXTS["rc_summary"].format(m[1], m[2], m[3], _phrase(m[4]), m[5])
    if m[6]:
        text += _TEXTS["rc_summary_joints"].format(m[6], m[7])
    return text


_RC_SUMMARY = re.compile(
    r"^(\d+) RC member\(s\) checked, (\d+) over the limit; largest ratio ([\d.]+) "
    r"\((.+), member (\d+)\)\.(?: (\d+) joint check\(s\), (\d+) over the limit\.)?$"
)


# Design → Slabs.
_PATTERNS += [(re.compile(p), r) for p, r in _TEXTS["slab_patterns"]]

_WORDS = re.compile(r"\b(\d+) (joint|member|area|imposed)\b")
_WORD_ES: dict[str, str] = _TEXTS["words"]
_LIST_PREFIX = re.compile(r"\b(Combination|Case|case)\b")
_LIST_ES: dict[str, str] = _TEXTS["list_words"]
_UNIT = re.compile(r"^(.+?) (\[[^\]]*\])$")
_NUMBERED = re.compile(r"^(\d+(?:\.\d+)?\xa0\xa0)(.+)$", re.DOTALL)
"""A numbered heading or contents row ("2.1  Peaks"): the number stays, the title is translated."""
_PAREN = re.compile(r"^(.+) \((supports)\)$")


_CLAUSE = re.compile(r"^(AISI S100-16 )?[A-J]\d[\w.\-]*( |$)")
"""An equation name of the design checks ("F2-1 yielding", "H1-1b")."""


def _phrase(text: str) -> str:
    from opensees_studio.services.bar_schedule_tables import SPANISH_BARS
    from opensees_studio.services.design_i18n import SPANISH_DESIGN, translate_design
    from opensees_studio.services.moment_connection_check import SPANISH_MOMENT_CONNECTIONS
    from opensees_studio.services.nsp_check import SPANISH_NSP
    from opensees_studio.services.report_concrete import SPANISH_RC
    from opensees_studio.services.report_footings import SPANISH_FOOTING
    from opensees_studio.services.report_live_load import SPANISH_LIVE_LOAD
    from opensees_studio.services.report_mats import SPANISH_MATS
    from opensees_studio.services.report_pile_caps import SPANISH_PILE_CAPS
    from opensees_studio.services.report_slabs import SPANISH_SLABS
    from opensees_studio.services.report_storey_checks import SPANISH_STOREY, storey_phrase
    from opensees_studio.services.steel_joints_i18n import joint_phrase
    from opensees_studio.services.unverified_marks import SPANISH_UNVERIFIED
    from opensees_studio.services.wall_i18n import wall_phrase

    if text in SPANISH:
        return SPANISH[text]
    if text in SPANISH_UNVERIFIED:
        return SPANISH_UNVERIFIED[text]
    if text in SPANISH_RC:
        return SPANISH_RC[text]
    if text in SPANISH_NSP:
        return SPANISH_NSP[text]
    if text in SPANISH_MOMENT_CONNECTIONS:
        return SPANISH_MOMENT_CONNECTIONS[text]
    if text in SPANISH_SLABS:
        return SPANISH_SLABS[text]
    wall = wall_phrase(text)
    if wall is not None:
        return wall
    joint = joint_phrase(text)
    if joint is not None:
        return joint
    if text in SPANISH_PILE_CAPS:
        return SPANISH_PILE_CAPS[text]
    if text in SPANISH_MATS:
        return SPANISH_MATS[text]
    if text in SPANISH_FOOTING:
        return SPANISH_FOOTING[text]
    if text in SPANISH_LIVE_LOAD:
        return SPANISH_LIVE_LOAD[text]
    if text in SPANISH_DESIGN:
        return SPANISH_DESIGN[text]
    if text in SPANISH_BARS:
        return SPANISH_BARS[text]
    storey = storey_phrase(text)
    if storey is not None:
        return storey
    wall = wall_phrase(text)
    if wall is not None:
        return wall
    joint = joint_phrase(text)
    if joint is not None:
        return joint
    if text in SPANISH_PILE_CAPS:
        return SPANISH_PILE_CAPS[text]
    if text in SPANISH_MATS:
        return SPANISH_MATS[text]
    if text in SPANISH_LIVE_LOAD:
        return SPANISH_LIVE_LOAD[text]
    if text in SPANISH_BARS:
        return SPANISH_BARS[text]
    if _CLAUSE.match(text):
        return translate_design(text, "es")
    for pattern, repl in _PATTERNS:
        if pattern.match(text):
            return pattern.sub(repl, text)
    summary = _RC_SUMMARY.match(text)
    if summary:
        return _rc_summary(summary)
    unit = _UNIT.match(text)
    if unit and unit.group(1) in SPANISH:
        return f"{SPANISH[unit.group(1)]} {unit.group(2)}"
    if unit and unit.group(1) in SPANISH_STOREY:
        return f"{SPANISH_STOREY[unit.group(1)]} {unit.group(2)}"
    for table in (SPANISH_MATS, SPANISH_LIVE_LOAD, SPANISH_BARS):
        if unit and unit.group(1) in table:
            return f"{table[unit.group(1)]} {unit.group(2)}"
    if unit and unit.group(1) in SPANISH_MATS:
        return f"{SPANISH_MATS[unit.group(1)]} {unit.group(2)}"
    if unit and unit.group(1) in SPANISH_LIVE_LOAD:
        return f"{SPANISH_LIVE_LOAD[unit.group(1)]} {unit.group(2)}"
    if unit and unit.group(1) in SPANISH_BARS:
        return f"{SPANISH_BARS[unit.group(1)]} {unit.group(2)}"
    paren = _PAREN.match(text)
    if paren:
        return f"{_phrase(paren.group(1))} ({_TEXTS['parentheses'][paren.group(2)]})"
    if _WORDS.search(text):
        return _WORDS.sub(lambda m: f"{m.group(1)} {_WORD_ES[m.group(2)]}", text)
    if _LIST_PREFIX.search(text) and ("'" in text or "Combination " in text or "Case " in text):
        return _LIST_PREFIX.sub(lambda m: _LIST_ES[m.group(1)], text)
    return text


def translate(text: str, language: str = "en") -> str:
    """One phrase in ``language`` (unchanged in English or when the table does not know it)."""
    if language != "es":
        return text
    stripped = text.strip()
    if not stripped:
        return text
    numbered = _NUMBERED.match(stripped)
    out = numbered.group(1) + _phrase(numbered.group(2)) if numbered else _phrase(stripped)
    return text.replace(stripped, out) if out != stripped else text


_TEXT = re.compile(r"(<style\b.*?</style>)|>([^<>]+)<", re.DOTALL | re.IGNORECASE)


def translate_html(page: str, language: str = "en") -> str:
    """``page`` with every text run between tags translated; tags and styles untouched."""
    if language != "es":
        return page

    def run(match: re.Match[str]) -> str:
        if match.group(1):
            return match.group(1)
        raw = match.group(2)
        text = html.unescape(raw)
        out = translate(text, language)
        return match.group(0) if out == text else f">{html.escape(out, quote=False)}<"

    return _TEXT.sub(run, page)
