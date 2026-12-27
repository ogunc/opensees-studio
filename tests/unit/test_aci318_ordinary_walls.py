"""ACI 318-19 Chapter 11 on hand-computed numbers (N, mm)."""

from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from opensees_studio.core.design import aci318_ordinary_walls as ow
from opensees_studio.core.design.wall_model import CouplingBeam, WallPier, WallSection

ROOT = math.sqrt(28.0)
SECTION = WallSection(
    length=4000.0, thickness=200.0, cover=40.0, web_spacing=200.0, horizontal_spacing=200.0
)


def test_alpha_c_falls_with_axial_tension() -> None:
    assert ow.alpha_with_axial(1.0, 1e6, 8e5, 1.0) == 0.25
    # 0.7 MPa of tension: 0.17 (1 - 0.7/3.5)
    assert ow.alpha_with_axial(3.0, -0.7 * 8e5, 8e5, 1.0) == pytest.approx(0.17 * 0.8)
    assert ow.alpha_with_axial(3.0, -4.0 * 8e5, 8e5, 1.0) == 0.0


def test_shear_strength_and_its_cap() -> None:
    args = {"alpha": 0.17, "acv": 8e5, "fc": 28.0, "fyt": 420.0, "lam": 1.0, "mpa": 1.0}
    assert ow.shear_strength(rho_t=0.0025, **args) == pytest.approx((0.17 * ROOT + 1.05) * 8e5)
    assert ow.shear_strength(rho_t=0.02, **args) == pytest.approx(0.66 * ROOT * 8e5)


def test_the_steel_the_shear_needs_gives_back_its_strength() -> None:
    args = {"alpha": 0.17, "acv": 8e5, "fc": 28.0, "fyt": 420.0, "lam": 1.0, "mpa": 1.0}
    rho = ow.required_rho_t(vu=1.2e6, phi=0.75, **args)
    assert 0.75 * ow.shear_strength(rho_t=rho, **args) == pytest.approx(1.2e6)
    assert ow.required_rho_t(vu=1e5, phi=0.75, **args) == 0.0


def test_minimum_ratios() -> None:
    limit = 0.5 * 0.75 * 0.17 * ROOT * 8e5
    assert ow.low_shear(0.999 * limit, 0.17, 8e5, 28.0, 1.0, 1.0)
    assert not ow.low_shear(1.001 * limit, 0.17, 8e5, 28.0, 1.0, 1.0)
    rest = {"hw_lw": 1.0, "rho_t": 0.006, "rho_t_required": 0.004}
    assert ow.minimum_ratios(low=True, small_bars=True, **rest) == (0.0012, 0.0020)
    assert ow.minimum_ratios(low=True, small_bars=False, **rest) == (0.0015, 0.0025)
    # 0.0025 + 0.5 x 1.5 x 0.0035 = 0.005125, but the strength needs 0.004.
    assert ow.minimum_ratios(low=False, small_bars=True, **rest) == (0.004, 0.0025)
    rest["rho_t_required"] = 0.001
    assert ow.minimum_ratios(low=False, small_bars=True, **rest) == (0.0025, 0.0025)


def test_spacing_limits() -> None:
    assert ow.spacing_limits(200.0, 1200.0, 1.0, shear_steel_needed=False) == (450.0, 450.0)
    assert ow.spacing_limits(200.0, 1200.0, 1.0, shear_steel_needed=True) == (400.0, 240.0)
    assert ow.spacing_limits(100.0, 6000.0, 1.0, shear_steel_needed=True) == (300.0, 300.0)


def test_simplified_axial_strength() -> None:
    strength = ow.simplified_axial(fc=28.0, ag=8e5, k=1.0, lc=3200.0, h=200.0)
    assert strength == pytest.approx(0.55 * 28.0 * 8e5 * 0.75)
    assert ow.simplified_axial(fc=28.0, ag=8e5, k=1.0, lc=7000.0, h=200.0) == 0.0
    assert ow.simplified_thickness(3000.0, 6000.0, 1.0) == 120.0
    assert ow.simplified_thickness(2000.0, 6000.0, 1.0) == 100.0


def test_beam_flexure_and_shear() -> None:
    beam = ow.beam_flexure(
        steel=1500.0, fy=420.0, fc=28.0, bw=250.0, d=900.0, es=200_000.0, mpa=1.0
    )
    a = 1500.0 * 420.0 / (0.85 * 28.0 * 250.0)
    assert beam.phi == pytest.approx(0.9)
    assert beam.phi_mn == pytest.approx(0.9 * 1500.0 * 420.0 * (900.0 - a / 2.0))
    # More steel than balances the concrete: it does not yield.
    heavy = ow.beam_flexure(
        steel=12_000.0, fy=420.0, fc=28.0, bw=250.0, d=900.0, es=200_000.0, mpa=1.0
    )
    assert heavy.phi_mn == 0.0
    shear = ow.beam_shear(
        av=157.0, fyt=420.0, s=200.0, d=900.0, bw=250.0, fc=28.0, lam=1.0, mpa=1.0
    )
    assert shear.vc == pytest.approx(0.17 * ROOT * 250.0 * 900.0)
    assert shear.vs == pytest.approx(157.0 * 420.0 * 900.0 / 200.0)
    assert ow.deep_beam_spacing(900.0, 1.0) == 180.0


def test_a_wall_is_of_frames_or_of_shells_not_both() -> None:
    common = {"name": "W1", "section": SECTION, "fc": 28.0, "fy": 420.0}
    assert "element_ids" not in WallPier(pier_label="P1", **common).model_dump()
    assert "pier_label" not in WallPier(element_ids=[1], **common).model_dump()
    with pytest.raises(ValidationError):
        WallPier(**common)
    with pytest.raises(ValidationError):
        WallPier(pier_label="P1", element_ids=[1], **common)
    with pytest.raises(ValidationError):
        CouplingBeam(name="S1", height=1.0, width=0.2, fc=28.0, fy=420.0, cover=0.04)
