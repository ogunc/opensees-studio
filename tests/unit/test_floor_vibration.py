"""AISC Design Guide 11 (2nd ed.) Chapter 4 walking vibration, Examples 4.1 and 4.2.

Each value the Design Guide prints is held within 1 % (it rounds its steps).
Units: lb and in., g = 386 in./s².
"""

from __future__ import annotations

import pytest

from opensees_studio.core import Project, ProjectMeta, UnitSystem
from opensees_studio.core.design.composite_beam import concrete_modulus
from opensees_studio.core.design.composite_model import CompositeDeck, CompositeSettings
from opensees_studio.core.design.floor_vibration import (
    FloorInput,
    FloorMember,
    FloorSlab,
    Joist,
    dynamic_modular_ratio,
    floor_vibration,
    joist_reduction,
    slab_width,
)
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.vibration_model import FloorBay
from opensees_studio.core.units import length_scale, stress_scale
from opensees_studio.services.floor_vibration import floor_vibration_check
from opensees_studio.services.memory_tables import MEMORY_SECTIONS, Ids

FT = 12.0
ES = 29e6


def _close(value: float, expected: float, rel: float = 0.01) -> None:
    assert value == pytest.approx(expected, rel=rel)


def _example_4_1() -> FloorInput:
    slab = FloorSlab(tc=3.25, hr=2.0, Ec=concrete_modulus(110.0, 4.0) * 1000.0, weight=41.0 / 144)
    beam = FloorMember(
        span=35 * FT,
        spacing=10 * FT,
        area=10.3,
        inertia=510.0,
        depth=17.7,
        weight=35 / FT,
        factor=1.5,
    )
    girder = FloorMember(
        span=30 * FT, spacing=35 * FT, area=14.7, inertia=984.0, depth=20.8, weight=50 / FT
    )
    return FloorInput(
        slab,
        beam,
        girder,
        es=ES,
        live=11 / 144,
        superimposed=4 / 144,
        damping=0.03,
        floor_width=150 * FT,
        floor_length=105 * FT,
        g=386.0,
        po=65.0,
    )


def test_example_4_1_hot_rolled_exterior_bay() -> None:
    inp = _example_4_1()
    _close(dynamic_modular_ratio(ES, inp.slab.Ec), 9.30)
    result = floor_vibration(inp)
    beam, girder = result.beam, result.girder
    assert girder is not None
    _close(beam.inertia, 1840.0)
    _close(beam.load * FT, 595.0)
    _close(beam.deflection, 0.376)
    _close(beam.frequency, 5.77)
    _close(beam.width / FT, 32.2)
    _close(beam.weight, 101_000.0)
    _close(girder.inertia, 3280.0)
    _close(girder.load * FT, 2130.0)
    _close(girder.deflection, 0.408)
    _close(girder.frequency, 5.54)
    _close(girder.width / FT, 63.8)
    _close(girder.weight, 116_000.0)
    _close(result.fn, 3.99)
    _close(result.weight, 109_000.0)
    _close(result.acceleration, 0.0049)
    assert result.ok


def test_example_4_2_joists_on_a_girder_with_seats() -> None:
    slab = FloorSlab(tc=3.5, hr=1.5, Ec=concrete_modulus(145.0, 3.0) * 1000.0, weight=53.4 / 144)
    joist = FloorMember(
        span=30 * FT,
        spacing=4 * FT,
        area=1.91,
        inertia=0.0,
        depth=30.0,
        weight=17.6 / FT,
        c_top=13.4,
        joist=Joist(i_chords=384.0, depth=30.0),
    )
    girder = FloorMember(
        span=20 * FT,
        spacing=30 * FT,
        area=16.2,
        inertia=1350.0,
        depth=23.6,
        weight=55 / FT,
        seat=2.5,
    )
    inp = FloorInput(
        slab,
        joist,
        girder,
        es=ES,
        live=11 / 144,
        superimposed=4 / 144,
        damping=0.03,
        floor_width=60 * FT,
        floor_length=90 * FT,
        g=386.0,
        po=65.0,
        cg=1.6,
        girder_on_seats=True,
    )
    _close(joist_reduction(30 * FT, Joist(384.0, 30.0)), 0.815)
    result = floor_vibration(inp)
    assert result.girder is not None
    _close(result.beam.inertia, 587.0)
    _close(result.beam.load * FT, 291.0)
    _close(result.beam.deflection, 0.312)
    _close(result.beam.frequency, 6.33)
    _close(result.beam.width / FT, 31.2)
    _close(result.beam.weight, 68_100.0)
    _close(result.girder.inertia, 2300.0)
    _close(result.girder.deflection, 0.121)
    _close(result.girder.frequency, 10.2)
    _close(result.girder.width / FT, 37.7)
    _close(result.girder.weight, 56_300.0)
    _close(result.fn, 5.37)
    _close(result.weight, 65_700.0)
    _close(result.acceleration, 0.00503)


def test_round_rod_webs_and_the_cap_of_cr() -> None:
    assert joist_reduction(400.0, Joist(100.0, 20.0, "round_rod")) == pytest.approx(0.721 + 0.145)
    assert joist_reduction(2000.0, Joist(100.0, 20.0, "round_rod")) == pytest.approx(0.9)


def test_edge_slab_width_and_free_edge_beam_panel() -> None:
    assert slab_width(420.0, 120.0, edge=True, overhang=6.0) == pytest.approx(66.0)
    interior = floor_vibration(_example_4_1())
    edge_inp = _example_4_1()
    edge = floor_vibration(FloorInput(**{**edge_inp.__dict__, "cj": 1.0}))
    assert edge.beam.width == pytest.approx(interior.beam.width / 2.0)
    assert edge.acceleration > interior.acceleration


def test_a_floor_below_3_hz_is_flagged() -> None:
    inp = _example_4_1()
    soft = FloorMember(**{**inp.beam.__dict__, "span": 70 * FT, "spacing": 30 * FT})
    result = floor_vibration(FloorInput(**{**inp.__dict__, "beam": soft}))
    assert result.fn < 3.0
    assert not result.ok
    assert any("below 3 Hz" in note for note in result.notes)


@pytest.mark.parametrize(
    "units", [UnitSystem.US_IN_KIP, UnitSystem.US_FT_KIP, UnitSystem.SI_M_KN, UnitSystem.SI_MM_N]
)
def test_a_saved_bay_reproduces_example_4_1_in_any_units(units: UnitSystem) -> None:
    inch = length_scale(UnitSystem.US_IN_KIP, units)
    ksi = stress_scale(UnitSystem.US_IN_KIP, units)
    deck = CompositeDeck(
        name="D",
        hr=2 * inch,
        wr=6 * inch,
        pitch=12 * inch,
        tc=3.25 * inch,
        fc=4 * ksi,
        wc=110 / 1728e3 * ksi / inch,
        lightweight=True,
    )
    bay = FloorBay(
        name="B1",
        deck="D",
        beam_shape="W18X35",
        beam_span=420 * inch,
        beam_spacing=120 * inch,
        girder_shape="W21X50",
        girder_span=360 * inch,
        floor_width=1800 * inch,
        floor_length=1260 * inch,
        beam_factor=1.5,
    )
    project = Project(meta=ProjectMeta(units=units), ndm=3, ndf=6)
    project.design = DesignSettings(composite=CompositeSettings(decks=[deck], floor_bays=[bay]))
    report = floor_vibration_check(project)
    (row,) = report.rows
    assert row.notes == []
    assert row.result is not None
    _close(row.result.fn, 3.99)
    _close(row.result.acceleration, 0.0049)
    assert row.status == "OK"
    tables = dict(MEMORY_SECTIONS)["dg11_floor_vibration"](None, Ids(project))
    assert [t.odt_name for t in tables] == ["FloorVibration", "FloorBay"]
    assert tables[0].rows[0][-1] == "OK"


def test_a_bay_on_a_missing_slab_or_shape_says_so() -> None:
    project = Project(meta=ProjectMeta(units=UnitSystem.US_IN_KIP), ndm=3, ndf=6)
    bay = FloorBay(
        name="B",
        deck="nope",
        beam_shape="W18X35",
        beam_span=420.0,
        beam_spacing=120.0,
        floor_width=1800.0,
        floor_length=1200.0,
    )
    project.design = DesignSettings(composite=CompositeSettings(floor_bays=[bay]))
    (row,) = floor_vibration_check(project).rows
    assert row.result is None and row.notes == ["Slab nope is not defined."]


def test_floor_bays_save_only_what_differs_from_the_defaults() -> None:
    bay = FloorBay(
        name="B",
        deck="D",
        beam_shape="W18X35",
        beam_span=420.0,
        beam_spacing=120.0,
        floor_width=1800.0,
        floor_length=1200.0,
    )
    assert bay.model_dump(mode="json") == {
        "name": "B",
        "deck": "D",
        "beam_shape": "W18X35",
        "beam_span": 420.0,
        "beam_spacing": 120.0,
        "floor_width": 1800.0,
        "floor_length": 1200.0,
    }
    assert "floor_bays" not in CompositeSettings().model_dump(mode="json")
