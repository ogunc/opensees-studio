"""The special moment frame checks of ACI 318-19 Chapter 18, added to the frame check.

Run by :func:`services.concrete_design.concrete_frame_check` when
``ConcreteDesign.frame_system`` is ``special``. Each beam and column gets the
checks of :mod:`core.design.aci318_ch18` with the bars it is checked with (the
designed ones, or the section's) and its stirrups; each joint gets the
strong-column rule and the joint shear, as rows of the report of their own.

The gravity shear of a beam (18.6.5.1) is the part of its shear that changes
along the span, the largest over the load sets; a column's shear in the joint
is the beams' probable moments over the mean storey height (R18.8.2).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.design.aci318 import Check, RcSection
from opensees_studio.core.design.aci318_ch18 import (
    beam_capacity_shear,
    beam_checks_ch18,
    beam_hoop_spacing,
    column_capacity_shear,
    column_checks_ch18,
    confinement,
    hx_limit,
    joint_gamma,
    joint_shear_ratio,
    largest_moment_over,
    moment_strengths,
    smallest_moment_over,
    strong_column_ratio,
)
from opensees_studio.core.design.rc_design import bar_spacing
from opensees_studio.core.design.rc_detail_model import RcBeamDetail, RcColumnDetail
from opensees_studio.core.design.rc_shapes import CircGeometry, RectGeometry
from opensees_studio.core.design.settings import ConcreteDesign
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.services.rc_detail_sections import bar, detail_fits, detail_sections
from opensees_studio.services.rc_frame_geometry import DIRECTIONS, RcFrame, RcMember, rc_frame


@dataclass
class RcJointResult:
    node_id: int
    direction: str
    scwb: float | None
    """1.2 ΣMnb / ΣMnc (None where the rule does not apply: no column above)."""
    shear: float
    """Vj / φVn."""
    depth: float | None
    """20 db / hc for the beam bars through an interior joint."""
    status: str = "OK"
    notes: list[str] = field(default_factory=list)

    @property
    def ratio(self) -> float:
        return max(v for v in (self.scwb, self.shear, self.depth) if v is not None)


@dataclass
class _Bars:
    """What a member's bars are: designed or the section's."""

    zones: list[RcSection]
    detail: RcBeamDetail | RcColumnDetail | None


def _sag_hog(pair: tuple[float, float], top_is_plus_y: bool) -> tuple[float, float]:
    return pair if top_is_plus_y else (pair[1], pair[0])


def _steel_by_face(section: RcSection, top_is_plus_y: bool) -> tuple[float, float]:
    """``(top, bottom)`` bar areas of a beam section (by the side of the centroid)."""
    centre = float((section.concrete[:, 0] * section.concrete[:, 2]).sum()) / section.gross_area
    upper = float(section.bars[section.bars[:, 0] > centre, 2].sum())
    lower = float(section.bars[section.bars[:, 0] < centre, 2].sum())
    return (upper, lower) if top_is_plus_y else (lower, upper)


class SpecialFrameChecks:
    """Chapter 18 for one project: per member (``member_checks``) and per joint (``joints``)."""

    def __init__(
        self, project: Any, concrete: ConcreteDesign, demands: Any, alternatives: list[Any]
    ) -> None:
        self.project = project
        self.concrete = concrete
        self.units: UnitSystem = project.meta.units
        self.mm = length_scale(UnitSystem.SI_MM_N, self.units)
        self.frame: RcFrame = rc_frame(project, concrete)
        self.demands = demands
        self.alternatives = alternatives
        self.bars: dict[int, _Bars] = {}
        for element_id, member in self.frame.members.items():
            detail = concrete.detail_of(element_id)
            if detail is not None and not detail_fits(detail, member.geometry):
                detail = None
            zones = (
                detail_sections(member.rc, member.geometry, detail, self.units)
                if detail is not None
                else [member.rc]
            )
            self.bars[element_id] = _Bars(zones, detail)

    # ── helpers ──────────────────────────────────────────────────────
    def _values(self, element_id: int) -> list[dict[str, np.ndarray]]:
        return [self.demands.values(alt, element_id) for _label, alt in self.alternatives]

    def _zone(self, element_id: int, zone: int) -> RcSection:
        zones = self.bars[element_id].zones
        return zones[zone] if len(zones) == 3 else zones[0]

    def _top_is_plus_y(self, member: RcMember) -> bool:
        detail = self.bars[member.element.id].detail
        if isinstance(detail, RcBeamDetail):
            return detail.top_is_positive_y
        return float(member.local_y[2]) >= 0.0

    def beam_end_strengths(self, element_id: int, node: int, probable: bool) -> tuple[float, float]:
        """``(sagging, hogging)`` Mn (or Mpr) of a beam at its end ``node``."""
        member = self.frame.members[element_id]
        zone = 0 if member.element.nodes[0] == node else 2
        pair = moment_strengths(self._zone(element_id, zone), probable=probable)
        return _sag_hog(pair, self._top_is_plus_y(member))

    # ── members ──────────────────────────────────────────────────────
    def member_checks(
        self, element_id: int, fyt: float, default_av: float, default_s: float
    ) -> list[Check]:
        member = self.frame.members.get(element_id)
        if member is None or isinstance(member.geometry, CircGeometry):
            return []  # the confinement of a circular column is not covered
        if member.kind == "beam":
            return self._beam(member, fyt, default_av, default_s)
        return self._column(member, fyt, default_av, default_s)

    def _beam(self, member: RcMember, fyt: float, av: float, s: float) -> list[Check]:
        geometry, mm = member.geometry, self.mm
        eid = member.element.id
        up = self._top_is_plus_y(member)
        detail = self.bars[eid].detail
        if isinstance(detail, RcBeamDetail):
            av = bar(detail.stirrup, self.units).area * detail.legs
            s = detail.spacing_end
        sections = [self._zone(eid, z) for z in range(3)]
        diameters = [math.sqrt(4.0 * a / math.pi) for sec in sections for a in sec.bars[:, 2]]
        smallest = min(diameters, default=20.0 * mm)
        d = geometry.h - geometry.cover - max(diameters, default=20.0 * mm) / 2.0
        b = geometry.b
        rho = max(max(_steel_by_face(sec, up)) for sec in sections) / (b * d)
        strengths = [_sag_hog(moment_strengths(sec), up) for sec in sections]
        clear = self.frame.beam_clear_span(eid)
        out = beam_checks_ch18(
            clear_span=clear,
            d=d,
            b=b,
            h=geometry.h,
            rho_faces=(rho, rho),
            face_strengths=strengths,
            hoop_spacing_end=s,
            hoop_limit=beam_hoop_spacing(d, smallest, mm),
            mm=mm,
            latest=self.concrete.latest_edition,
        )
        gravity = max(
            (abs(float(v["V2"][0]) - float(v["V2"][-1])) / 2.0 for v in self._values(eid)),
            default=0.0,
        )
        probable = [_sag_hog(moment_strengths(sections[z], probable=True), up) for z in (0, 2)]
        ve = beam_capacity_shear(probable[0], probable[1], clear, gravity)
        sway = ve - gravity
        rc = sections[0]
        sqrt_fc = math.sqrt(rc.fc / rc.mpa) * rc.mpa
        vc = 0.0 if sway >= ve / 2.0 else 0.17 * self.concrete.lam * sqrt_fc * b * d
        phi_vn = 0.75 * (vc + min(av * fyt * d / s, 0.66 * sqrt_fc * b * d))
        out.append(Check("SMF beam: capacity shear Ve", ve / phi_vn, "18.6.5", "Ve / φVn"))
        return out

    def _column(self, member: RcMember, fyt: float, av: float, s: float) -> list[Check]:
        geometry, mm = member.geometry, self.mm
        assert isinstance(geometry, RectGeometry)  # member_checks leaves circles out
        eid = member.element.id
        rc = self._zone(eid, 0)
        detail = self.bars[eid].detail
        tie_d = 10.0 * mm
        legs = (2, 2)
        s_end = s
        if isinstance(detail, RcColumnDetail):
            tie = bar(detail.tie, self.units)
            tie_d, av = tie.diameter, tie.area
            legs = (detail.legs, detail.legs_z or detail.legs)
            s_end = detail.spacing_end or detail.spacing
            hx = bar_spacing(geometry, bar(detail.bar, self.units), detail.n_top, detail.n_side)
            bar_d = bar(detail.bar, self.units).diameter
        else:
            av = av / 2.0
            hx = geometry.b - 2.0 * geometry.cover  # unknown layout: the corner bars only
            bar_d = math.sqrt(4.0 * float(rc.bars[:, 2].max()) / math.pi)
        rho = rc.steel_area / (geometry.b * geometry.h)
        values = self._values(eid)
        axial = [-float(v["N"][k]) for v in values for k in (0, -1)] or [0.0]
        most = hx_limit(max(axial), geometry.b * geometry.h, rc.fc, mpa=rc.mpa, mm=mm)
        out = column_checks_ch18(b=geometry.b, h=geometry.h, rho=rho, hx=hx, hx_max=most, mm=mm)
        clear = self.frame.column_clear_height(eid)
        conf = confinement(
            b=geometry.b,
            h=geometry.h,
            cover=geometry.cover,
            tie=tie_d,
            bar=bar_d,
            hx=hx,
            clear_height=clear,
            fc=rc.fc,
            fyt=fyt,
            pu=max(axial),
            supported=2 * (legs[0] + legs[1]) - 4,
            mpa=rc.mpa,
            mm=mm,
        )
        out.append(
            Check("SMF column: hoop spacing so", s_end / conf.spacing_limit, "18.7.5.3", "s / so")
        )
        provided = (legs[0] * av / s_end, legs[1] * av / s_end)
        ash = max(conf.ash_per_s[0] / provided[0], conf.ash_per_s[1] / provided[1])
        out.append(Check("SMF column: confinement Ash", ash, "18.7.5.4", "Ash,req / Ash"))
        sqrt_fc = math.sqrt(rc.fc / rc.mpa) * rc.mpa
        ag = geometry.b * geometry.h
        worst = 0.0
        for axis, (width, depth, n) in (
            ("y", (geometry.b, geometry.h, legs[0])),
            ("z", (geometry.h, geometry.b, legs[1])),
        ):
            ve = column_capacity_shear(largest_moment_over(rc, axis, axial, True), clear)
            d = depth - geometry.cover - bar_d / 2.0
            vc = 0.0 if min(axial) < ag * rc.fc / 20.0 else 0.17 * sqrt_fc * width * d
            vs = min(n * av * fyt * d / s_end, 0.66 * sqrt_fc * width * d)
            worst = max(worst, ve / (0.75 * (vc + vs)))
        out.append(Check("SMF column: capacity shear Ve", worst, "18.7.6", "Ve / φVn"))
        return out

    # ── joints ───────────────────────────────────────────────────────
    def joints(self) -> list[RcJointResult]:
        out: list[RcJointResult] = []
        frame = self.frame
        for node, joint in sorted(frame.joints.items()):
            columns = joint.below + joint.above
            if not columns or not joint.below:
                continue
            here = np.asarray(self.project.node(node).coords, dtype=float)
            for direction in ("X", "Y"):
                beams = joint.beams[direction]
                if not beams:
                    continue
                axis = DIRECTIONS[direction]
                col = frame.members[columns[0]]
                curve = col.curve_for(axis)
                mn_beams, t_force, mpr_sum, bar_d = self._beam_side(node, beams, axis, here)
                scwb: float | None = None
                if joint.above:
                    mn_cols = 0.0
                    for c in columns:
                        values = self._values(c)
                        axial = [-float(v["N"][k]) for v in values for k in (0, -1)] or [0.0]
                        mn_cols += smallest_moment_over(self._zone(c, 0), curve, axial)
                    scwb = strong_column_ratio(mn_cols, mn_beams)
                hc = col.depth_along(axis)
                width = min(
                    col.geometry.b if hc == col.geometry.h else col.geometry.h,
                    max(frame.members[b].geometry.b for b in beams) + hc,
                )
                heights = [frame.members[c].length for c in columns]
                v_col = mpr_sum / (sum(heights) / len(heights))
                across = joint.beams["Y" if direction == "X" else "X"]
                confined = [b for b in across if frame.members[b].geometry.b >= 0.75 * hc]
                gamma = joint_gamma(bool(joint.above), len(beams) == 2, len(confined) == 2)
                rc = self._zone(columns[0], 0)
                round_column = isinstance(col.geometry, CircGeometry)
                shear = joint_shear_ratio(
                    tension_forces=t_force,
                    column_shear=v_col,
                    gamma=gamma,
                    fc=rc.fc,
                    aj=col.geometry.gross_area if round_column else hc * width,
                    mpa=rc.mpa,
                    lam=self.concrete.lam,
                )
                depth = 20.0 * bar_d / hc if len(beams) == 2 else None
                result = RcJointResult(node, direction, scwb, shear, depth)
                if not joint.above:
                    result.notes.append("roof joint: strong-column rule not applied")
                result.status = "NG" if result.ratio > 1.0 else "OK"
                out.append(result)
        return out

    def _beam_side(
        self, node: int, beams: list[int], axis: np.ndarray, here: np.ndarray
    ) -> tuple[float, float, float, float]:
        """ΣMnb, the joint's tension and compression force, ΣMpr and the largest beam bar."""
        sense_mn = [0.0, 0.0]
        sense_t = [0.0, 0.0]
        sense_mpr = [0.0, 0.0]
        largest = 0.0
        for beam_id in beams:
            member = self.frame.members[beam_id]
            other = (
                member.element.nodes[1]
                if member.element.nodes[0] == node
                else member.element.nodes[0]
            )
            side = float((np.asarray(self.project.node(other).coords, dtype=float) - here) @ axis)
            sag, hog = self.beam_end_strengths(beam_id, node, probable=False)
            pr_sag, pr_hog = self.beam_end_strengths(beam_id, node, probable=True)
            zone = 0 if member.element.nodes[0] == node else 2
            section = self._zone(beam_id, zone)
            top, bottom = _steel_by_face(section, self._top_is_plus_y(member))
            force = 1.25 * section.fy
            largest = max(largest, math.sqrt(4.0 * float(section.bars[:, 2].max()) / math.pi))
            # Swaying one way the beam on the negative side hogs (top bars in tension)
            # where the one on the positive side sags (its bottom bars in tension).
            if side < 0.0:
                pairs = ((hog, sag), (force * top, force * bottom), (pr_hog, pr_sag))
            else:
                pairs = ((sag, hog), (force * bottom, force * top), (pr_sag, pr_hog))
            for target, (a, b) in zip((sense_mn, sense_t, sense_mpr), pairs, strict=True):
                target[0] += a
                target[1] += b
        k = 0 if sense_t[0] >= sense_t[1] else 1
        return max(sense_mn), sense_t[k], sense_mpr[k], largest
