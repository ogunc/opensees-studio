"""Design → Live Load Reduction: the factor of every beam and column, and its use in design.

The analysis runs with the full live load. The member checks then read each
reducible live case's diagrams times the member's own factor
(:func:`reduced_fields`), so every combination, at whatever factor it takes the
live load, uses the reduced one: the way SAP2000 and ETABS do it. The areas
come from the model (:mod:`core.tributary_areas`), the factors from the code
(:mod:`core.design.live_load_reduction`), and either can be typed per element.

Used by the steel frame check, the concrete frame check and reinforcement and
the composite beams. The slabs, shell walls, deflections, base plates, footings,
piles and reactions keep the full live load (RNC-07 Art. 10 and NSCM 7.1 ask for it in the
foundations). No Qt, no OpenSees.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from opensees_studio.core.analysis import StaticCase
from opensees_studio.core.combinations import guess_load_role
from opensees_studio.core.design.live_load_model import LiveLoadReduction, ReducibleLiveCase
from opensees_studio.core.design.live_load_reduction import (
    MemberKind,
    Reduction,
    element_factor,
    reduction,
)
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.tributary_areas import SupportedArea, tributary_areas
from opensees_studio.core.units import UnitSystem, length_scale, stress_scale
from opensees_studio.services.steel_demands import Field


@dataclass(frozen=True)
class MemberReduction:
    """The reduction of one live case in one span or column storey, project units."""

    case_id: int
    case_name: str
    element_ids: tuple[int, ...]
    kind: MemberKind
    area: float
    k: float
    floors: int
    pressure: float
    """The full live load per area."""
    factor: float
    clause: str
    typed: bool
    """Something was typed by hand instead of read from the model."""


@dataclass
class ReductionReport:
    code: str = ""
    members: list[MemberReduction] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def factors(self) -> dict[int, dict[int, float]]:
        """Case id → element id → factor, those below 1 only."""
        out: dict[int, dict[int, float]] = {}
        for member in self.members:
            if member.factor < 1.0:
                out.setdefault(member.case_id, {}).update(
                    dict.fromkeys(member.element_ids, member.factor)
                )
        return out


def guessed_live_cases(project: Any) -> list[ReducibleLiveCase]:
    """The static cases a live load reduction applies to, by their names."""
    roles = {"L": "general", "Lr": "roof"}
    return [
        ReducibleLiveCase(case_id=c.id, occupancy=roles[role])  # type: ignore[arg-type]
        for c in project.analyses
        if isinstance(c, StaticCase) and (role := guess_load_role(c.name)) in roles
    ]


def _patterns(project: Any, case: StaticCase) -> list[tuple[Any, float]]:
    patterns = {p.id: p for p in project.load_patterns}
    return [
        (patterns[pid], case.factor_of(i))
        for i, pid in enumerate(case.pattern_ids)
        if pid in patterns
    ]


def live_load_reductions(project: Any, settings: LiveLoadReduction) -> ReductionReport:
    """The factor of every beam span and column storey that supports live load."""
    report = ReductionReport(settings.code)
    meters = length_scale(project.meta.units, UnitSystem.SI_M_N)
    kpa = stress_scale(project.meta.units, UnitSystem.SI_M_N) / 1000.0
    cases = {c.id: c for c in project.analyses}
    frames = {e.id for e in project.elements if isinstance(e, FRAME_ELEMENT_CLASSES)}
    typed = {o.element_id: o for o in settings.overrides if o.element_id in frames}
    live_patterns: set[int] = set()
    for chosen in settings.cases:
        case = cases.get(chosen.case_id)
        if not isinstance(case, StaticCase):
            report.notes.append(f"Live case {chosen.case_id} is not a static case: not reduced.")
            continue
        live_patterns.update(case.pattern_ids)
        found = tributary_areas(project, _patterns(project, case))
        report.notes += [n for n in found.notes if n not in report.notes]
        spans: dict[tuple[int, ...], SupportedArea] = {
            s.element_ids: s for s in found.by_element.values()
        }
        # The elements of a span share a row while the same values are typed on them.
        rows: list[tuple[tuple[int, ...], SupportedArea | None]] = []
        for ids, span in spans.items():
            same: dict[tuple[float | None, ...], list[int]] = {}
            for i in ids:
                o = typed.get(i)
                same.setdefault((o.area, o.k, o.factor) if o else (), []).append(i)
            rows += [(tuple(group), span) for group in same.values()]
        rows += [((i,), None) for i in typed if i not in found.by_element]
        for ids, supported in rows:
            override = typed.get(ids[0])
            kind: MemberKind = supported.kind if supported else _kind(project, ids[0])
            area = supported.area if supported else 0.0
            if override is not None and override.area is not None:
                area = override.area
            k = float(
                element_factor(settings.code, kind, supported.overhangs, supported.edge_slab)
                if supported
                else element_factor(settings.code, kind)
            )
            if override is not None and override.k is not None:
                k = override.k
            pressure = supported.pressure if supported else 0.0
            floors = max(1, len(supported.floors)) if supported else 1
            if override is not None and override.factor is not None:
                result = Reduction(override.factor, "")
            else:
                result = reduction(
                    settings.code,
                    chosen.occupancy,
                    kind,
                    area=area * meters**2,
                    k=k,
                    floors=floors,
                    pressure=pressure * kpa,
                    dead=settings.dead_load * kpa,
                )
            report.members.append(
                MemberReduction(
                    case.id,
                    case.name or f"#{case.id}",
                    ids,
                    kind,
                    area,
                    k,
                    floors,
                    pressure,
                    result.factor,
                    result.clause,
                    override is not None,
                )
            )
    _note_unseparated(project, settings, live_patterns, report)
    return report


def _kind(project: Any, element_id: int) -> MemberKind:
    element = next(e for e in project.elements if e.id == element_id)
    a, b = (project.node(n).coords for n in element.nodes[:2])
    run = sum((x - y) ** 2 for x, y in zip(a, b, strict=True)) ** 0.5
    return "column" if run > 0.0 and abs(a[2] - b[2]) >= 0.8 * run else "beam"


def _note_unseparated(
    project: Any, settings: LiveLoadReduction, live: set[int], report: ReductionReport
) -> None:
    """Say which cases carry the live load inside a whole combination: those keep it full."""
    chosen = {c.case_id for c in settings.cases}
    mixed = [
        c.name or f"#{c.id}"
        for c in project.analyses
        if isinstance(c, StaticCase) and c.id not in chosen and live & set(c.pattern_ids)
    ]
    if mixed:
        shown = ", ".join(mixed[:3]) + (" …" if len(mixed) > 3 else "")
        report.notes.append(
            f"{len(mixed)} case(s) analyse the live load together with other loads and keep it "
            f"full: {shown}."
        )


def reduced_fields(
    project: Any, settings: DesignSettings, fields: Mapping[int, Field]
) -> dict[int, Field]:
    """``fields`` (case id → diagrams) with the live cases reduced member by member.

    The given fields are not changed; without a reduction they come back as they are.
    """
    out = dict(fields)
    chosen = settings.live_load_reduction
    if chosen is None or not chosen.cases:
        return out
    by_case = live_load_reductions(project, chosen).factors()
    # An arrangement of a live case (Define → Pattern Live Load) is that live load too.
    patterned = settings.pattern_live_load
    for made in patterned.made if patterned is not None else []:
        if made.case_id in by_case:
            by_case.update(dict.fromkeys(made.arrangement_ids, by_case[made.case_id]))
    for case_id, factors in by_case.items():
        if case_id not in fields:
            continue
        out[case_id] = {
            component: {
                eid: values * factors[eid] if eid in factors else values
                for eid, values in per_element.items()
            }
            for component, per_element in fields[case_id].items()
        }
    return out


def reduction_note(settings: DesignSettings) -> str:
    """The line a check's report carries when the live load is reduced ('' when it is not)."""
    chosen = settings.live_load_reduction
    if chosen is None or not chosen.cases:
        return ""
    return f"Live load reduced member by member ({chosen.code}): Design → Live Load Reduction."


__all__ = [
    "MemberReduction",
    "ReductionReport",
    "guessed_live_cases",
    "live_load_reductions",
    "reduced_fields",
    "reduction_note",
]
