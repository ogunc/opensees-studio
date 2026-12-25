"""Monopoles: shafts and laps, polygon properties, TIA-222-H wind on a pole, P-Delta cases."""

from __future__ import annotations

import itertools
import math

import pytest

from opensees_studio.core import Project
from opensees_studio.core.towers import Appurtenance, FeedLine, TowerError, TowerLoads, TowerWind
from opensees_studio.core.towers.monopole import (
    MonopoleSpec,
    PoleSegment,
    plan_monopole,
    pole_properties,
)
from opensees_studio.core.towers.tia_wind import (
    FT,
    MPH,
    PSF,
    Exposure,
    kz,
    pole_cf,
    velocity_pressure,
)


def _spec(sides: int = 12) -> MonopoleSpec:
    return MonopoleSpec(
        segments=(PoleSegment(12.0, 0.9, 0.7, 0.008), PoleSegment(10.0, 0.72, 0.5, 0.006, lap=1.0)),
        sides=sides,
        element_length=1.5,
    )


def test_polygon_and_tube_properties() -> None:
    d, t = 0.6, 0.01
    area, inertia, torsion = pole_properties(0, d, t)
    assert area == pytest.approx(math.pi * (d**2 - (d - 2 * t) ** 2) / 4)
    assert torsion == pytest.approx(2 * inertia)
    # A polygon of many sides tends to the thin tube of its mid-wall circle.
    a = (d - t) / 2
    big = pole_properties(18, d, t)
    assert big[0] == pytest.approx(2 * math.pi * a * t, rel=0.02)
    assert big[1] == pytest.approx(math.pi * a**3 * t, rel=0.03)
    # A square tube (4 sides) by hand: side 2a, I = 2 (t s³/12) + 2 (s t a²).
    s = 2 * a
    square = pole_properties(4, d, t)
    assert square[0] == pytest.approx(4 * s * t)
    assert square[1] == pytest.approx(2 * t * s**3 / 12 + 2 * s * t * a * a)


def test_shafts_laps_and_members() -> None:
    plan = plan_monopole(Project(), _spec())
    assert plan.pole.spec.elevations() == [(0.0, 12.0), (11.0, 21.0)]
    zs = [n.coords[2] for n in plan.pole.nodes]
    assert zs[0] == 0.0 and zs[-1] == pytest.approx(21.0) and 12.0 in zs
    assert all(b - a <= 1.5 + 1e-9 for a, b in itertools.pairwise(zs))
    assert {e.geom_transf for e in plan.pole.elements} == {"PDelta"}
    assert plan.pole.nodes[0].restraint == (True,) * 6
    # The upper shaft shows from 12 m: its first member's diameter is that of 12.75 m.
    first_upper = next(
        e for e in plan.pole.elements if plan.pole.nodes[e.nodes[0] - 1].coords[2] == 12.0
    )
    assert plan.pole.diameters[first_upper.id] == pytest.approx(0.72 - 0.22 * 1.75 / 10.0)
    assert plan.model.workspace == "tower" and plan.model.groups[0].name == "Pole"


def test_the_wind_on_the_pole_by_hand() -> None:
    wind = TowerWind(speed=45.0, exposure=Exposure.C, service_speed=None)
    plan = plan_monopole(Project(), _spec(0), loads=TowerLoads(wind=wind))
    v = 45.0 / MPH
    total = 0.0
    nodes = {n.id: n.coords for n in plan.pole.nodes}
    for element in plan.pole.elements:
        z0, z1 = (nodes[n][2] for n in element.nodes)
        zm, d = (z0 + z1) / 2, plan.pole.diameters[element.id]
        k = kz(zm / FT, Exposure.C)
        qz = velocity_pressure(k, 1.0, 1.0, v, pole=True) * PSF
        cf = pole_cf(0, math.sqrt(k) * v * d / FT)
        total += qz * 1.10 * cf * d * (z1 - z0)
    assert plan.wind["WIND 0°"] == pytest.approx(total)
    pattern = next(p for p in plan.model.patterns if p.name == "WIND 90°")
    loads = next(items for pid, _l, items in plan.model.pattern_loads if pid == pattern.id)
    assert sum(load.forces[0] for load in loads) == pytest.approx(total)


def test_combinations_are_p_delta_cases_of_their_own() -> None:
    loads = TowerLoads(
        wind=TowerWind(speed=40.0),
        appurtenances=(Appurtenance("Panels", 21.0, 0.85, 0.35, 0.25, 6, 0.0, 0.8),),
        feed_lines=(FeedLine(0.0, 21.0, 0.1, 0.04),),
    )
    plan = plan_monopole(Project(), _spec(), loads=loads)
    cases = {c.name: c for c in plan.model.cases}
    combo = next(c for c in plan.model.combinations if c.name == "1.2D + 1.0 WIND 0°")
    (term,) = combo.terms
    case = next(c for c in plan.model.cases if c.id == term.ref_id)
    assert case.name == "Comb: 1.2D + 1.0 WIND 0°" and case.algorithm == "Newton"
    assert sorted(case.pattern_factors) == [1.0, 1.2]
    assert "WIND SERVICE 90°" in cases
    envelope = next(c for c in plan.model.combinations if c.name == "TIA-222-H strength envelope")
    assert envelope.combination_type == "Envelope" and len(envelope.terms) == 4


def test_bad_poles_are_refused() -> None:
    with pytest.raises(TowerError, match="8, 12, 16 or 18"):
        plan_monopole(Project(), MonopoleSpec((PoleSegment(10, 0.5, 0.4, 0.01),), sides=5))
    with pytest.raises(TowerError, match="wider than the bottom"):
        plan_monopole(Project(), MonopoleSpec((PoleSegment(10, 0.4, 0.5, 0.01),)))
    with pytest.raises(TowerError, match="twice the wall"):
        plan_monopole(Project(), MonopoleSpec((PoleSegment(10, 0.5, 0.01, 0.01),)))
    with pytest.raises(TowerError, match="lap"):
        plan_monopole(
            Project(),
            MonopoleSpec((PoleSegment(10, 0.5, 0.4, 0.01), PoleSegment(5, 0.4, 0.3, 0.01, lap=6))),
        )
    with pytest.raises(TowerError, match="3D frame model"):
        plan_monopole(Project(ndm=2, ndf=3), _spec())
