"""The words of the flange plate, gusset and HSS joint checks in Spanish.

The checks name their limit states in English as ``part: limit state (kind)``;
:func:`joint_phrase` rewrites one in Spanish piece by piece, so a new part or limit state is
one line of a table here. No Qt.
"""

from __future__ import annotations

import re

from opensees_studio.core.i18n import resource

_TEXTS = resource("es_steel_joints")

TITLE = "Flange plates, gussets and HSS joints — AISC 360-22"

SPANISH_STEEL_JOINTS: dict[str, str] = {
    **_TEXTS["SPANISH_STEEL_JOINTS"],
    TITLE: _TEXTS["SPANISH_STEEL_JOINTS_by_constant"]["TITLE"],
}

_PARTS: dict[str, str] = _TEXTS["_PARTS"]

_LIMITS: dict[str, str] = _TEXTS["_LIMITS"]
_KINDS: dict[str, str] = _TEXTS["_KINDS"]
_NAME = re.compile(
    r"^(?P<part>[^:]+): (?P<limit>.+?)(?: \((?P<kind>K|K, overlapped|T, Y|cross)\))?$"
)
_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(p), r) for p, r in _TEXTS["_PATTERNS"]
)


def joint_phrase(text: str) -> str | None:
    """``text`` in Spanish, or None when it is not one of these checks' strings."""
    if text in SPANISH_STEEL_JOINTS:
        return SPANISH_STEEL_JOINTS[text]
    if text == "eccentricity e/H":
        return "excentricidad e/H"
    for pattern, replacement in _PATTERNS:
        if pattern.match(text):
            return pattern.sub(replacement, text)
    found = _NAME.match(text)
    if found is None:
        return None
    part, limit, kind = found["part"], found["limit"], found["kind"]
    symbols = part in ("chord", "Continuity plates")  # "chord: H/t ≤ 35" keeps its symbols
    if limit not in _LIMITS and not symbols:
        return None
    out = f"{_PARTS.get(part, part)}: {_LIMITS.get(limit, limit)}"
    return f"{out} ({_KINDS[kind]})" if kind else out


__all__ = ["SPANISH_STEEL_JOINTS", "TITLE", "joint_phrase"]
