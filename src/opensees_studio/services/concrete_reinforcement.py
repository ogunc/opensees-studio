"""Design → Concrete Reinforcement (ACI 318-19): bars and stirrups of every RC member.

The demands are those of Design → Concrete Frame Check (the same load sets and
stations, :func:`services.concrete_design.load_set_demands`); the design is
:mod:`core.design.rc_design`. A horizontal member is a beam (bending about
local z, three zones along it), a vertical one a column (axial force with
biaxial bending, the end and middle stations); a sloping member is left alone.
Only rectangular Concrete Section Wizard sections are designed.

The result is one ``RcBeamDetail`` or ``RcColumnDetail`` per member, which the
dialog saves in ``ConcreteDesign.members``; the frame check then reads those
bars instead of the section's.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.design.rc_design import (
    BeamDemand,
    FaceDesign,
    design_beam,
    design_column,
)
from opensees_studio.core.design.rc_detail_model import (
    BarGroup,
    RcBeamDetail,
    RcColumnDetail,
)
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.units import UnitSystem, length_scale, stress_scale
from opensees_studio.core.warehouse import portable
from opensees_studio.services.concrete_design import (
    design_fibre_section,
    load_set_demands,
    rc_section,
    stirrups_of,
)
from opensees_studio.services.rc_detail_sections import (
    bar_catalog,
    positive_y_is_up,
    rect_geometry,
    zone_of,
)
from opensees_studio.services.steel_demands import _GRID

#: A member within this angle of the vertical is a column, of the horizontal a beam.
_TOLERANCE_DEG = 10.0


@dataclass
class RcDesignRow:
    """What the dialog, the report and the drawings show of one member."""

    element_id: int
    section: str
    kind: str
    detail: RcBeamDetail | RcColumnDetail | None
    status: str
    """``OK``, ``NG`` (the design could not satisfy a demand) or ``skipped``."""
    required: dict[str, float] = field(default_factory=dict)
    """Required steel per face and zone (beams) or the ratio of the bars (columns)."""
    notes: list[str] = field(default_factory=list)


@dataclass
class RcDesignReport:
    rows: list[RcDesignRow] = field(default_factory=list)
    load_sets: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def details(self) -> list[RcBeamDetail | RcColumnDetail]:
        return [r.detail for r in self.rows if r.detail is not None]

    def summary(self) -> str:
        designed = [r for r in self.rows if r.detail is not None]
        failing = [r for r in self.rows if r.status == "NG"]
        if not designed:
            return "No reinforced concrete member was designed."
        beams = sum(r.kind == "beam" for r in designed)
        return (
            f"{len(designed)} RC member(s) designed ({beams} beam(s), "
            f"{len(designed) - beams} column(s)); {len(failing)} need a larger section."
        )


def _orientation(project: Any, element: Any) -> str | None:
    i, j = (np.asarray(project.node(n).coords, dtype=float) for n in element.nodes[:2])
    axis = j - i
    length = float(np.linalg.norm(axis))
    if length <= 0.0:
        return None
    vertical = abs(float(axis[-1])) / length
    angle = math.degrees(math.asin(min(1.0, vertical)))
    if angle >= 90.0 - _TOLERANCE_DEG:
        return "column"
    if angle <= _TOLERANCE_DEG:
        return "beam"
    return None


def _group(face: FaceDesign, zone: int) -> BarGroup:
    name = face.bar.name if face.bar is not None else "—"
    return BarGroup(n=face.counts[zone], bar=name)


def design_reinforcement(
    project: Any, results: Mapping[int, Any], settings: DesignSettings | None = None
) -> RcDesignReport:
    """Design the bars and stirrups of every rectangular RC frame member."""
    settings = settings or DesignSettings()
    concrete = settings.concrete or ConcreteDesign()
    units: UnitSystem = project.meta.units
    mm = length_scale(UnitSystem.SI_MM_N, units)
    report = RcDesignReport()
    demands = load_set_demands(project, results, settings)
    report.notes += demands.notes
    report.load_sets += demands.labels
    fyt = stirrups_of(project, concrete).fyt
    beam_bars, column_bars, ties = bar_catalog(units)
    sections = {s.id: s for s in project.sections}
    for element in project.elements:
        if not isinstance(element, FRAME_ELEMENT_CLASSES):
            continue
        fibre = design_fibre_section(project, sections.get(getattr(element, "section_id", -1)))
        if fibre is None:
            continue
        rc = rc_section(project, fibre, concrete)
        if rc is None:
            continue
        name = fibre.name or f"#{fibre.id}"
        kind = _orientation(project, element)
        geometry = rect_geometry(fibre)
        reason = (
            "the member is neither horizontal nor vertical"
            if kind is None
            else "the section is not a rectangle with bars"
            if geometry is None
            else "no load set with results"
            if not demands.alternatives
            else None
        )
        if reason is not None or kind is None or geometry is None:
            report.rows.append(
                RcDesignRow(element.id, name, kind or "—", None, "skipped", notes=[reason or ""])
            )
            continue
        rows = [demands.values(alt, element.id) for _label, alt in demands.alternatives]
        cover = portable(geometry.cover)
        if kind == "beam":
            m_pos, m_neg, shear = [0.0] * 3, [0.0] * 3, [0.0] * 3
            for values in rows:
                for k, station in enumerate(_GRID):
                    zone = zone_of(float(station))
                    m = -float(values["M3"][k])  # compression on +y when positive
                    if m > 0.0:
                        m_pos[zone] = max(m_pos[zone], m)
                    else:
                        m_neg[zone] = max(m_neg[zone], -m)
                    shear[zone] = max(shear[zone], abs(float(values["V2"][k])))
            beam = design_beam(
                rc,
                geometry,
                BeamDemand(tuple(m_pos), tuple(m_neg), tuple(shear)),  # type: ignore[arg-type]
                fyt=fyt,
                mm=mm,
                bars=beam_bars,
                stirrups=ties,
                lam=concrete.lam,
            )
            up = positive_y_is_up(project, element)
            top, bottom = (beam.plus_y, beam.minus_y) if up else (beam.minus_y, beam.plus_y)
            detail: RcBeamDetail | None = None
            if beam.ok:
                detail = RcBeamDetail(
                    element_id=element.id,
                    top=(_group(top, 0), _group(top, 1), _group(top, 2)),
                    bottom=(_group(bottom, 0), _group(bottom, 1), _group(bottom, 2)),
                    top_is_positive_y=up,
                    cover=cover,
                    stirrup=beam.stirrups_end.bar.name,
                    legs=max(beam.stirrups_end.legs, beam.stirrups_middle.legs),
                    spacing_end=portable(beam.stirrups_end.spacing or 75.0 * mm),
                    spacing_middle=portable(beam.stirrups_middle.spacing or 75.0 * mm),
                    end_length=portable(beam.end_length),
                )
            required = {
                f"{face} {zone}": portable(design.required[k])
                for face, design in (("top", top), ("bottom", bottom))
                for k, zone in enumerate(("i", "middle", "j"))
            }
            notes = beam.notes + top.notes + bottom.notes
            report.rows.append(
                RcDesignRow(
                    element.id,
                    name,
                    "beam",
                    detail,
                    "OK" if beam.ok else "NG",
                    required,
                    sorted(set(notes)),
                )
            )
            continue
        last = len(_GRID) - 1
        points = [
            (float(v["N"][k]), -float(v["M3"][k]), float(v["M2"][k]))
            for v in rows
            for k in (0, last // 2, last)
        ]
        v2 = max(abs(float(v["V2"][k])) for v in rows for k in (0, last))
        v3 = max(abs(float(v["V3"][k])) for v in rows for k in (0, last))
        nu = max(0.0, min(float(v["N"][k]) for v in rows for k in (0, last)))
        column = design_column(
            rc,
            geometry,
            np.asarray(sorted(set(points)), dtype=float),
            (v2, v3, nu),
            fyt=fyt,
            mm=mm,
            bars=column_bars,
            stirrups=ties,
            lam=concrete.lam,
        )
        detail_c = (
            RcColumnDetail(
                element_id=element.id,
                bar=column.bar.name,
                n_top=column.n_top,
                n_side=column.n_side,
                cover=cover,
                tie=column.ties.bar.name,
                legs=column.ties.legs,
                spacing=portable(column.ties.spacing or 75.0 * mm),
            )
            if column.bar is not None and column.ok
            else None
        )
        report.rows.append(
            RcDesignRow(
                element.id,
                name,
                "column",
                detail_c,
                "OK" if column.ok else "NG",
                {"ratio": portable(column.ratio), "rho": portable(column.rho)},
                column.notes,
            )
        )
    report.notes.append(
        f"Stirrup and tie yield fyt = {fyt * stress_scale(units, UnitSystem.SI_MM_N):g} MPa; "
        "beam zones: the quarters at each end and the middle half; the special-frame "
        "detailing of ACI 318 Chapter 18 is not applied."
    )
    return report


def apply_design(settings: DesignSettings | None, report: RcDesignReport) -> DesignSettings:
    """``settings`` with the designed members in ``ConcreteDesign.members`` (others kept)."""
    base = settings or DesignSettings()
    concrete = base.concrete or ConcreteDesign()
    designed = {d.element_id for d in report.details}
    members = [m for m in concrete.members if m.element_id not in designed] + report.details
    members.sort(key=lambda m: m.element_id)
    return base.model_copy(update={"concrete": concrete.model_copy(update={"members": members})})
