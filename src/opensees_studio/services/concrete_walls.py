"""The structural wall check (ACI 318): every wall pier over the load sets.

A wall pier (:class:`core.design.wall_model.WallPier`) is a stack of frame
members that model a wall as a wide column, or the shells of a pier label storey
by storey (:mod:`services.wall_members` reads the forces of both). Its demands are
those of the concrete frame check (the results of every case a load set needs,
combined), in the wall's plane; its capacity comes from the wall's own section
(:func:`core.design.aci318_walls.wall_section`), not from the members' section,
which only gives the analysis its stiffness.

A *special* wall follows 18.10. The critical section is its base. Ωv and the
neutral axis depth for the boundary elements are taken there, over the load sets
that hold an earthquake (a case whose name says ``E``, or a response spectrum); ωv
over the storeys of the stack. ``δu`` is the wall's own value or the largest
horizontal displacement of its top relative to its base in an earthquake case
times the design settings' drift amplification (Cd / Ie). An *ordinary* wall
follows Chapter 11 (:mod:`services.ordinary_walls`).

``ConcreteDesign.code`` chooses the edition: 318-19, or 318-25 with the shear of
:mod:`core.design.aci318_25_walls`. The structural height ``hn`` of 318-25 is the height
of the model above the base of the wall.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.combinations import guess_load_role
from opensees_studio.core.design import aci318_25_walls as walls_25
from opensees_studio.core.design import aci318_ordinary_walls as ow
from opensees_studio.core.design import aci318_walls as walls
from opensees_studio.core.design.aci318 import (
    Check,
    interaction_curve,
)
from opensees_studio.core.design.aci318_ch18 import nominal_moment, probable_section
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.design.wall_model import WallPier
from opensees_studio.core.sections.concrete import bar_size
from opensees_studio.core.units import UnitSystem, length_scale, stress_scale
from opensees_studio.services.concrete_design import load_set_demands
from opensees_studio.services.coupling_beams import CouplingResult, coupling_beam_checks
from opensees_studio.services.flange_shear import AcrossShear as _Across
from opensees_studio.services.ordinary_walls import check_ordinary_wall
from opensees_studio.services.results import ResponseSpectrumResults, StaticResults
from opensees_studio.services.steel_demands import Alternative
from opensees_studio.services.wall_members import Actions, ShellForces, WallMember, wall_members
from opensees_studio.services.wall_results import WallMemberResult, WallResult

#: Modulus of the bars when the wall gives none, MPa.
ES_MPA = 200_000.0

FLEXURE_DETAIL = {
    False: "Mu / φMn at Pu",
    True: "M2 and M3 together over the strength in their direction, at Pu",
}
"""How the flexure is compared, by whether the wall has flanges."""


@dataclass
class WallReport:
    walls: list[WallResult] = field(default_factory=list)
    coupling: list[CouplingResult] = field(default_factory=list)
    load_sets: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    code: str = "ACI 318-19"
    """The edition of ACI 318 the walls were checked against."""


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


def _earthquake_part(
    project: Any, results: Mapping[int, Any], alternative: Alternative
) -> Alternative:
    """The earthquake cases of a load set with their factors; empty when it has none."""
    cases = {c.id: c for c in project.analyses}
    return {
        cid: factor
        for cid, factor in alternative.items()
        if isinstance(results.get(cid), ResponseSpectrumResults)
        or guess_load_role(getattr(cases.get(cid), "name", "") or "") == "E"
    }


def _structural_height(project: Any, base: float) -> float:
    """``hn``: from the base of the wall to the highest joint of the model."""
    return float(max(n.coords[2] for n in project.nodes)) - base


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


def concrete_wall_check(
    project: Any, results: Mapping[int, Any], settings: DesignSettings | None = None
) -> WallReport:
    """Check every wall pier and coupling beam of the design settings (ACI 318)."""
    settings = settings or DesignSettings()
    concrete = settings.concrete or ConcreteDesign()
    report = WallReport(code=concrete.code)
    if not concrete.walls and not concrete.coupling_beams:
        return report
    demands = load_set_demands(project, results, settings)
    report.notes += demands.notes
    report.load_sets += demands.labels
    u = _units(project)
    shells = ShellForces(project, results)
    for pier in concrete.walls:
        result = _check_wall(project, results, settings, concrete, demands, pier, u, shells)
        report.walls.append(result)
    report.coupling = coupling_beam_checks(project, concrete, demands, settings.ratio_limit, shells)
    return report


def _check_wall(
    project: Any,
    results: Mapping[int, Any],
    settings: DesignSettings,
    concrete: ConcreteDesign,
    demands: Any,
    pier: WallPier,
    u: _Units,
    shells: ShellForces,
) -> WallResult:
    result = WallResult(name=pier.name, category=pier.category)
    fy = pier.fy
    fyt = pier.fyt or pier.fy
    es = pier.es or ES_MPA * u.mpa
    lam = concrete.lam
    stack, notes = wall_members(
        project,
        pier,
        demands,
        shells,
        fy=fy,
        es=es,
        units=u.units,
        mpa=u.mpa,
        limit_phi=concrete.latest_edition,
    )
    result.notes += notes
    if not stack:
        result.notes.append(
            f"No shell with forces has the pier label {pier.pier_label}."
            if pier.pier_label
            else "No member to check."
        )
        return result
    result.element_ids = tuple(eid for member in stack for eid in member.element_ids)
    if not demands.alternatives:
        result.notes.append("No load set with results.")
        return result
    base, top = stack[0], stack[-1]
    lw = base.spec.length
    hw = top.top - base.bottom
    result.hw, result.lw = hw, lw
    hw_lw = hw / lw
    hwcs = hw  # the critical section is the base of the wall
    load_sets = [
        (label, alt, _earthquake_part(project, results, alt)) for label, alt in demands.alternatives
    ]

    if pier.category == "ordinary":
        check_ordinary_wall(
            result, stack, demands.alternatives, pier, units=u.units, lam=lam, mpa=u.mpa
        )
        _set_governing(result, settings.ratio_limit)
        return result

    base_actions = [
        base.read_with_earthquake(alt, quake)[0] for _l, alt, quake in load_sets if quake
    ]
    latest = concrete.latest_edition
    hn = _structural_height(project, base.bottom)
    if latest:
        shear = walls_25.amplification(hwcs / lw, hn, u.units)
    else:
        # Ωv at the critical section (Table 18.10.3.1.2), over the earthquake load sets.
        probable_curve = interaction_curve(probable_section(base.section), "y")
        omega_v = 1.0
        for at in base_actions:
            mpr = nominal_moment(probable_curve, at.pu, at.side)
            omega_v = max(omega_v, walls.overstrength_factor(hwcs / lw, mpr, abs(at.mu)))
        ns = walls.storeys_for_amplification(pier.storeys or len(stack), hwcs, u.units)
        shear = walls.Amplification(omega_v, walls.dynamic_factor(hwcs / lw, ns))
    result.omega_v, result.omega_dyn = shear.omega_v, shear.omega_dyn
    shear_fc = walls_25.shear_fc(pier.fc, u.mpa) if latest else pier.fc

    # Strength of every member: flexure with axial force, and shear.
    max_vu = 0.0
    for member in stack:
        row = WallMemberResult(
            element_id=member.key,
            label=member.label,
            bottom=member.bottom,
            top=member.top,
            spec=member.spec,
            flanges=member.flanges,
        )
        acv = member.acv
        row.rho_l, row.rho_t = walls.web_ratios(member.spec, u.units)
        across = _Across(member, row.rho_t, result.hw, shear_fc, fyt, lam, u.mpa)
        across_shear = shear
        if latest and member.shape is not None and member.shape.flanges:
            longest = max(leg.length for leg in member.shape.flanges)
            across_shear = walls_25.amplification(hwcs / longest, hn, u.units)
        uncapped = walls.uncapped_shear_strength(
            acv=acv, fc=shear_fc, rho_t=row.rho_t, fyt=fyt, hw_lw=hw_lw, lam=lam, mpa=u.mpa
        )
        governing_phi = 0.75
        for label, alt, quake in load_sets:
            for at in member.read_with_earthquake(alt, quake):
                vu = at.vu
                max_vu = max(max_vu, abs(vu))
                flexure, phi_mn = member.flexure(at)
                ve = shear.design_shear(vu, at.vu_earthquake) if quake else abs(vu)
                alpha_sh = _shape_factor(member, at) if latest else 1.0
                vn = min(uncapped, alpha_sh * walls.shear_cap(acv, shear_fc, u.mpa))
                capacity_designed = shear.omega_v >= 1.5 if latest else hw_lw >= 2.0
                phi = 0.75 if capacity_designed else _shear_phi(vn, member, at)
                shear_ratio = ve / (phi * vn) if vn > 0.0 else math.inf
                if flexure > row.flexure:
                    row.flexure, row.pu, row.mu, row.phi_mn = flexure, at.pu, at.mu, phi_mn
                    row.load_set = label
                if shear_ratio > row.shear:
                    row.shear, row.vu, row.ve, row.phi_vn = shear_ratio, vu, ve, phi * vn
                    governing_phi = phi
                across.add(at, across_shear if quake else None)
        row.rho_t_required = ow.required_rho_t(
            vu=row.ve,
            phi=governing_phi,
            alpha=walls.alpha_c(hw_lw),
            acv=acv,
            fc=shear_fc,
            fyt=fyt,
            lam=lam,
            mpa=u.mpa,
        )
        result.members.append(row)
        across.report(result, row.label, "18.10.3, 18.10.4")

    _distributed_checks(result, stack, pier, u, hw_lw, lam, max_vu)
    _boundary_checks(result, project, results, settings, pier, u, stack, base_actions, hwcs, shear)
    _sliding_check(result, base, base_actions, pier, u, lam, shear)

    if any(m.spec.length <= 6.0 * m.spec.thickness for m in stack):
        result.notes.append(
            "lw/tw ≤ 6: check whether the segment is a wall pier or a column (Table R18.10.1, "
            "18.10.8); its hoops are not checked here."
        )
    flanged = any(m.shape is not None for m in stack)
    if flanged and result.special_boundary:
        result.notes.append(
            "Where a flange is in compression the special boundary element also takes the "
            "effective flange and 300 mm of the web (18.10.6.4(d)); the hoops of the flange "
            "are not checked."
        )
    for row in result.members:
        result.checks.append(
            Check(
                f"Flexure with axial force, {row.label}",
                row.flexure,
                "18.10.5, 22.4",
                FLEXURE_DETAIL[flanged],
            )
        )
        result.checks.append(
            Check(f"Shear, {row.label}", row.shear, "18.10.3, 18.10.4", "Ve / φVn")
        )
    _set_governing(result, settings.ratio_limit)
    return result


def _set_governing(result: WallResult, limit: float) -> None:
    governing = max(result.checks, key=lambda c: c.ratio, default=None)
    if governing is not None:
        result.ratio, result.governing = governing.ratio, governing.name
        result.status = "NG" if result.ratio > limit else "OK"


def _shape_factor(member: WallMember, at: Actions) -> float:
    """αsh of ACI 318-25 18.10.4.4, with the flange that ``at`` compresses."""
    if member.shape is None:
        return 1.0
    return walls_25.shape_factor(*member.shape.end_flange(at.side), member.acv)


def _shear_phi(vn: float, member: WallMember, at: Actions) -> float:
    """0.75, or 0.60 (21.2.4.1) where Vn is below the shear that develops Mn. Not for a
    wall 18.10.6.2 designs (318-19 18.10.4.6) or with Ωv ≥ 1.5 (318-25)."""
    if at.mu == 0.0:
        return 0.75
    mn = nominal_moment(interaction_curve(member.section, "y"), at.pu, at.side)
    v_at_mn = abs(at.vu) * mn / abs(at.mu)
    return 0.75 if vn >= v_at_mn else 0.60


def _distributed_checks(
    result: WallResult,
    stack: list[WallMember],
    pier: WallPier,
    u: _Units,
    hw_lw: float,
    lam: float,
    max_vu: float,
) -> None:
    """18.10.2.1, 18.10.2.2, 18.10.4.3 and (at the base) 18.10.2.4."""
    for member, row in zip(stack, result.members, strict=True):
        spec, acv, thickest = member.spec, member.acv, member.thickest
        h_diameter, _area = bar_size(spec.horizontal_bar, u.units)
        grade_60 = 420.0 * u.mpa * (1.0 - 0.02)  # it is 414 MPa
        small = h_diameter <= 16.0 * u.mm * (1.0 + 1e-9) and (pier.fyt or pier.fy) >= grade_60
        rho_l_min, rho_t_min = walls.distributed_minimum(
            row.vu, acv, pier.fc, lam, u.mpa, small_bars=small
        )
        bars = walls.wall_bars(spec, u.units)
        result.checks += [
            Check(
                f"ρl ≥ {rho_l_min:g}, {row.label}",
                rho_l_min * thickest / row.rho_l,
                "18.10.2.1",
                "ρl,min / ρl",
            ),
            Check(
                f"ρt ≥ {rho_t_min:g}, {row.label}",
                rho_t_min * thickest / row.rho_t,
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
    stack: list[WallMember],
    base_actions: list[Actions],
    hwcs: float,
    shear: walls.Amplification,
) -> None:
    """18.10.6.2 (or 18.10.6.3), 18.10.6.4 and 18.10.6.5 at the base and up the wall."""
    base = stack[0]
    spec = base.spec
    lw, b = spec.length, spec.thickness
    acv = base.acv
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
        for at in base_actions:
            depth = walls.neutral_axis_depth(base.section, at.pu, at.side)
            if math.isfinite(depth) and depth > c:
                c, governing = depth, at
        need = walls.boundary_by_displacement(lw, c, delta_u, hwcs)
        result.c, result.c_limit = c, need.c_limit
        result.special_boundary = need.required
        if need.required:
            mu, vu = governing.mu, governing.vu
            b = base.compressed_width(governing.side, c)
            result.boundary_length = walls.boundary_length(c, lw)
            height = walls.boundary_height(lw, mu, vu)
            result.boundary_height = height
            ve = shear.design_shear(vu, governing.vu_earthquake)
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
                    required_here.add(member.key)
    else:
        for member, row in zip(stack, result.members, strict=True):
            governing_here = Actions(row.pu, row.mu, row.vu, 0.0)
            stress = member.extreme_stress(governing_here)
            if stress > 0.2 * pier.fc:
                required_here.add(member.key)
                result.special_boundary = True
                if member is base:
                    result.c = walls.neutral_axis_depth(base.section, row.pu, governing_here.side)
                    result.boundary_length = walls.boundary_length(result.c, lw)
        if hwcs / lw >= 2.0 and delta_u <= 0.0:
            result.notes.append("Boundary elements checked by the stress of 18.10.6.3 (no δu).")

    for member, row in zip(stack, result.members, strict=True):
        if member.key in required_here:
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
    result: WallResult, member: WallMember, label: str, pier: WallPier, u: _Units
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
    base: WallMember,
    base_actions: list[Actions],
    pier: WallPier,
    u: _Units,
    lam: float,
    shear: walls.Amplification,
) -> None:
    """22.9 at the base: every vertical bar crosses the joint; Nu the least compression."""
    if not base_actions:
        return
    avf, ac = base.section.steel_area, base.section.gross_area
    worst = 0.0
    for at in base_actions:
        phi_vn = walls.shear_friction(
            avf=avf, fy=pier.fy, nu=at.pu, ac=ac, fc=pier.fc, lam=lam, mpa=u.mpa
        )
        ve = shear.design_shear(at.vu, at.vu_earthquake)
        worst = max(worst, ve / phi_vn if phi_vn > 0.0 else math.inf)
    result.checks.append(Check("Sliding at the base", worst, "22.9", "Ve / φμ(Avf fy + Nu)"))
