"""The verification cases in Spanish: section, case and quantity names.

The names are written in English beside each case; the certificate and the
window (Help → Verify Calculations) show them in the interface's language.
:func:`spanish` puts a name together from these tables: a whole name, or its
parts around a colon or a last pair of brackets. A name made of symbols only
stays as it is. ``tests/integration/test_verification_record.py`` fails on a
name with English words left.
"""

from __future__ import annotations

from opensees_studio.core.i18n import resource
from opensees_studio.services.steel_joints_i18n import joint_phrase

_TEXTS = resource("es_verification")

SECTIONS: dict[str, str] = _TEXTS["SECTIONS"]

TITLES: dict[str, str] = _TEXTS["TITLES"]

QUANTITIES: dict[str, str] = _TEXTS["QUANTITIES"]

_ALL = {**SECTIONS, **TITLES, **QUANTITIES}


def spanish(text: str) -> str:
    """``text`` in Spanish: known as a whole, or part by part."""
    if text in _ALL:
        return _ALL[text]
    example, comma, joint = text.partition(", ")
    if comma and example.startswith("8.") and joint_phrase(joint):  # Design Guide 24
        return f"{example}, {joint_phrase(joint)}"
    if joint := joint_phrase(text) or "":
        return joint
    if text.endswith(")") and " (" in text:
        name, _, inside = text[:-1].partition(" (")
        return f"{spanish(name)} ({spanish(inside)})"
    if ": " in text:
        name, _, rest = text.partition(": ")
        return f"{spanish(name)}: {spanish(rest)}"
    return text


def named(text: str, language: str) -> str:
    """``text`` in ``language`` (``"en"`` or ``"es"``)."""
    return spanish(text) if language == "es" else text
