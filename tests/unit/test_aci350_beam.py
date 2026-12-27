"""Roof beam design of ACI 350-20 (flexure minimum, shear, stirrups), by hand."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.design.aci350 import INCH, KSI
from opensees_studio.core.design.aci350_beam import (
    PSI,
    BeamData,
    concrete_shear,
    durability_steel,
    max_stirrup_shear,
    minimum_flexural_steel,
    minimum_stirrups,
    stirrup_shear,
    stirrup_spacing_limit,
    strength_steel,
)

BEAM = BeamData(width=0.30, height=0.60, fc=28e6, fy=420e6, fyt=420e6)
ROOT = math.sqrt(28e6 / PSI)  # √f'c, psi
FYT = 60.0 * KSI  # 420 MPa is 60.9 ksi: 11.4.2 caps fyt at 60 ksi


def test_depth_takes_the_covers_of_12_7_1_b() -> None:
    # 2-1/2 in. to the bars governs over 2 in. plus a 10 mm stirrup.
    assert BEAM.depth == pytest.approx(0.60 - 2.5 * INCH - 0.010)


def test_concrete_shear_eq_11_3_and_11_8() -> None:
    d = BEAM.depth
    assert concrete_shear(BEAM) == pytest.approx(2.0 * ROOT * PSI * 0.30 * d)
    # A tension of 250 psi on the gross section halves it (1 - 250/500).
    tension = 250.0 * PSI * 0.30 * 0.60
    assert concrete_shear(BEAM, tension) == pytest.approx(concrete_shear(BEAM) / 2.0)
    assert concrete_shear(BEAM, 3.0 * tension) == 0.0


def test_minimum_flexural_steel_eq_10_3() -> None:
    d = BEAM.depth
    # 3 √f'c = 191 psi < 200 psi: 200 bw d / fy governs at f'c 28 MPa.
    assert 3.0 * ROOT < 200.0
    full = 200.0 * PSI / 420e6 * 0.30 * d
    assert minimum_flexural_steel(BEAM, 1.0) == pytest.approx(full)
    # 10.5.3: never more than 4/3 of what strength asks.
    assert minimum_flexural_steel(BEAM, 1e-4) == pytest.approx(4.0 / 3.0 * 1e-4)


def test_strength_and_durability_steel() -> None:
    d = BEAM.depth
    mu = 150e3
    area = strength_steel(BEAM, mu, 0.0)
    a = area * 420e6 / (0.85 * 28e6 * 0.30)
    assert 0.9 * area * 420e6 * (d - a / 2.0) == pytest.approx(mu)
    # Durability: Mn = (fy/fs) Ms, fs between 20 ksi and 0.6 fy.
    ms = 100e3
    service = durability_steel(BEAM, ms, 0.0)
    a = service * 420e6 / (0.85 * 28e6 * 0.30)
    fs = ms * 420e6 / (service * 420e6 * (d - a / 2.0))
    assert 20.0 * KSI - 1.0 <= fs <= 0.6 * 420e6 + 1.0
    # Tension: half to each face.
    assert strength_steel(BEAM, 0.0, 100e3) == pytest.approx(50e3 / (0.9 * 420e6))


def test_stirrups_with_the_durability_factor() -> None:
    vc = concrete_shear(BEAM)
    vu = 300e3
    # Sd = 0.75 fyt / (1.4 x 24 ksi) = 1.36 (9.2.6, 9.2.6.4).
    sd = 0.75 * FYT / (1.4 * 24.0 * KSI)
    assert stirrup_shear(BEAM, vu, vc, 1.4) == pytest.approx(sd * (vu - 0.75 * vc) / 0.75)
    # 9.2.7.2: Sd = 1 for the earthquake; a large γ never takes it below 1.
    assert stirrup_shear(BEAM, vu, vc, None) == pytest.approx((vu - 0.75 * vc) / 0.75)
    assert stirrup_shear(BEAM, vu, vc, 50.0) == pytest.approx((vu - 0.75 * vc) / 0.75)
    assert stirrup_shear(BEAM, 0.5 * vc, vc, 1.4) == 0.0
    assert max_stirrup_shear(BEAM) == pytest.approx(8.0 * ROOT * PSI * 0.30 * BEAM.depth)


def test_minimum_stirrups_and_spacing() -> None:
    # 0.75 √f'c = 47.8 psi < 50 psi.
    assert minimum_stirrups(BEAM) == pytest.approx(50.0 * PSI * 0.30 / FYT)
    d = BEAM.depth
    assert stirrup_spacing_limit(BEAM, 0.0) == pytest.approx(d / 2.0)
    big = 4.1 * ROOT * PSI * 0.30 * d
    assert stirrup_spacing_limit(BEAM, big) == pytest.approx(d / 4.0)
    deep = BeamData(width=0.30, height=1.20, fc=28e6, fy=420e6, fyt=420e6)
    assert stirrup_spacing_limit(deep, 0.0) == pytest.approx(12.0 * INCH)
