"""AASHTO LRFD 4.6.2.2 distribution factors against SBDH (2022) Design Example 2B,
section 5.2: four W40x249 at 10 ft, de 2 ft, ts 8 in., 90 ft spans."""

from __future__ import annotations

import pytest

from opensees_studio.core.bridges import distribution as dist

FT, IN = dist.FOOT, dist.INCH
KG_IN4 = dist.stiffness_parameter(8.0, 19600.0, 73.5, 24.28)
DECK = dist.GirderDeck(girders=4, spacing=10.0 * FT, de=2.0 * FT, slab=8.0 * IN, kg=KG_IN4 * IN**4)


def test_stiffness_parameter_of_5_2_1() -> None:
    assert pytest.approx(503437.0, abs=1.0) == KG_IN4


def test_example_2b_factors() -> None:
    f = dist.distribution_factors(DECK, 90.0 * FT)
    # 5.2.1: interior moment 0.508 / 0.733, shear 0.760 / 0.952.
    assert f.interior_moment.one_lane == pytest.approx(0.508, abs=5e-4)
    assert f.interior_moment.multi_lane == pytest.approx(0.733, abs=5e-4)
    assert f.interior_moment.governing == pytest.approx(0.733, abs=5e-4)
    assert f.interior_shear.one_lane == pytest.approx(0.760, abs=5e-4)
    assert f.interior_shear.governing == pytest.approx(0.952, abs=5e-4)
    # 5.2.2: lever rule 0.840, e g 0.990 · 0.733 = 0.726, rigid 0.732 / 0.860.
    assert dist.lever_rule_exterior(DECK) * 1.2 == pytest.approx(0.840)
    rigid = dist.rigid_section(DECK)
    assert rigid == pytest.approx((0.732, 0.860), abs=5e-4)
    assert f.exterior_moment.governing == pytest.approx(0.860, abs=5e-4)
    assert f.exterior_moment.source == "rigid section (4.6.2.2.2d)"
    assert f.exterior_shear.governing == pytest.approx(0.860, abs=5e-4)
    # 5.2.3 and 5.2.4: fatigue 0.840 / 1.2 = 0.700, deflection 0.500.
    assert f.fatigue_exterior_moment == pytest.approx(0.700)
    assert f.fatigue_exterior_shear == pytest.approx(0.700)
    assert f.deflection == pytest.approx(0.5)
    assert f.notes == ()


def test_without_cross_frames_the_tables_govern() -> None:
    f = dist.distribution_factors(DECK, 90.0 * FT, cross_frames=False)
    assert f.exterior_moment.governing == pytest.approx(0.840)
    assert f.exterior_moment.source.startswith("lever rule")
    # e g for shear: 0.800 · 0.952 = 0.762 < 0.840.
    assert f.exterior_shear.multi_lane == pytest.approx(0.8 * f.interior_shear.multi_lane)


def test_ranges_are_reported_and_three_girders_refused() -> None:
    wide = dist.GirderDeck(girders=4, spacing=18.0 * FT, de=2.0 * FT, slab=8.0 * IN, kg=DECK.kg)
    notes = dist.distribution_factors(wide, 300.0 * FT).notes
    assert any(n.startswith("S (ft)") for n in notes)
    assert any(n.startswith("L (ft)") for n in notes)
    with pytest.raises(dist.DistributionError):
        dist.GirderDeck(girders=3, spacing=10.0 * FT, de=2.0 * FT, slab=8.0 * IN, kg=DECK.kg)
