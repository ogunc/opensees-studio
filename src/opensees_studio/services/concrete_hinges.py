"""ASCE 41-23 / ACI 369.1-22 acceptance of the hinges of concrete beams and columns on a pushover.

The companion of :mod:`services.steel_hinges` for the members Design → Concrete
Frame Check reads (a fibre section of concrete and bars, or the elastic section
made next to it, with the designed bars when there are any). At the pushover
step of the target displacement, :func:`hinge_states` takes at each end:

- the rotation relative to the chord less ``θy |M| / My``, where ``θy = My L / 6EI``
  has the effective stiffness of Table 3.1.2.2.4 and ``My`` is the flexural
  strength without φ;
- against the IO, LS and CP rotations of Table 4.2.2.2.2a (beams) or
  4.2.2.2.2b/c (columns), :mod:`core.design.aci369`.

The first step of the push gives the gravity forces (``NUG`` and the shear of the
beam's own load); ``NUD`` is the largest compression up to the target step. The
shear at yielding ``VMCyDE`` is ``ΣMy / ln`` of the worse sway sense, plus gravity in
a beam. A 3D column is assessed about both axes and the more demanded one is
listed; a beam about its horizontal axis. No Qt.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any, Literal

import numpy as np

from opensees_studio.core.design import aci369
from opensees_studio.core.design.aci318 import (
    CurvePoint,
    RcSection,
    ShearReinforcement,
    interaction_curve,
    section_depths,
)
from opensees_studio.core.design.aci318_ch18 import nominal_moment
from opensees_studio.core.design.aisc342 import HingeLimits, plastic_rotation
from opensees_studio.core.design.nsp_model import ConcreteHingeSettings, NspSettings
from opensees_studio.core.design.rc_detail_model import RcColumnDetail
from opensees_studio.core.design.rc_shapes import CircGeometry, RcGeometry
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.labels import element_label
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import UnitSystem, length_scale, stress_scale
from opensees_studio.services.concrete_design import stirrups_of
from opensees_studio.services.rc_detail_sections import detail_fits, detail_sections, detail_shear
from opensees_studio.services.rc_frame_geometry import RcFrame, RcMember, rc_frame
from opensees_studio.services.results import PushoverResults
from opensees_studio.services.steel_hinges import global_motion, target_step

Axis = Literal["y", "z"]


@dataclass(frozen=True)
class ConcreteHingeState:
    """One end of one member at the target displacement."""

    element_id: int
    label: str
    end: str
    role: str
    section: str
    axis: Axis
    """``y``: bending about local z (the depth along local y); ``z``: about local y."""
    axial_ratio: float
    rho_t: float
    shear_ratio: float
    """``VMCyDE / VO``: above 1 the member fails in shear before it yields."""
    plastic_rotation: float
    limits: HingeLimits

    @property
    def state(self) -> str:
        return self.limits.state(self.plastic_rotation)

    @property
    def demand(self) -> float:
        """θp over the CP rotation."""
        if self.plastic_rotation <= 0.0:
            return 0.0
        return self.plastic_rotation / self.limits.cp if self.limits.cp > 0.0 else math.inf


def _inertia(geometry: RcGeometry, axis: Axis) -> float:
    """Gross moment of inertia for bending with the lever arm along ``axis``."""
    if isinstance(geometry, CircGeometry):
        return math.pi * geometry.diameter**4 / 64.0
    b, h = geometry.b, geometry.h
    parts = [(b, h, 0.0, 0.0)]  # width along z, depth along y, centre z, centre y
    if geometry.flanged:
        left, right = geometry.overhangs
        y = geometry.flange_side * (h - geometry.hf) / 2.0
        parts.append((left, geometry.hf, -(b + left) / 2.0, y))
        parts.append((right, geometry.hf, (b + right) / 2.0, y))
    areas = [w * d for w, d, _, _ in parts]
    arms = [y if axis == "y" else z for _, _, z, y in parts]
    own = [w * d**3 / 12.0 if axis == "y" else d * w**3 / 12.0 for w, d, _, _ in parts]
    centre = sum(a * x for a, x in zip(areas, arms, strict=True)) / sum(areas)
    return sum(i + a * (x - centre) ** 2 for i, a, x in zip(own, areas, arms, strict=True))


def _tension_steel(section: RcSection, axis: Axis, sense: float) -> float:
    """Bar area in the half of the depth that a moment of ``sense`` stretches."""
    column = 0 if axis == "y" else 1
    fibres = section.concrete[:, column]
    centre = (float(fibres.max()) + float(fibres.min())) / 2.0
    stretched = sense * (section.bars[:, column] - centre) < 0.0
    return float(section.bars[stretched, 2].sum())


@dataclass
class _Bending:
    """The end forces and rotations of one member about one axis."""

    axis: Axis
    moments: tuple[float, float]
    """End moments of the target step, positive for compression on the + side."""
    rotations: tuple[float, float]
    """End rotations relative to the chord, their size only."""
    shear: float
    gravity_shear: float


def _bending(
    forces: np.ndarray,
    step: int,
    axis: Axis,
    member: RcMember,
    motion: list[tuple[np.ndarray, np.ndarray]],
) -> _Bending:
    if forces.shape[1] == 6:
        v_i, v_j, m_i, m_j = 1, 4, 2, 5
    elif axis == "y":
        v_i, v_j, m_i, m_j = 1, 7, 5, 11
    else:
        v_i, v_j, m_i, m_j = 2, 8, 4, 10
    (u_i, r_i), (u_j, r_j) = motion
    if axis == "y":
        chord = float((u_j - u_i) @ member.local_y) / member.length
        about, sign = member.local_z, 1.0
    else:
        chord = -float((u_j - u_i) @ member.local_z) / member.length
        about, sign = member.local_y, -1.0
    now, start = forces[step], forces[0]
    return _Bending(
        axis=axis,
        moments=(-sign * float(now[m_i]), sign * float(now[m_j])),
        rotations=(abs(float(r_i @ about) - chord), abs(float(r_j @ about) - chord)),
        shear=max(abs(float(now[v_i])), abs(float(now[v_j]))),
        gravity_shear=abs(float(start[v_i]) + float(start[v_j])) / 2.0,
    )


class _Member:
    """The strengths of one member with the bars it is checked with."""

    def __init__(
        self, project: Any, frame: RcFrame, member: RcMember, settings: DesignSettings, nsp: Any
    ) -> None:
        units: UnitSystem = project.meta.units
        concrete = settings.concrete or ConcreteDesign()
        self.choices: ConcreteHingeSettings = nsp
        self.member = member
        self.lam = concrete.lam
        self.mpa = stress_scale(UnitSystem.SI_MM_N, units)
        self.mm = length_scale(UnitSystem.SI_MM_N, units)
        nominal = self.choices.nominal_strengths
        steel = aci369.EXPECTED_STEEL if nominal else 1.0
        rc = replace(
            member.rc,
            fc=member.rc.fc * (aci369.EXPECTED_CONCRETE if nominal else 1.0),
            fy=member.rc.fy * steel,
        )
        shear = stirrups_of(project, concrete)
        fyt = shear.fyt * steel
        self.shear: ShearReinforcement = replace(shear, fyt=fyt)
        zones = [rc]
        self.spiral = concrete.transverse == "spiral"
        detail = concrete.detail_of(member.element.id)
        if detail is not None and detail_fits(detail, member.geometry):
            zones = detail_sections(rc, member.geometry, detail, units)
            self.shear = detail_shear(detail, 0.0, member.length, fyt, units)
            self.spiral = isinstance(detail, RcColumnDetail) and detail.spiral
            if isinstance(detail, RcColumnDetail) and detail.spacing_end is not None:
                self.shear = replace(self.shear, spacing=detail.spacing_end)
        self.spiral = self.spiral and isinstance(member.geometry, CircGeometry)
        self.ends: tuple[RcSection, RcSection] = (zones[0], zones[-1])
        self.clear = (
            frame.beam_clear_span(member.element.id)
            if member.kind == "beam"
            else frame.column_clear_height(member.element.id)
        )
        self._curves: dict[tuple[int, Axis], list[CurvePoint]] = {}

    def strength(self, end: int, axis: Axis, axial: float, sense: float) -> float:
        key = (id(self.ends[end]), axis)
        if key not in self._curves:
            self._curves[key] = interaction_curve(self.ends[end], axis)
        return nominal_moment(self._curves[key], axial, sense)

    def yield_shear(self, bending: _Bending, axial: float) -> float:
        """``VMCyDE``: both ends at My in the worse sway sense, plus a beam's gravity shear."""
        # Double curvature compresses opposite faces at the two ends.
        sums = [
            self.strength(0, bending.axis, axial, s) + self.strength(1, bending.axis, axial, -s)
            for s in (1.0, -1.0)
        ]
        gravity = bending.gravity_shear if self.member.kind == "beam" else 0.0
        return max(sums) / self.clear + gravity

    def width(self, axis: Axis) -> float:
        return self.member.geometry.b if axis == "y" else self.member.geometry.h

    def depth(self, end: int, axis: Axis, sense: float) -> float:
        if isinstance(self.member.geometry, CircGeometry):
            return 0.8 * self.member.geometry.diameter
        return section_depths(self.ends[end], axis, sense)[1]

    def states(self, bending: _Bending, gravity: float, axial: float) -> list[ConcreteHingeState]:
        """Both ends for one axis; ``gravity`` is NUG and ``axial`` NUD, compression positive."""
        member, axis = self.member, bending.axis
        beam = member.kind == "beam"
        used = 0.0 if beam else max(axial, 0.0)
        ag = member.geometry.gross_area
        v_yield = self.yield_shear(bending, used)
        av, s = self.shear.area(axis), self.shear.spacing
        bw = self.width(axis)
        rho_t = av / (bw * s)
        out = []
        for end in (0, 1):
            rc = self.ends[end]
            moment = bending.moments[end]
            sense = 1.0 if moment >= 0.0 else -1.0
            my = self.strength(end, axis, used, sense)
            d = self.depth(end, axis, sense)
            modulus = 4700.0 * math.sqrt(rc.fc / self.mpa) * self.mpa
            factor = aci369.stiffness_factor(member.kind, gravity / (ag * rc.fc))
            stiffness = factor * modulus * _inertia(member.geometry, axis)
            theta_y = my * member.length / (6.0 * stiffness)
            rho_l = rc.steel_area / ag
            common: dict[str, Any] = {
                "theta_y": theta_y,
                "rho_t": rho_t,
                "rho_l": rho_l,
                "fyt": self.shear.fyt,
                "fyl": rc.fy,
                "fc": rc.fc,
                "ties_anchored": self.choices.ties_anchored,
            }
            if beam:
                strength = aci369.beam_shear_strength(
                    av=av,
                    fyt=self.shear.fyt,
                    bw=bw,
                    d=d,
                    s=s,
                    rho_w=_tension_steel(rc, axis, sense) / (bw * d),
                    fc=rc.fc,
                    lam=self.lam,
                    mpa=self.mpa,
                    mm=self.mm,
                )
                limits = aci369.beam_limits(
                    shear_span=my / (v_yield * d) if v_yield > 0.0 else 0.0,
                    strength_ratio=strength / v_yield if v_yield > 0.0 else math.inf,
                    s_d=s / d,
                    condition=self.choices.beams,
                    **common,
                )
            else:
                largest = max(abs(m) for m in bending.moments)
                strength = aci369.column_shear_strength(
                    av=av,
                    fyt=self.shear.fyt,
                    d=d,
                    s=s,
                    m_vd=largest / (bending.shear * d) if bending.shear > 0.0 else math.inf,
                    axial=gravity,
                    ag=ag,
                    fc=rc.fc,
                    lam=self.lam,
                    mpa=self.mpa,
                )
                limits = aci369.column_limits(
                    axial_ratio=used / (ag * rc.fc),
                    shear_ratio=v_yield / strength,
                    spiral=self.spiral,
                    spliced=self.choices.columns_spliced,
                    **common,
                )
            out.append(
                ConcreteHingeState(
                    element_id=member.element.id,
                    label=element_label(member.element),
                    end="ij"[end],
                    role=member.kind,
                    section=member.name,
                    axis=axis,
                    axial_ratio=used / (ag * rc.fc),
                    rho_t=rho_t,
                    shear_ratio=v_yield / strength,
                    plastic_rotation=plastic_rotation(bending.rotations[end], moment, my, theta_y),
                    limits=limits,
                )
            )
        return out


def hinge_states(
    project: Any,
    results: PushoverResults,
    settings: DesignSettings,
    choices: ConcreteHingeSettings,
    step: int,
) -> list[ConcreteHingeState]:
    """Every end of every concrete beam and column at pushover ``step``."""
    frame = rc_frame(project, settings.concrete or ConcreteDesign())
    out: list[ConcreteHingeState] = []
    for element_id, member in frame.members.items():
        forces = results.element_forces.get(element_id)
        nodes = [int(n) for n in member.element.nodes[:2]]
        if forces is None or any(n not in results.node_disp for n in nodes):
            continue
        if forces.shape[1] not in (6, 12) or step >= len(forces):
            continue
        if settings.member(element_id).shape:
            continue  # designed as a steel shape: the AISC 342-22 table has it
        motion = [global_motion(project.ndm, results.node_disp[n][step]) for n in nodes]
        gravity = float(forces[0, 0])  # local N at end i: compression positive
        axial = float(forces[: step + 1, 0].max())
        model = _Member(project, frame, member, settings, choices)
        axes: tuple[Axis, ...] = ("y",)
        if forces.shape[1] == 12:
            upright = abs(float(member.local_y[2])) >= abs(float(member.local_z[2]))
            axes = ("y", "z") if member.kind == "column" else ("y",) if upright else ("z",)
        found = [
            model.states(_bending(forces, step, axis, member, motion), gravity, axial)
            for axis in axes
        ]
        out += [max(pair, key=lambda s: s.demand) for pair in zip(*found, strict=True)]
    return out


HINGE_HEADERS = [
    "Member",
    "End",
    "Role",
    "Section",
    "NUD/(Ag f'cE)",
    "ρt",
    "VMCy/VO",
    "θy [rad]",
    "θp [rad]",
    "IO [rad]",
    "LS [rad]",
    "CP [rad]",
    "ACI 369.1-22",
    "Level met",
]


def hinge_rows(states: list[ConcreteHingeState]) -> list[list[str]]:
    """One table row per hinge, the one nearest to (or furthest past) CP first."""
    return [
        [
            s.label,
            s.end,
            s.role.capitalize(),
            s.section,
            format_number(s.axial_ratio),
            format_number(s.rho_t),
            format_number(s.shear_ratio),
            format_number(s.limits.theta_y),
            format_number(s.plastic_rotation),
            format_number(s.limits.io),
            format_number(s.limits.ls),
            format_number(s.limits.cp),
            s.limits.table,
            s.state,
        ]
        for s in sorted(states, key=lambda s: -s.demand)
    ]


def at_target(
    project: Any, results: Mapping[int, Any], nsp: NspSettings, delta_t: float
) -> list[ConcreteHingeState]:
    """The concrete hinges of the pushover of ``nsp`` at the step that reaches ``δt``."""
    curve = results.get(nsp.pushover_case_id or -1)
    if not isinstance(curve, PushoverResults) or not len(curve.control_disp):
        return []
    settings = project.design if project.design is not None else DesignSettings()
    return hinge_states(project, curve, settings, nsp.concrete_hinges, target_step(curve, delta_t))


#: The report's Spanish (``report_i18n`` reads this table too).
SPANISH_HINGES: dict[str, str] = {
    "Hinges of concrete beams and columns at δt — ACI 369.1-22": (
        "Rótulas de vigas y columnas de concreto en δt — ACI 369.1-22"
    ),
    "Section": "Sección",
    "4.2.2.2.2a (embedment)": "4.2.2.2.2a (anclaje en el nudo)",
    "4.2.2.2.2a (splices)": "4.2.2.2.2a (empalmes)",
    "4.2.2.2.2b (splices)": "4.2.2.2.2b (empalmes)",
    "4.2.2.2.2c (splices)": "4.2.2.2.2c (empalmes)",
    "ρt < 0.0005": "ρt < 0,0005: elástica",
}
