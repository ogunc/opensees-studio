"""AISC 341-22 F3 links, pinned to SEAOC 2012 IBC SSDM Vol. 4 Design Example 5 (W10x68)."""

from __future__ import annotations

import pytest

from opensees_studio.core.design.ebf import (
    adjusted_shear,
    available_shear,
    length_limit,
    link_rotation,
    link_slenderness,
    link_strength,
    rotation_limit,
    stiffeners,
    web_area,
)
from opensees_studio.core.design.ebf_model import EbfLink, EbfSettings
from opensees_studio.core.design.settings import DesignSettings

#: W10x68 (AISC v16), in and kip.
W10X68 = {"d": 10.4, "tf": 0.770, "tw": 0.470, "area": 19.9, "z": 85.3}


def _link(e: float = 48.0, pr: float = 0.0, method: str = "LRFD"):
    return link_strength(**W10X68, fy=50.0, e=e, pr=pr, method=method)


def test_shear_strength_of_the_second_floor_link() -> None:
    # Book p. 168-171: Alw 4.16 in², Vp 125 k, Mp 4265 kip-in, φVn 113 k > Vu 104 k.
    found = _link()
    assert web_area(10.4, 0.77, 0.47) == pytest.approx(4.16, abs=0.01)
    assert found.vp == pytest.approx(125.0, rel=0.005)
    assert found.mp == pytest.approx(4265.0)
    assert found.governs == "shear"
    assert available_shear(found.vn) == pytest.approx(113.0, rel=0.01)
    assert available_shear(found.vn, "ASD") == pytest.approx(found.vn / 1.67)
    # e = 48 in is 1.41 Mp/Vp: a shear link, limited to 0.08 rad.
    assert 48.0 / found.ratio_e == pytest.approx(1.41, abs=0.01)
    assert rotation_limit(48.0, found.ratio_e) == 0.08


def test_long_link_yields_in_flexure_and_rotation_limit_interpolates() -> None:
    long = _link(e=120.0)
    assert long.governs == "flexure"
    assert long.vn == pytest.approx(2.0 * 4265.0 / 120.0)
    ratio_e = long.ratio_e
    assert rotation_limit(2.6 * ratio_e, ratio_e) == pytest.approx(0.02)
    assert rotation_limit(2.1 * ratio_e, ratio_e) == pytest.approx(0.05)


def test_axial_force_reduces_vp_mp_and_limits_the_length() -> None:
    py = 50.0 * 19.9
    found = _link(pr=0.3 * py)
    assert found.axial_ratio == pytest.approx(0.3)
    assert found.vp == pytest.approx(0.6 * 50.0 * web_area(10.4, 0.77, 0.47) * (1 - 0.09) ** 0.5)
    assert found.mp == pytest.approx(50.0 * 85.3 * 0.7 / 0.85)
    # ρ' = (Pr/Py)/(Vr/Vy) = 0.3 / 0.5 = 0.6 > 0.5: F3-11.
    limit = length_limit(found, pr=0.3 * py, vr=0.5 * found.vy)
    assert limit == pytest.approx(1.6 * found.ratio_e * (1.15 - 0.3 * 0.6))
    assert length_limit(_link(), pr=0.0, vr=100.0) is None
    # ASD: αs = 1.5 turns 0.1 Py into a ratio of 0.15.
    assert _link(pr=0.1 * py, method="ASD").axial_ratio == pytest.approx(0.15)


def test_link_rotation_of_the_book() -> None:
    # Book p. 171: Δp = 1.39 - 0.348 in over 144 in, γp = (30 ft / 4 ft) θp = 0.05.
    rotation = link_rotation(0.348 / 144.0, bay=360.0, e=48.0, cd=4.0, ie=1.0)
    assert rotation.theta_p == pytest.approx((4.0 * 0.348 - 0.348) / 144.0)
    assert rotation.gamma_p == pytest.approx(0.054, abs=0.001)


def test_stiffeners_of_the_book() -> None:
    # Book p. 178-179: end 4.58 in wide, 3/8 in; intermediate one side, 4.58 in,
    # tw thick, spaced 12.0 in at 0.08 rad, 22.4 in at 0.02, 17.2 in at 0.05.
    found = _link()
    kwargs = {"d": 10.4, "bf": 10.1, "tw": 0.47, "e": 48.0, "ratio_e": found.ratio_e, "inch": 1.0}
    at = {g: stiffeners(**kwargs, gamma_p=g) for g in (0.08, 0.02, 0.05)}
    assert at[0.08].spacing == pytest.approx(12.0, abs=0.05)
    assert at[0.02].spacing == pytest.approx(22.4, abs=0.05)
    assert at[0.05].spacing == pytest.approx(17.2, abs=0.05)
    s = at[0.05]
    assert s.end_width == pytest.approx(4.58)
    assert s.end_thickness == 0.375
    assert s.width == pytest.approx(4.58)
    assert s.thickness == pytest.approx(0.47)
    assert not s.both_sides
    assert not s.at_ends
    long = stiffeners(**{**kwargs, "e": 3.0 * found.ratio_e}, gamma_p=0.02)
    assert long.spacing is None and long.at_ends
    assert stiffeners(**{**kwargs, "e": 6.0 * found.ratio_e}, gamma_p=0.02).at_ends is False


def test_adjusted_shear_and_slenderness() -> None:
    # Book p. 168: Vmh = 1.25 (1.1)(125) = 172 k; beam outside 0.88 of it = 151 k.
    found = _link()
    assert adjusted_shear(found.vn, 1.1) == pytest.approx(172.0, rel=0.005)
    assert 0.88 * adjusted_shear(found.vn, 1.1) == pytest.approx(151.0, rel=0.005)
    checks = link_slenderness(
        flange_ratio=6.58,
        web_ratio=16.7,
        e=48.0,
        ratio_e=found.ratio_e,
        elastic=29000.0,
        ry=1.1,
        fy=50.0,
        ca_value=0.0,
    )
    flange, web = checks
    assert flange.ductility == "moderate" and flange.ok
    assert flange.limit == pytest.approx(0.38 * (29000.0 / 55.0) ** 0.5)
    assert web.ok and web.limit == pytest.approx(2.45 * (29000.0 / 55.0) ** 0.5)


def test_settings_omit_their_defaults() -> None:
    settings = DesignSettings(ebf=EbfSettings(links=[EbfLink(element_id=3)]))
    dumped = settings.model_dump(mode="json")
    assert dumped["ebf"] == {"links": [{"element_id": 3}]}
    assert "ebf" not in DesignSettings().model_dump(mode="json")
    assert settings.ebf is not None and settings.ebf.link(3) is not None
