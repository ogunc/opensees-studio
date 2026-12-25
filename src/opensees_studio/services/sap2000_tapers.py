"""The segments of a SAP2000 nonprismatic section, as its text table names them.

A segment runs between two prismatic sections and says how EI33 and EI22 vary
between them (``EI33Var``, ``EI22Var``). Its length is absolute or variable:
absolute lengths are used as given, or scaled down together when they do not fit
the member, and what they leave is shared among the variable segments in
proportion to their lengths. A definition with both therefore depends on the
member it is assigned to, and :func:`segment_fractions` resolves it for one.

No Qt, no OpenSeesPy, no units: the importer scales the lengths.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, cast

Variation = Literal["linear", "parabolic", "cubic"]
LengthType = Literal["absolute", "relative", "variable"]

_LENGTH_FIELD: dict[str, str] = {
    "absolute": "AbsLength",
    "relative": "RelLength",
    "variable": "VarLength",
}
_VARIATIONS = ("linear", "parabolic", "cubic")


@dataclass(frozen=True)
class TaperSegment:
    """One row of ``FRAME SECTION PROPERTIES 05 - NONPRISMATIC``."""

    start: str
    end: str
    length_type: LengthType
    length: float
    ei33: Variation
    ei22: Variation


def _variation(row: dict[str, str], field: str, default: str) -> Variation:
    text = row.get(field) or default
    value = text.strip().lower()
    if value not in _VARIATIONS:
        raise ValueError(f"has {field} {text!r}; expected Linear, Parabolic or Cubic.")
    return cast(Variation, value)


def read_segment(row: dict[str, str]) -> TaperSegment:
    """The segment a table row holds. Raises ``ValueError`` with what is wrong with it."""
    text = row.get("LengthType", "Absolute")
    length_type = text.strip().lower()
    if length_type not in _LENGTH_FIELD:
        raise ValueError(f"has LengthType {text!r}; expected Absolute, Variable or Relative.")
    field = _LENGTH_FIELD[length_type]
    try:
        length = float(row.get(field) or 0.0)
    except ValueError:
        raise ValueError(f"has {field} {row.get(field)!r}, which is not a number.") from None
    if not 0.0 < length < float("inf"):
        raise ValueError(f"needs a positive {field}, not {row.get(field)!r}.")
    ei33 = _variation(row, "EI33Var", "Linear")
    return TaperSegment(
        start=row.get("StartSect", ""),
        end=row.get("EndSect", ""),
        length_type=cast(LengthType, length_type),
        length=length,
        ei33=ei33,
        ei22=_variation(row, "EI22Var", ei33),
    )


def depends_on_member_length(segments: list[TaperSegment]) -> bool:
    """Absolute and variable lengths together: the shares follow the member's length."""
    types = {s.length_type for s in segments}
    return "absolute" in types and "variable" in types


def segment_fractions(segments: list[TaperSegment], clear_length: float) -> list[float]:
    """Each segment's share of a member ``clear_length`` long (in the table's unit)."""
    absolute = sum(s.length for s in segments if s.length_type == "absolute")
    variable = sum(s.length for s in segments if s.length_type != "absolute")
    scale = min(1.0, clear_length / absolute) if absolute > 0.0 else 1.0
    remaining = max(0.0, 1.0 - absolute * scale / clear_length)
    return [
        s.length * scale / clear_length
        if s.length_type == "absolute"
        else remaining * s.length / variable
        for s in segments
    ]
