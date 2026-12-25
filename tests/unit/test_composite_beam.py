"""AISC 360-22 Chapter I composite beams, against the Manual's Design Examples.

Golden values from the AISC Companion to the Manual (v16), Design Examples I.1
(W21x50 beam, deck perpendicular) and I.2 (W24x76 girder, deck parallel). The
examples round their intermediate values, so each value is held within 1 %.
"""

from __future__ import annotations

import math

import pytest

from opensees_studio.core import UnitSystem
from opensees_studio.core.design.aisc360 import IShape, Steel
from opensees_studio.core.design.composite_beam import (
    CompositeBeamInput,
    Slab,
    Studs,
    check_composite_beam,
    concrete_modulus,
    effective_width,
    equivalent_inertia,
    lower_bound_inertia,
    plastic_moment,
    stud_strength,
    transformed_section,
)
from opensees_studio.core.design.composite_model import (
    CompositeBeam,
    CompositeDeck,
    CompositeSettings,
    deck_rib_width,
    with_deck,
)
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.services.steel_design import shape_in_units

STEEL = Steel(Fy=50.0, E=29000.0, G=11200.0, Fu=65.0)
EC = concrete_modulus(145.0, 4.0)


def _shape(name: str) -> IShape:
    shape = shape_in_units(name, UnitSystem.US_IN_KIP)
    assert isinstance(shape, IShape)
    return shape


def _close(value: float, expected: float, rel: float = 0.01) -> None:
    assert value == pytest.approx(expected, rel=rel)


def test_concrete_modulus_is_wc_to_the_1_5_times_root_fc() -> None:
    _close(EC, 145.0**1.5 * 2.0, rel=1e-12)


def test_example_i1_stud_strength_weak_position() -> None:
    slab = Slab(tc=4.5, fc=4.0, Ec=EC, orientation="perpendicular", hr=3.0, wr=6.0, pitch=12.0)
    one, _ = stud_strength(slab, Studs(diameter=0.75, Fu=65.0, height=4.5, per_rib=1, strong=False))
    two, _ = stud_strength(slab, Studs(diameter=0.75, Fu=65.0, height=4.5, per_rib=2, strong=False))
    _close(one, 17.2)
    _close(two, 14.6)


def test_example_i1_flexural_strength_and_lower_bound_inertia() -> None:
    shape = _shape("W21X50")
    slab = Slab(tc=4.5, fc=4.0, Ec=EC, orientation="perpendicular", hr=3.0, wr=6.0, pitch=12.0)
    plastic = plastic_moment(shape, 50.0, slab, 120.0, 386.0)
    _close(0.9 * plastic.Mn / 12.0, 769.0)
    ilb, _ = lower_bound_inertia(shape, 50.0, slab, 120.0, 386.0)
    _close(ilb, 2520.0)


def test_example_i2_parallel_deck_girder() -> None:
    shape = _shape("W24X76")
    slab = Slab(tc=4.5, fc=4.0, Ec=EC, orientation="parallel", hr=3.0, wr=6.0, pitch=12.0)
    plastic = plastic_moment(shape, 50.0, slab, 90.0, 560.0)
    _close(plastic.a, 1.83)
    _close(plastic.Mn / 12.0, 1420.0)
    qn, _ = stud_strength(slab, Studs(diameter=0.75, Fu=65.0, height=4.5))
    _close(qn, 21.5)
    trans = transformed_section(shape, slab, 90.0, 29000.0)
    _close(trans.Itr, 6790.0)
    ilb, _ = lower_bound_inertia(shape, 50.0, slab, 90.0, 581.0)
    _close(ilb, 4730.0)
    cf = min(shape.A * 50.0, 0.85 * 4.0 * (90.0 * 4.5 + 90.0 * 0.5 * 3.0))
    _close(equivalent_inertia(shape.Ix, trans.Itr, 581.0 / cf), 5480.0)


def test_effective_width_is_an_eighth_of_the_span_or_half_the_spacing() -> None:
    b, _ = effective_width(540.0, (120.0, 120.0))
    assert b == pytest.approx(120.0)
    b, _ = effective_width(360.0, (120.0, 120.0))
    assert b == pytest.approx(90.0)
    b, _ = effective_width(540.0, (120.0, None), (None, 6.0))
    assert b == pytest.approx(66.0)


def test_equivalent_inertia_has_no_reduction_and_caps_the_ratio() -> None:
    assert equivalent_inertia(1000.0, 3000.0, 1.0) == pytest.approx(3000.0)
    assert equivalent_inertia(1000.0, 3000.0, 2.0) == pytest.approx(3000.0)
    assert equivalent_inertia(1000.0, 3000.0, 0.25) == pytest.approx(2000.0)


def _beam_input(**changes: object) -> CompositeBeamInput:
    shape = _shape("W21X50")
    slab = Slab(tc=4.5, fc=4.0, Ec=EC, orientation="perpendicular", hr=3.0, wr=6.0, pitch=12.0)
    values: dict[str, object] = {
        "name": "B1",
        "shape": shape,
        "steel": STEEL,
        "slab": slab,
        "studs": Studs(diameter=0.75, Fu=65.0, height=4.5, strong=False),
        "span": 540.0,
        "b": 120.0,
        "mu": 678.0 * 12.0,
        "vu": 60.3,
        "mu_construction": 344.0 * 12.0,
        "live_deflection": 1.0,
    }
    values.update(changes)
    return CompositeBeamInput(**values)  # type: ignore[arg-type]


def test_check_designs_the_studs_and_passes_example_i1_loads() -> None:
    result = check_composite_beam(_beam_input())
    assert result.ok
    assert result.studs_per_half > 0
    assert 0.25 <= result.composite <= 1.0
    # Over 30 ft one of the Commentary's ductility conditions holds: at least half
    # composite action, or 16 kip/ft of stud strength along the shear span.
    per_foot = result.studs_per_half * result.qn / (540.0 / 2.0 / 12.0)
    assert result.composite >= 0.5 - 1e-9 or per_foot >= 16.0
    assert result.phi_mn >= 678.0 * 12.0
    assert math.isclose(result.camber % 0.25, 0.0, abs_tol=1e-12)
    assert all(met for _name, met, _text in result.details)


def test_check_reports_too_few_studs_given_by_the_user() -> None:
    result = check_composite_beam(_beam_input(studs_per_half=6))
    assert not result.ok
    assert any(check.ratio > 1.0 for check in result.checks)


def test_settings_save_nothing_by_default_and_round_trip() -> None:
    assert "composite" not in DesignSettings().model_dump(mode="json")
    deck = CompositeDeck(name="D1", hr=3.0, wr=6.0, pitch=12.0, tc=4.5, fc=4.0, wc=145.0 / 1728e3)
    settings = DesignSettings(
        composite=CompositeSettings(decks=[deck], beams=[CompositeBeam(element_id=5, deck="D1")])
    )
    dumped = settings.model_dump(mode="json")
    beam = dumped["composite"]["beams"][0]
    assert beam == {"element_id": 5, "deck": "D1"}
    assert DesignSettings.model_validate(dumped) == settings


def test_with_deck_replaces_a_deck_of_the_same_name() -> None:
    first = CompositeDeck(name="D1", hr=3.0, wr=6.0, pitch=12.0, tc=4.5, fc=4.0, wc=1.0)
    second = first.model_copy(update={"tc": 3.5})
    settings = with_deck(with_deck(None, first), second)
    assert [d.tc for d in settings.decks] == [3.5]


def test_deck_rib_width_is_the_average_but_not_over_the_top_opening() -> None:
    assert deck_rib_width(6.0, 7.0) == pytest.approx(6.5)
    assert deck_rib_width(8.0, 7.0) == pytest.approx(7.0)
