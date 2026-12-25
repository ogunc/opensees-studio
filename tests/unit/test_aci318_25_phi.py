"""φ of ACI 318-25 21.2.2.3 and the beam width of its 18.6.2.1."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from opensees_studio.core.design.aci318 import (
    RcSection,
    curve_paths,
    design_moment_capacity,
    interaction_curve,
)
from opensees_studio.core.design.aci318_ch18 import beam_checks_ch18, probable_section
from opensees_studio.core.design.rc_design import with_bars
from opensees_studio.core.design.wall_shape import biaxial_strength

MPA = 1e6
FC, FY, ES = 28.0 * MPA, 420.0 * MPA, 200e9
B, H, INSET = 0.40, 0.60, 0.06


def _section(top: float, bottom: float, latest: bool) -> RcSection:
    """A 400 x 600 rectangle with ``top`` and ``bottom`` steel (m²), local y upwards."""
    edges = np.linspace(-H / 2, H / 2, 601)
    ys = 0.5 * (edges[:-1] + edges[1:])
    concrete = np.column_stack([ys, np.zeros_like(ys), np.diff(edges) * B])
    y = H / 2 - INSET
    bars = np.array([(s * y, z, a / 2) for s, a in ((1, top), (-1, bottom)) for z in (-0.14, 0.14)])
    return RcSection(concrete, bars, fc=FC, fy=FY, es=ES, mpa=MPA, limit_phi=latest)


def _by_hand(top: float, bottom: float, c: float) -> tuple[float, float]:
    """``(Pn, εt)`` with the neutral axis at ``c`` from the top face: statics only."""
    d, dc = H - INSET, INSET
    a = 0.85 * c
    fs_top = min(FY, 0.003 * (c - dc) / c * ES) - 0.85 * FC
    fs_bottom = max(-FY, 0.003 * (c - d) / c * ES)
    return 0.85 * FC * a * B + top * fs_top + bottom * fs_bottom, 0.003 * (d - c) / c


def test_phi_is_held_to_the_line_below_the_balanced_point() -> None:
    top, bottom = 40e-4, 10e-4
    d = H - INSET
    balanced, _ = _by_hand(top, bottom, d * 0.003 / (0.003 + FY / ES))
    start = 0.1 * FC * B * H
    path, _other = curve_paths(interaction_curve(_section(top, bottom, True), "y"))
    old, _other = curve_paths(interaction_curve(_section(top, bottom, False), "y"))
    held = 0
    for new, before in zip(path, old, strict=True):
        assert (new.pn, new.mn, new.eps_t) == (before.pn, before.mn, before.eps_t)
        if start < new.pn < balanced:
            line = 0.90 - 0.25 * (new.pn - start) / (balanced - start)
            assert new.phi == pytest.approx(min(before.phi, line), abs=2e-3)
            held += new.phi < before.phi
        else:
            assert new.phi == before.phi
    assert held > 3


def test_the_strength_falls_only_where_there_is_axial_force() -> None:
    new, old = _section(40e-4, 10e-4, True), _section(40e-4, 10e-4, False)
    curves = [(interaction_curve(s, "y"), s) for s in (new, old)]

    def strength(pu: float) -> list[float]:
        return [design_moment_capacity(curve, pu, s, 1.0)[0] for curve, s in curves]

    assert strength(0.0)[0] == pytest.approx(strength(0.0)[1], rel=1e-9)
    lower, higher = strength(0.65 * 0.25 * FC * B * H)
    assert lower < 0.98 * higher


def test_the_surface_of_a_wall_with_flanges_has_the_same_limit() -> None:
    new, old = _section(40e-4, 10e-4, True), _section(40e-4, 10e-4, False)
    pu = 0.65 * 0.25 * FC * B * H
    along_y = design_moment_capacity(interaction_curve(new, "y"), pu, new, 1.0)[0]
    # The surface has its moment Σ F y: the same sense as the curve about local z.
    surface = biaxial_strength(new)
    assert 1.0 / surface.ratio(pu, 1.0, 0.0) == pytest.approx(along_y, rel=1e-2)
    assert surface.ratio(pu, 1.0, 0.0) > biaxial_strength(old).ratio(pu, 1.0, 0.0)


def test_a_derived_section_keeps_the_edition() -> None:
    section = replace(_section(10e-4, 10e-4, True), transverse="spiral")
    for derived in (probable_section(section), with_bars(section, section.bars)):
        assert derived.limit_phi and derived.transverse == "spiral"
    assert probable_section(section).fy == 1.25 * FY


@pytest.mark.parametrize(("latest", "least"), [(False, 180.0), (True, 250.0)])
def test_width_of_a_special_beam(latest: bool, least: float) -> None:
    checks = beam_checks_ch18(
        clear_span=6000.0,
        d=540.0,
        b=200.0,
        h=600.0,
        rho_faces=(0.01, 0.01),
        face_strengths=[(1.0, 1.0)] * 3,
        hoop_spacing_end=100.0,
        hoop_limit=100.0,
        mm=1.0,
        latest=latest,
    )
    width = next(c for c in checks if c.name == "SMF beam: width")
    assert width.ratio == pytest.approx(least / 200.0)
