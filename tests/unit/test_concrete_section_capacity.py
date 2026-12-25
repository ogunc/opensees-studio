"""φMn of Concrete Section Wizard sections is the section's own, to 0.1 %.

The reference is written here independently of ``core.design.aci318``: the stress
block's area and centroid from the shape's closed forms (rectangle, T, circular
segment), the bars elastic-perfectly plastic with the concrete they displace in the
block taken out, ``φ`` from the extreme bar's strain (Table 21.2.2), and the neutral
axis found by bisection to round-off. The check's own value must be within 0.1 % of
it and never above it by more than that, for rectangular, T and circular sections in
three unit families (SI, US, metric technical).
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from opensees_studio.core import Project
from opensees_studio.core.design.aci318 import (
    check_station,
    design_moment_capacity,
    interaction_curve,
    point_at_axial_force,
    section_depths,
)
from opensees_studio.core.design.settings import ConcreteDesign
from opensees_studio.core.project import ProjectMeta
from opensees_studio.core.sections.concrete import ConcreteSectionSpec, build_concrete_section
from opensees_studio.core.units import UnitSystem, length_scale, stress_scale
from opensees_studio.services.concrete_design import rc_section

SYSTEMS = (UnitSystem.SI_MM_N, UnitSystem.US_IN_KIP, UnitSystem.MKS_M_TONF)
#: The SI (m) shapes; bars of 20 mm in a metric system, #6 in a US one.
SHAPES = {
    "rect": {"shape": "rect", "h": 0.5, "b": 0.3, "n_top": 3, "n_bottom": 4, "n_side": 1},
    "tee": {"shape": "tee", "h": 0.6, "b": 0.3, "bf": 1.2, "hf": 0.12, "n_top": 2,
            "n_bottom": 4, "n_side": 1},
    "circ": {"shape": "circ", "h": 0.6, "n_bars": 10},
}  # fmt: skip
TOLERANCE = 1e-3


def _section(kind: str, units: UnitSystem, code: str = "ACI 318-19"):  # type: ignore[no-untyped-def]
    metres = length_scale(UnitSystem.SI_M_N, units)
    pascal = stress_scale(UnitSystem.SI_M_N, units)
    fields = dict(SHAPES[kind])
    for name in ("h", "b", "bf", "hf"):
        if name in fields:
            fields[name] = float(fields[name]) * metres
    us = units in (UnitSystem.US_IN_KIP, UnitSystem.US_FT_KIP)
    spec = ConcreteSectionSpec(
        **fields,  # type: ignore[arg-type]
        clear_cover=0.04 * metres,
        bar="#6" if us else "φ20",
        tie="#3" if us else "φ10",
        tie_spacing=0.15 * metres,
        fc=30e6 * pascal,
        fy=420e6 * pascal,
        fyh=420e6 * pascal,
        Es=200e9 * pascal,
        units=units,
    )
    built = build_concrete_section(spec, material_id=1, section_id=1)
    fibre = built.fiber
    assert fibre is not None
    project = Project(ndm=3, ndf=6, meta=ProjectMeta(units=units), materials=built.materials)
    rc = rc_section(project, fibre, ConcreteDesign(code=code))
    assert rc is not None
    return spec, rc


def _block(spec: ConcreteSectionSpec, a: float, sign: float) -> tuple[float, float, float]:
    """``(area, depth of its centroid, overall height)`` of the concrete within ``a`` of
    the compressed face (``sign`` +1: the +y face, where a T's flange is)."""
    h = spec.h
    a = min(max(a, 0.0), h)
    if spec.shape == "rect":
        return spec.b * a, a / 2.0, h
    if spec.shape == "circ":
        r = h / 2.0
        if a <= 0.0:
            return 0.0, 0.0, h
        x = r - a
        area = r * r * math.acos(x / r) - x * math.sqrt(r * r - x * x)
        arm = 2.0 * (r * r - x * x) ** 1.5 / (3.0 * area)  # from the centre
        return area, r - arm, h
    # T: flange of width bf and depth hf at +y.
    parts = []
    if sign > 0:
        parts.append((spec.bf * min(a, spec.hf), min(a, spec.hf) / 2.0))
        web = max(0.0, a - spec.hf)
        parts.append((spec.b * web, spec.hf + web / 2.0))
    else:
        web = min(a, h - spec.hf)
        parts.append((spec.b * web, web / 2.0))
        flange = max(0.0, a - (h - spec.hf))
        parts.append((spec.bf * flange, h - spec.hf + flange / 2.0))
    area = sum(p[0] for p in parts)
    depth = sum(p[0] * p[1] for p in parts) / area if area else 0.0
    return area, depth, h


def _gross_centroid_y(spec: ConcreteSectionSpec) -> float:
    if spec.shape != "tee":
        return 0.0
    flange = spec.bf * spec.hf
    web = spec.b * (spec.h - spec.hf)
    return (flange * (spec.h / 2 - spec.hf / 2) + web * (-spec.hf / 2)) / (flange + web)


def _reference(
    spec: ConcreteSectionSpec, bars: np.ndarray, pu: float, sign: float, *, limit_phi: bool = False
) -> float:
    """``φMn`` at ``φPn = pu`` (compression positive), bending about local z.

    ``limit_phi``: ACI 318-25 21.2.2.3, φ at most the line from 0.90 at 0.1 f'c Ag to the
    φ of compression at the balanced Pn (the bars farthest from the compression face at
    εty when the concrete reaches 0.003).
    """
    fc, fy, es = spec.fc, spec.fy, spec.Es
    fc_mpa = fc / stress_scale(UnitSystem.SI_MM_N, spec.units)
    beta1 = min(0.85, max(0.65, 0.85 - 0.05 * (fc_mpa - 28.0) / 7.0))
    top = spec.h / 2.0
    centroid = _gross_centroid_y(spec)
    phi_low = 0.65  # tied: ConcreteDesign's default, whatever the shape

    area_gross = _block(spec, spec.h, sign)[0]

    def point(c: float, held: bool = True) -> tuple[float, float, float, float]:
        a = beta1 * c
        area, depth, _h = _block(spec, a, sign)
        depth_s = top - sign * bars[:, 0]
        strain = 0.003 * (c - depth_s) / c
        stress = np.clip(strain * es, -fy, fy)
        force_s = stress * bars[:, 2] - 0.85 * fc * bars[:, 2] * (depth_s <= a)
        pn = 0.85 * fc * area + force_s.sum()
        arm_c = top - depth - sign * centroid
        mn = 0.85 * fc * area * arm_c + (force_s * (sign * (bars[:, 0] - centroid))).sum()
        eps_t = -strain.min()
        ety = fy / es
        phi = phi_low + (0.9 - phi_low) * min(1.0, max(0.0, (eps_t - ety) / 0.003))
        if limit_phi and held:
            start = 0.1 * fc * area_gross
            pn_bal = point(0.003 / (0.003 + ety) * float(depth_s.max()), held=False)[3]
            if start < pn <= pn_bal:
                phi = min(phi, 0.9 + (phi_low - 0.9) * (pn - start) / (pn_bal - start))
        return phi * pn, phi * abs(mn), phi, pn

    low, high = 1e-6 * spec.h, 50.0 * spec.h
    for _ in range(300):
        mid = math.sqrt(low * high)
        if point(mid)[0] < pu:
            low = mid
        else:
            high = mid
    # Where a bar entering the block makes φPn jump over pu, the lower side's moment.
    ends = [point(low), point(high)]
    if any(abs(p[0] - pu) > 1e-9 * abs(pu) for p in ends):
        return min(p[1] for p in ends)
    return point(math.sqrt(low * high))[1]


@pytest.mark.parametrize("code", ["ACI 318-19", "ACI 318-25"])
@pytest.mark.parametrize("units", SYSTEMS, ids=lambda u: u.name)
@pytest.mark.parametrize("kind", sorted(SHAPES))
def test_the_design_moment_is_the_sections_own(kind: str, units: UnitSystem, code: str) -> None:
    spec, rc = _section(kind, units, code)
    h, _d = section_depths(rc, "y", 1.0)
    assert h == pytest.approx(spec.h, rel=1e-6)  # the face, not the outermost fibre
    curve = interaction_curve(rc, "y")
    for fraction in (0.0, 0.05, 0.2, 0.35, 0.5, 0.65):
        pu = fraction * rc.pn_max
        for sign in (1.0, -1.0):
            got, _phi = design_moment_capacity(curve, pu, rc, sign)
            expected = _reference(spec, rc.bars, pu, sign, limit_phi=code == "ACI 318-25")
            assert got <= expected * (1.0 + TOLERANCE), (fraction, sign, got / expected)
            assert got == pytest.approx(expected, rel=TOLERANCE), (fraction, sign)


@pytest.mark.parametrize("units", SYSTEMS, ids=lambda u: u.name)
def test_the_rectangles_tensile_strain_is_the_closed_form(units: UnitSystem) -> None:
    spec, rc = _section("rect", units)
    # Pure bending of the rectangle: the reference's neutral axis gives εt directly.
    top = spec.h / 2.0
    bottom_bars = rc.bars[rc.bars[:, 0] < 0.0]
    d = top - float(bottom_bars[:, 0].min())
    point = point_at_axial_force(rc, "y", 1.0, 0.0)
    assert point.c is not None
    assert 0.003 * (d - point.c) / point.c == pytest.approx(point.eps_t, rel=1e-9)
    _h, d_check = section_depths(rc, "y", 1.0)
    assert d_check == pytest.approx(d, rel=1e-9)


def test_a_section_pulled_past_its_bars_fails_and_does_not_stop_the_check() -> None:
    """With both moments and more tension than φ fy As the capacity is zero: NG, no error."""
    _spec, section = _section("rect", UnitSystem.SI_MM_N)
    curves = {axis: interaction_curve(section, axis) for axis in ("y", "z")}
    outcome = check_station(
        section,
        curves,
        pu=-1.1 * section.fy * section.steel_area,
        m3=1e6,
        m2=1e6,
        v2=0.0,
        v3=0.0,
        t=0.0,
        shear=None,
    )
    assert outcome.governing is not None and outcome.governing.ratio == math.inf
    tension = next(c for c in outcome.checks if c.name == "Axial tension")
    assert tension.ratio == pytest.approx(1.1 / 0.9)
