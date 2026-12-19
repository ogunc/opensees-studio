"""The special structural wall check (ACI 318-19 18.10): every wall pier over the load sets.

A wall pier (:class:`core.design.wall_model.WallPier`) is a stack of frame
members that model a wall as a wide column. Its demands are those of the
concrete frame check (the diagrams of every case a load set needs, combined),
read at both ends of each member in the wall's plane; its capacity comes from
the wall's own section (:func:`core.design.aci318_walls.wall_section`), not from
the members' section, which only gives the analysis its stiffness.

The critical section is the base of the lowest member. Ωv and the neutral axis
depth for the boundary elements are taken there, over the load sets that hold
an earthquake (a case whose name says ``E``, or a response spectrum); ωv over
the members of the stack. ``δu`` is the wall's own value or the largest
horizontal displacement of its top relative to its base in an earthquake case
times the design settings' drift amplification (Cd / Ie).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.combinations import guess_load_role
from opensees_studio.core.design import aci318_walls as walls
from opensees_studio.core.design.aci318 import (
    Check,
    RcSection,
    design_moment_capacity,
    interaction_curve,
)
from opensees_studio.core.design.aci318_ch18 import nominal_moment, probable_section
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.design.wall_model import WallPier, WallSection
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.labels import element_label
from opensees_studio.core.sections.concrete import bar_size
from opensees_studio.core.units import UnitSystem, length_scale, stress_scale
from opensees_studio.services.concrete_design import load_set_demands
from opensees_studio.services.coupling_beams import CouplingResult, coupling_beam_checks
from opensees_studio.services.results import ResponseSpectrumResults, StaticResults
from opensees_studio.services.steel_demands import Alternative

#: Modulus of the bars when the wall gives none, MPa.
ES_MPA = 200_000.0


@dataclass
class WallMemberResult:
    """The governing demand and strength of one member of a wall."""

    element_id: int
    label: str
    bottom: float
    top: float
    flexure: float = 0.0
    """Largest Mu / φMn at Pu over its ends and the load sets."""
    shear: float = 0.0
    """Largest Ve / φVn."""
    pu: float = 0.0
    mu: float = 0.0
    phi_mn: float = 0.0
    vu: float = 0.0
    ve: float = 0.0
    phi_vn: float = 0.0
    load_set: str = ""
    rho_l: float = 0.0
    rho_t: float = 0.0
    boundary: str = ""
    """What the boundary of this member needs (special element, ties or nothing)."""


@dataclass
class WallResult:
    """One wall: its members, the checks of the whole wall, and its governing ratio."""

    name: str
    status: str = "not designed"
    ratio: float = 0.0
    governing: str = ""
    members: list[WallMemberResult] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)
    hw: float = 0.0
    lw: float = 0.0
    omega_v: float = 1.0
    omega_dyn: float = 1.0
    delta_u: float = 0.0
    c: float = 0.0
    c_limit: float = 0.0
    special_boundary: bool = False
    boundary_length: float = 0.0
    boundary_height: float = 0.0
    notes: list[str] = field(default_factory=list)


@dataclass
class WallReport:
    walls: list[WallResult] = field(default_factory=list)
    coupling: list[CouplingResult] = field(default_factory=list)
    load_sets: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Units:
    units: UnitSystem
    mpa: float
    mm: float


def _units(project: Any) -> _Units:
    units = project.meta.units
    return _Units(
        units=units,
        mpa=stress_scale(UnitSystem.SI_MM_N, units),
        mm=length_scale(UnitSystem.SI_MM_N, units),
    )


def _is_seismic(project: Any, results: Mapping[int, Any], alternative: Alternative) -> bool:
    cases = {c.id: c for c in project.analyses}
    for cid in alternative:
        if isinstance(results.get(cid), ResponseSpectrumResults):
            return True
        if guess_load_role(getattr(cases.get(cid), "name", "") or "") == "E":
            return True
    return False


def _horizontal(values: np.ndarray, ndm: int) -> np.ndarray:
    return values[:1] if ndm == 2 else values[:2]


def elastic_top_drift(project: Any, results: Mapping[int, Any], base: int, top: int) -> float:
    """The largest horizontal displacement of ``top`` relative to ``base`` in an
    earthquake case (static or response spectrum), unamplified."""
    cases = {c.id: c for c in project.analyses}
    worst = 0.0
    for cid, found in results.items():
        if isinstance(found, ResponseSpectrumResults):
            disp = found.combined_disp
            if top in disp:
                d_top = _horizontal(np.asarray(disp[top], dtype=float), project.ndm)
                d_base = _horizontal(
                    np.asarray(disp.get(base, np.zeros(3)), dtype=float), project.ndm
                )
                # Peaks: the relative peak is at most their sum, at least their difference.
                worst = max(worst, float(np.linalg.norm(np.abs(d_top) - np.abs(d_base))))
        elif isinstance(found, StaticResults):
            if guess_load_role(getattr(cases.get(cid), "name", "") or "") != "E":
                continue
            disp = found.node_disp
            if top not in disp:
                continue
            d_top = _horizontal(np.atleast_2d(np.asarray(disp[top], dtype=float))[-1], project.ndm)
            d_base = (
                _horizontal(np.atleast_2d(np.asarray(disp[base], dtype=float))[-1], project.ndm)
                if base in disp
                else np.zeros_like(d_top)
            )
            worst = max(worst, float(np.linalg.norm(d_top - d_base)))
    return worst


@dataclass
class _Member:
    element: Any
    bottom_node: int
    top_node: int
    bottom: float
    top: float
    bottom_station: int
    """Index of the station at the bottom of the member (0 or the last)."""
    spec: WallSection
    section: RcSection
    curve: list[Any]


def _stack(project: Any, pier: WallPier, u: _Units, fy: float, es: float) -> list[_Member]:
    elements = {e.id: e for e in project.elements}
    coords = {n.id: n.coords for n in project.nodes}
    vertical = 2  # Z is the elevation axis of every model.
    out: list[_Member] = []
    for eid in pier.element_ids:
        element = elements.get(eid)
        if element is None or not isinstance(element, FRAME_ELEMENT_CLASSES):
            continue
        i, j = element.nodes[:2]
        zi, zj = coords[i][vertical], coords[j][vertical]
        spec = pier.section_of(eid)
        section = walls.wall_section(spec, fc=pier.fc, fy=fy, es=es, units=u.units, mpa=u.mpa)
        bottom_i = zi <= zj
        out.append(
            _Member(
                element=element,
                bottom_node=i if bottom_i else j,
                top_node=j if bottom_i else i,
                bottom=min(zi, zj),
                top=max(zi, zj),
                bottom_station=0 if bottom_i else -1,
                spec=spec,
                section=section,
                curve=interaction_curve(section, "y"),
            )
        )
    out.sort(key=lambda m: m.bottom)
    return out


def _ends(
    values: Mapping[str, np.ndarray], pier: WallPier, member: _Member
) -> list[tuple[float, float, float, bool]]:
    """``(Pu, Mu, Vu, at the bottom)`` at both ends of a member, in the wall's plane."""
    moment, shear = ("M3", "V2") if pier.in_plane == "M3" else ("M2", "V3")
    bottom = member.bottom_station
    top = -1 if bottom == 0 else 0
    return [
        (-float(values["N"][k]), float(values[moment][k]), float(values[shear][k]), k == bottom)
        for k in (bottom, top)
    ]


def concrete_wall_check(
    project: Any, results: Mapping[int, Any], settings: DesignSettings | None = None
) -> WallReport:
    """Check every wall pier of the design settings against ACI 318-19 18.10."""
    settings = settings or DesignSettings()
    concrete = settings.concrete or ConcreteDesign()
    report = WallReport()
    if not concrete.walls and not concrete.coupling_beams:
        return report
    demands = load_set_demands(project, results, settings)
    report.notes += demands.notes
    report.load_sets += demands.labels
    u = _units(project)
    for pier in concrete.walls:
        result = _check_wall(project, results, settings, concrete, demands, pier, u)
        report.walls.append(result)
    report.coupling = coupling_beam_checks(project, concrete, demands, settings.ratio_limit)
    return report


def _check_wall(
    project: Any,
    results: Mapping[int, Any],
    settings: DesignSettings,
    concrete: ConcreteDesign,
    demands: Any,
    pier: WallPier,
    u: _Units,
) -> WallResult:
    result = WallResult(name=pier.name)
    fy = pier.fy
    fyt = pier.fyt or pier.fy
    es = pier.es or ES_MPA * u.mpa
    lam = concrete.lam
    stack = _stack(project, pier, u, fy, es)
    missing = len(pier.element_ids) - len(stack)
    if missing:
        result.notes.append(f"{missing} member(s) of the wall are not frame members of the model.")
    if not stack:
        result.notes.append("No member to check.")
        return result
    if not demands.alternatives:
        result.notes.append("No load set with results.")
        return result
    base, top = stack[0], stack[-1]
    lw = base.spec.length
    hw = top.top - base.bottom
    result.hw, result.lw = hw, lw
    hw_lw = hw / lw
    hwcs = hw  # the critical section is the base of the wall
    seismic = [
        (label, alt) for label, alt in demands.alternatives if _is_seismic(project, results, alt)
    ]

    # Ωv at the critical section (Table 18.10.3.1.2), over the earthquake load sets.
    probable_curve = interaction_curve(probable_section(base.section), "y")
    omega_v = 1.0
    base_actions: list[tuple[str, float, float, float]] = []
    for label, alt in seismic:
        pu, mu, vu, _ = _ends(demands.values(alt, base.element.id), pier, base)[0]
        base_actions.append((label, pu, mu, vu))
        sign = math.copysign(1.0, mu) if mu else 1.0
        mpr = nominal_moment(probable_curve, pu, sign)
        omega_v = max(omega_v, walls.overstrength_factor(hwcs / lw, mpr, abs(mu)))
    ns = walls.storeys_for_amplification(pier.storeys or len(stack), hwcs, u.units)
    omega_dyn = walls.dynamic_factor(hwcs / lw, ns)
    result.omega_v, result.omega_dyn = omega_v, omega_dyn
    seismic_labels = {label for label, _alt in seismic}

    # Strength of every member: flexure with axial force, and shear.
    max_vu = 0.0
    for member in stack:
        row = WallMemberResult(
            element_id=member.element.id,
            label=element_label(member.element),
            bottom=member.bottom,
            top=member.top,
        )
        spec = member.spec
        acv = spec.length * spec.thickness
        row.rho_l, row.rho_t = walls.web_ratios(spec, u.units)
        phi_vn_by_phi = walls.shear_strength(
            acv=acv, fc=pier.fc, rho_t=row.rho_t, fyt=fyt, hw_lw=hw_lw, lam=lam, mpa=u.mpa
        )
        for label, alt in demands.alternatives:
            amplified = label in seismic_labels
            for pu, mu, vu, _at_bottom in _ends(
                demands.values(alt, member.element.id), pier, member
            ):
                max_vu = max(max_vu, abs(vu))
                sign = math.copysign(1.0, mu) if mu else 1.0
                phi_mn, _phi = design_moment_capacity(member.curve, pu, member.section, sign)
                flexure = abs(mu) / phi_mn if phi_mn > 0.0 else math.inf
                if pu > member.section.pn_max:
                    flexure = max(flexure, pu / member.section.pn_max)
                ve = walls.design_shear(vu, omega_v, omega_dyn) if amplified else abs(vu)
                phi = _shear_phi(hw_lw, phi_vn_by_phi, member, pu, mu, vu, sign)
                shear = ve / (phi * phi_vn_by_phi) if phi_vn_by_phi > 0.0 else math.inf
                if flexure > row.flexure:
                    row.flexure, row.pu, row.mu, row.phi_mn = flexure, pu, mu, phi_mn
                    row.load_set = label
                if shear > row.shear:
                    row.shear, row.vu, row.ve, row.phi_vn = shear, vu, ve, phi * phi_vn_by_phi
        result.members.append(row)

    _distributed_checks(result, stack, pier, u, hw_lw, lam, max_vu)
    _boundary_checks(
        result, project, results, settings, pier, u, stack, base_actions, hwcs, omega_v, omega_dyn
    )
    _sliding_check(result, base, base_actions, pier, u, lam, omega_v, omega_dyn)

    for row in result.members:
        result.checks.append(
            Check(
                f"Flexure with axial force, {row.label}",
                row.flexure,
                "18.10.5, 22.4",
                "Mu / φMn at Pu",
            )
        )
        result.checks.append(
            Check(f"Shear, {row.label}", row.shear, "18.10.3, 18.10.4", "Ve / φVn")
        )
    governing = max(result.checks, key=lambda c: c.ratio, default=None)
    if governing is not None:
        result.ratio, result.governing = governing.ratio, governing.name
        result.status = "NG" if result.ratio > settings.ratio_limit else "OK"
    return result


def _shear_phi(
    hw_lw: float, vn: float, member: _Member, pu: float, mu: float, vu: float, sign: float
) -> float:
    """0.75, or 0.60 (21.2.4.1) where Vn is below the shear that develops Mn and the
    wall is not one 18.10.6.2 designs (18.10.4.6)."""
    if hw_lw >= 2.0 or mu == 0.0:
        return 0.75
    mn = nominal_moment(interaction_curve(member.section, "y"), pu, sign)
    v_at_mn = abs(vu) * mn / abs(mu)
    return 0.75 if vn >= v_at_mn else 0.60


def _distributed_checks(
    result: WallResult,
    stack: list[_Member],
    pier: WallPier,
    u: _Units,
    hw_lw: float,
    lam: float,
    max_vu: float,
) -> None:
    """18.10.2.1, 18.10.2.2, 18.10.4.3 and (at the base) 18.10.2.4."""
    for member, row in zip(stack, result.members, strict=True):
        spec = member.spec
        acv = spec.length * spec.thickness
        h_diameter, _area = bar_size(spec.horizontal_bar, u.units)
        small = h_diameter <= 16.0 * u.mm + 1e-9 and (pier.fyt or pier.fy) >= 420.0 * u.mpa
        rho_l_min, rho_t_min = walls.distributed_minimum(
            row.vu, acv, pier.fc, lam, u.mpa, small_bars=small
        )
        bars = walls.wall_bars(spec, u.units)
        result.checks += [
            Check(
                f"ρl ≥ {rho_l_min:g}, {row.label}",
                rho_l_min / row.rho_l,
                "18.10.2.1",
                "ρl,min / ρl",
            ),
            Check(
                f"ρt ≥ {rho_t_min:g}, {row.label}",
                rho_t_min / row.rho_t,
                "18.10.2.1",
                "ρt,min / ρt",
            ),
            Check(
                f"Bar spacing ≤ 450 mm, {row.label}",
                max(bars.web_spacing, spec.horizontal_spacing) / (450.0 * u.mm),
                "18.10.2.1",
                "s / 450 mm",
            ),
        ]
        if spec.curtains < 2 and walls.two_curtains_needed(max_vu, acv, pier.fc, lam, u.mpa, hw_lw):
            result.checks.append(
                Check(f"Two curtains, {row.label}", 2.0, "18.10.2.2", "one curtain given")
            )
        if hw_lw <= 2.0 and row.rho_l < row.rho_t:
            result.checks.append(
                Check(f"ρl ≥ ρt, {row.label}", row.rho_t / row.rho_l, "18.10.4.3", "ρt / ρl")
            )
    if hw_lw >= 2.0:
        spec = stack[0].spec
        need = 0.5 * walls.sqrt_fc(pier.fc, u.mpa) / pier.fy
        have = walls.end_ratio(spec, u.units, 0.15 * spec.length)
        result.checks.append(
            Check(
                "End bars within 0.15lw at the base",
                need / have if have > 0.0 else math.inf,
                "18.10.2.4",
                "0.5√f'c/fy / ρ",
            )
        )


def _boundary_checks(
    result: WallResult,
    project: Any,
    results: Mapping[int, Any],
    settings: DesignSettings,
    pier: WallPier,
    u: _Units,
    stack: list[_Member],
    base_actions: list[tuple[str, float, float, float]],
    hwcs: float,
    omega_v: float,
    omega_dyn: float,
) -> None:
    """18.10.6.2 (or 18.10.6.3), 18.10.6.4 and 18.10.6.5 at the base and up the wall."""
    base = stack[0]
    spec = base.spec
    lw, b = spec.length, spec.thickness
    acv = lw * b
    if pier.delta_u is not None:
        delta_u = pier.delta_u
    else:
        drift = elastic_top_drift(project, results, base.bottom_node, stack[-1].top_node)
        delta_u = drift * settings.drift_amplification
        if drift == 0.0:
            result.notes.append(
                "No earthquake displacement of the top of the wall: give δu to check "
                "the boundary elements by 18.10.6.2."
            )
    result.delta_u = delta_u
    required_here: set[int] = set()
    height = 0.0
    if hwcs / lw >= 2.0 and delta_u > 0.0 and base_actions:
        c = 0.0
        governing = base_actions[0]
        for action in base_actions:
            _label, pu, mu, _vu = action
            depth = walls.neutral_axis_depth(base.section, pu, math.copysign(1.0, mu or 1.0))
            if math.isfinite(depth) and depth > c:
                c, governing = depth, action
        need = walls.boundary_by_displacement(lw, c, delta_u, hwcs)
        result.c, result.c_limit = c, need.c_limit
        result.special_boundary = need.required
        if need.required:
            _label, _pu, mu, vu = governing
            result.boundary_length = walls.boundary_length(c, lw)
            height = walls.boundary_height(lw, mu, vu)
            result.boundary_height = height
            ve = walls.design_shear(vu, omega_v, omega_dyn)
            capacity = walls.drift_capacity(lw=lw, b=b, c=c, ve=ve, acv=acv, fc=pier.fc, mpa=u.mpa)
            b_min = walls.minimum_boundary_width(c, lw)
            demand = 1.5 * need.drift
            result.checks.append(
                Check(
                    "Boundary width or drift capacity",
                    min(b_min / b, demand / capacity),
                    "18.10.6.2(b)",
                    "min(√(0.025 c lw) / b, 1.5 δu/hwcs / (δc/hwcs))",
                )
            )
            if c / lw >= 3.0 / 8.0:
                result.checks.append(
                    Check("Boundary width ≥ 300 mm", 300.0 * u.mm / b, "18.10.6.4(c)", "300 mm / b")
                )
            for member in stack:
                if member.bottom < base.bottom + height - 1e-9:
                    required_here.add(member.element.id)
    else:
        for member, row in zip(stack, result.members, strict=True):
            stress = walls.extreme_fibre_stress(row.pu, row.mu, member.spec)
            if stress > 0.2 * pier.fc:
                required_here.add(member.element.id)
                result.special_boundary = True
                if member is base:
                    result.c = walls.neutral_axis_depth(
                        base.section, row.pu, math.copysign(1.0, row.mu or 1.0)
                    )
                    result.boundary_length = walls.boundary_length(result.c, lw)
        if hwcs / lw >= 2.0 and delta_u <= 0.0:
            result.notes.append("Boundary elements checked by the stress of 18.10.6.3 (no δu).")

    for member, row in zip(stack, result.members, strict=True):
        if member.element.id in required_here:
            row.boundary = "special boundary element"
            _special_element_checks(result, member, row.label, pier, u)
            continue
        rho = (
            float(walls.wall_bars(member.spec, u.units).ends[:, 2].sum() / 2.0)
            / (member.spec.thickness * walls.boundary_region(member.spec))
            if member.spec.boundary_lines
            else 0.0
        )
        if walls.end_ties_needed(rho, pier.fy, u.mpa):
            row.boundary = "ties (18.10.6.5(b))"
            near = member.bottom < base.bottom + max(height, lw) - 1e-9
            db, _area = bar_size(member.spec.boundary_bar, u.units)
            limit = walls.end_tie_spacing(pier.fy, db, u.mpa, u.mm, near_critical=near)
            spacing = member.spec.tie_spacing
            result.checks.append(
                Check(
                    f"End ties spacing, {row.label}",
                    spacing / limit if spacing else math.inf,
                    "18.10.6.5(b)",
                    "s / s,max" if spacing else "ρ at the end > 2.8/fy and no ties given",
                )
            )
        else:
            row.boundary = "none required"


def _special_element_checks(
    result: WallResult, member: _Member, label: str, pier: WallPier, u: _Units
) -> None:
    """18.10.6.4(e)-(g): spacing and amount of the hoops of a special boundary element."""
    spec = member.spec
    length = max(result.boundary_length, walls.boundary_region(spec))
    if spec.tie is None or spec.tie_spacing is None:
        result.checks.append(
            Check(
                f"Special boundary hoops, {label}",
                math.inf,
                "18.10.6.4",
                "a special boundary element is required and no hoops are given",
            )
        )
        return
    _tie_d, tie_a = bar_size(spec.tie, u.units)
    db, _area = bar_size(spec.boundary_bar, u.units)
    outside = spec.cover - db / 2.0  # face to the outside of the hoops
    bc_thick = spec.thickness - 2.0 * outside
    bc_long = length - outside
    ag = spec.thickness * length
    ach = bc_thick * bc_long
    need = walls.ash_ratio(ag, ach, pier.fc, pier.fyt or pier.fy)
    s = spec.tie_spacing
    have_long = spec.tie_legs_long * tie_a / (s * bc_long)
    have_thick = spec.tie_legs_thick * tie_a / (s * bc_thick)
    hx = bc_thick / max(max((line.bars for line in spec.boundary_lines), default=2) - 1, 1)
    s_max = walls.hoop_spacing_limit(spec.thickness, db, hx, u.mm)
    s_max = min(s_max, walls.end_tie_spacing(pier.fy, db, u.mpa, u.mm, near_critical=True))
    result.checks += [
        Check(
            f"Ash along the length, {label}", need / have_long, "18.10.6.4(g)", "Ash/(s bc) ratio"
        ),
        Check(
            f"Ash across the thickness, {label}",
            need / have_thick,
            "18.10.6.4(g)",
            "Ash/(s bc) ratio",
        ),
        Check(f"Hoop spacing, {label}", s / s_max, "18.10.6.4(e)", "s / s,max"),
    ]


def _sliding_check(
    result: WallResult,
    base: _Member,
    base_actions: list[tuple[str, float, float, float]],
    pier: WallPier,
    u: _Units,
    lam: float,
    omega_v: float,
    omega_dyn: float,
) -> None:
    """22.9 at the base: every vertical bar crosses the joint; Nu the least compression."""
    if not base_actions:
        return
    spec = base.spec
    avf = float(walls.wall_bars(spec, u.units).all[:, 2].sum())
    ac = spec.length * spec.thickness
    worst = 0.0
    for _label, pu, _mu, vu in base_actions:
        phi_vn = walls.shear_friction(
            avf=avf, fy=pier.fy, nu=pu, ac=ac, fc=pier.fc, lam=lam, mpa=u.mpa
        )
        ve = walls.design_shear(vu, omega_v, omega_dyn)
        worst = max(worst, ve / phi_vn if phi_vn > 0.0 else math.inf)
    result.checks.append(Check("Sliding at the base", worst, "22.9", "Ve / φμ(Avf fy + Nu)"))
