"""Open-web steel joists and joist girders checked against SJI load tables (SJI 100-2020).

Read from SJI 100-2020 (Standard Specifications and the K, LH and DLH load
tables, and the notes of those tables) and the Vulcraft V2020 manual:

* A load table gives, per designation and span, the **total** load the joist
  carries (factored for LRFD, service for ASD; plf) and, in red, the
  **unfactored live load that deflects it span/360**. Values between tabulated
  spans are interpolated linearly; spans shorter than the table are capped at
  825 plf LRFD (550 plf ASD) total and 550 plf red.
* The red load is prorated for other limits: span/240 carries 360/240 times
  it, never more than the total capacity (ASD).
* Section 5.10: live load deflection span/360 for floors; roofs span/360 under
  plaster ceilings, span/240 otherwise.
* Approximate moment of inertia of a K, LH or DLH joist:
  ``Ij = 26.767 W360 (L - 0.33)³ 10⁻⁶`` in⁴ (``W360`` the red load in plf, ``L``
  the span in ft); it leaves shear out (Vulcraft: deflection × 1.15).
* Joist girder ``dGNnPk``: depth ``d`` in., ``N`` joist spaces, point load ``P``
  kips at each panel point (``K`` service, ``F`` factored); its moment of
  inertia ``I = 0.027 N P L d`` in⁴ (``P`` service kips, ``L`` ft; 0.018 with a
  factored ``P``).

The tables are the user's: a catalog is imported from their own copy (see
``services.joist_catalog``); nothing here ships them. Units are SJI's (plf,
ft, in., kips); callers convert.
"""

from __future__ import annotations

import itertools
import math
import re
from dataclasses import dataclass, field
from typing import Literal

from opensees_studio.core.design.calc import CalcStep, LimitStateCheck
from opensees_studio.core.number_format import format_number

Method = Literal["LRFD", "ASD"]

#: Load table notes: the most a joist carries on a span shorter than tabulated, plf.
SHORT_SPAN_TOTAL = {"LRFD": 825.0, "ASD": 550.0}
SHORT_SPAN_RED = 550.0
#: Vulcraft V2020 serviceability: the joist's shear adds about 15 % to its deflection.
SHEAR_DEFLECTION = 1.15


def _fmt(value: float) -> str:
    return format_number(value)


@dataclass(frozen=True)
class JoistTableRow:
    """One designation of a load table: spans (ft) with total and red (L/360) loads (plf)."""

    designation: str
    depth: float
    weight: float
    method: Method
    spans: tuple[float, ...]
    total: tuple[float, ...]
    red: tuple[float | None, ...]

    @property
    def series(self) -> str:
        match = re.match(r"^\d+(KCS|DLH|LH|K)", self.designation.upper())
        return match.group(1) if match else ""


def _interpolate(
    spans: tuple[float, ...], values: tuple[float | None, ...], span: float
) -> float | None:
    pairs = [(s, v) for s, v in zip(spans, values, strict=True) if v is not None]
    if not pairs:
        return None
    if span > pairs[-1][0] + 1e-9:
        return None
    if span <= pairs[0][0]:
        return pairs[0][1]
    for (s0, v0), (s1, v1) in itertools.pairwise(pairs):
        if s0 <= span <= s1:
            return v0 + (v1 - v0) * (span - s0) / (s1 - s0) if s1 > s0 else v0
    return None


def table_loads(row: JoistTableRow, span: float) -> tuple[float, float | None] | None:
    """``(total, red)`` at ``span`` ft, interpolated; None past the longest tabulated span."""
    total = _interpolate(row.spans, tuple(row.total), span)
    if total is None:
        return None
    red = _interpolate(row.spans, row.red, span)
    if row.spans and span < row.spans[0]:
        total = min(total, SHORT_SPAN_TOTAL[row.method]) if total else SHORT_SPAN_TOTAL[row.method]
        red = min(red, SHORT_SPAN_RED) if red is not None else None
    return total, red


def joist_inertia(red_plf: float, span_ft: float) -> float:
    """``26.767 W360 (L - 0.33)³ 10⁻⁶`` in⁴: the approximate gross I of a K, LH or DLH joist."""
    return 26.767 * red_plf * max(span_ft - 0.33, 0.0) ** 3 * 1e-6


@dataclass(frozen=True)
class JoistGirder:
    """A joist girder designation ``dGNnPk``: depth (in.), spaces, panel load (kips)."""

    depth: float
    spaces: int
    load: float
    factored: bool

    @property
    def name(self) -> str:
        return f"{_fmt(self.depth)}G{self.spaces}N{_fmt(self.load)}{'F' if self.factored else 'K'}"


_GIRDER = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*G\s*(\d+)\s*N\s*(\d+(?:\.\d+)?)\s*([KF])\s*$", re.I)


def parse_girder(text: str) -> JoistGirder:
    """``44G8N15.5K`` → depth 44 in., 8 spaces, 15.5 kips service (``F``: factored).

    Raises:
        ValueError: not a joist girder designation.
    """
    match = _GIRDER.match(text)
    if match is None:
        raise ValueError(f"{text!r} is not a joist girder designation such as 44G8N15.5K.")
    return JoistGirder(
        float(match.group(1)),
        int(match.group(2)),
        float(match.group(3)),
        match.group(4).upper() == "F",
    )


def girder_inertia(girder: JoistGirder, span_ft: float) -> float:
    """``0.027 N P L d`` in⁴ with ``P`` service kips (``0.018`` with a factored ``P``)."""
    factor = 0.018 if girder.factored else 0.027
    return factor * girder.spaces * girder.load * span_ft * girder.depth


@dataclass
class JoistResult:
    """The checks of one joist or joist girder, in SJI units."""

    name: str
    checks: list[LimitStateCheck] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    inertia: float = 0.0

    @property
    def ratio(self) -> float:
        return max((c.ratio for c in self.checks), default=0.0)

    @property
    def ok(self) -> bool:
        return bool(self.checks) and self.ratio <= 1.0 + 1e-9


def _ratio(demand: float, capacity: float) -> float:
    if capacity <= 0.0:
        return math.inf if demand > 0.0 else 0.0
    return demand / capacity


def check_joist(
    row: JoistTableRow,
    span: float,
    total: float,
    live: float | None,
    limit: float = 360.0,
) -> JoistResult:
    """A joist of ``span`` ft under ``total`` plf (factored LRFD, service ASD) and ``live`` plf.

    ``live`` is the unfactored live load for the deflection, against the red load
    prorated to span/``limit``.
    """
    result = JoistResult(row.designation)
    loads = table_loads(row, span)
    if loads is None:
        result.notes.append(
            f"{row.designation}: a span of {_fmt(span)} ft is past the table "
            f"({_fmt(row.spans[-1]) if row.spans else '-'} ft)."
        )
        return result
    capacity, red = loads
    word = "factored" if row.method == "LRFD" else "service"
    result.checks.append(
        LimitStateCheck(
            "Total load (load table)",
            f"SJI 100-2020 {row.method} table, {word}",
            total,
            capacity,
            _ratio(total, capacity),
            (
                CalcStep("L", "span", "", span),
                CalcStep("w", f"{word} total load incl. self weight", "", total),
                CalcStep("w table", "interpolated between spans", "", capacity),
            ),
        )
    )
    if red is not None:
        allowable = red * 360.0 / limit
        if row.method == "ASD":
            allowable = min(allowable, capacity)
        result.inertia = joist_inertia(red, span)
        if live is not None:
            result.checks.append(
                LimitStateCheck(
                    "Live load deflection",
                    f"5.10, L/{_fmt(limit)}: red load × 360/{_fmt(limit)}",
                    live,
                    allowable,
                    _ratio(live, allowable),
                    (
                        CalcStep("W360", "red load (L/360)", "", red),
                        CalcStep("Ij", "26.767 W360 (L - 0.33)³ 10⁻⁶", "", result.inertia),
                    ),
                )
            )
    elif live is not None:
        result.notes.append(f"{row.designation}: the table gives no L/360 load at this span.")
    return result


def check_joist_girder(
    girder: JoistGirder,
    span: float,
    panel_load: float,
    live_deflection: float | None = None,
    limit: float = 360.0,
) -> JoistResult:
    """A joist girder of ``span`` ft against its designation's panel point load.

    ``panel_load`` is in the designation's terms (kips, factored for ``F``,
    service for ``K``); ``live_deflection`` (in.) is compared with span/``limit``.
    """
    result = JoistResult(girder.name)
    word = "factored" if girder.factored else "service"
    result.inertia = girder_inertia(girder, span)
    result.checks.append(
        LimitStateCheck(
            "Panel point load",
            f"designation P ({word})",
            panel_load,
            girder.load,
            _ratio(panel_load, girder.load),
            (
                CalcStep("N", "joist spaces", "", float(girder.spaces)),
                CalcStep(
                    "I",
                    "0.018 N P L d" if girder.factored else "0.027 N P L d",
                    f"d = {_fmt(girder.depth)}",
                    result.inertia,
                ),
            ),
        )
    )
    if live_deflection is not None:
        allowable = span * 12.0 / limit
        result.checks.append(
            LimitStateCheck(
                "Live load deflection",
                f"L/{_fmt(limit)}",
                abs(live_deflection),
                allowable,
                _ratio(abs(live_deflection), allowable),
                (),
            )
        )
    return result


__all__ = [
    "SHEAR_DEFLECTION",
    "JoistGirder",
    "JoistResult",
    "JoistTableRow",
    "check_joist",
    "check_joist_girder",
    "girder_inertia",
    "joist_inertia",
    "parse_girder",
    "table_loads",
]
