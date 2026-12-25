"""TIA-222-H earthquake on towers (core.towers.tia_seismic and core.towers.seismic_plan)."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from opensees_studio.core import Project
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.lattice_tower import Bracing, LatticeTowerSpec, uniform_panels
from opensees_studio.core.self_weight import weight_per_length
from opensees_studio.core.towers import (
    Appurtenance,
    TowerError,
    TowerLoads,
    TowerWind,
    plan_tower,
)
from opensees_studio.core.towers.guyed import STRANDS, GuyLevel, plan_guyed
from opensees_studio.core.towers.monopole import MonopoleSpec, PoleSegment, plan_monopole
from opensees_studio.core.towers.tia_seismic import (
    SITE_CLASSES,
    TowerSeismic,
    cantilever_deflections,
    design_accelerations,
    distribution_exponent,
    guyed_period,
    lateral_forces,
    lattice_period,
    rayleigh_period,
    seismic_coefficient,
    seismic_importance,
    site_coefficients,
)

GOLDEN = Path(__file__).resolve().parents[1] / "data" / "tia222_seismic_openxtorre.json"
EQ = TowerSeismic(ss=1.0, s1=0.4)
SPEC = LatticeTowerSpec(
    legs=3,
    base_width=4.5,
    top_width=1.5,
    taper_height=24.0,
    panels=uniform_panels(30.0, 10, Bracing.X),
)


def _project() -> Project:
    project = Project(ndm=3, ndf=6)
    project.materials.extend(default_materials(1, project.meta.units))
    return project


def _loads(model, name: str):  # type: ignore[no-untyped-def]
    pattern = next(p for p in model.patterns if p.name == name)
    return [
        load for pid, _kind, items in model.pattern_loads if pid == pattern.id for load in items
    ]


def test_the_coefficients_are_openxtorre_s() -> None:
    rows = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert len(rows) == 864
    for site, default, ss, s1, cat, t, pole, fa, fv, sds, sd1, ie, cs, ke in rows:
        name = SITE_CLASSES[site]
        assert site_coefficients(name, ss, s1, default_site=default) == pytest.approx((fa, fv))
        a = design_accelerations(name, ss, s1, default_site=default)
        assert a == pytest.approx((sds, sd1), rel=1e-15)
        assert seismic_importance(cat) == ie
        got = seismic_coefficient(a[0], a[1], s1, t, importance=ie, pole=pole, tl=8.0)
        assert got == pytest.approx(cs, rel=1e-15)
        assert distribution_exponent(t) == ke


def test_period_and_distribution_by_hand() -> None:
    # A tip load on a uniform cantilever: P L³ / 3 EI; Rayleigh of one mass is exact.
    d = cantilever_deflections([0.0, 2.0, 5.0], [3.0, 3.0], [0.0, 0.0, 7.0])
    assert d[-1] == pytest.approx(7.0 * 125.0 / 9.0)
    assert d[1] == pytest.approx(7.0 * 4.0 * (3 * 5.0 - 2.0) / 18.0)  # P a² (3L - a) / 6EI
    w, g = 7.0, 9.81
    assert rayleigh_period([0.0, 0.0, w], d, g) == pytest.approx(
        2.0 * math.pi * math.sqrt(d[-1] / g)
    )
    assert guyed_period(100.0) == pytest.approx(100.0**0.75 / 122.0)
    w1 = 10.0 * ((3.0 / 5.0) ** 2 + 0.15)
    assert lattice_period(100.0, 3.0, 5.0, 10.0, 2.0) == pytest.approx(
        100.0**2 / (4540.0 * 3.0 * math.sqrt(w1 / (w1 + 2.0)))
    )
    forces = lateral_forces([0.0, 10.0, 20.0], [5.0, 4.0, 2.0], 9.0, 2.0)
    assert forces == pytest.approx([0.0, 9.0 * 400.0 / 1200.0, 9.0 * 800.0 / 1200.0])
    with pytest.raises(ValueError, match="site class"):
        site_coefficients("F", 1.0, 0.4)


def test_the_tower_gets_earthquake_cases_and_combinations() -> None:
    project = _project()
    antennas = Appurtenance("Panels", 29.5, 0.85, 0.35, 0.25, 6)
    plan = plan_tower(
        project, SPEC, loads=TowerLoads(wind=TowerWind(45.0), seismic=EQ, appurtenances=(antennas,))
    )
    summary = plan.seismic
    assert summary is not None
    assert summary.sds == pytest.approx(2.0 / 3.0 * 1.2 * 1.0)  # class D by default: Fa 1.2
    assert summary.method == "TIA-222-H 2.7.7.1.3.2"
    model = plan.model
    assert [c.name for c in model.cases][-3:] == ["EQ 0°", "EQ 60°", "EQ 90°"]
    for name, (ux, uy) in (("EQ 0°", (0.0, 1.0)), ("EQ 90°", (1.0, 0.0))):
        loads = _loads(model, name)
        fx = sum(load.forces[0] for load in loads)
        fy = sum(load.forces[1] for load in loads)
        assert (fx, fy) == pytest.approx((ux * summary.base_shear, uy * summary.base_shear))
    assert summary.base_shear == pytest.approx(summary.cs * summary.weight)
    # The weight is the members' and the antennas' (6 × 0.25 kN).
    assert summary.weight > 6 * 250.0
    combination = next(c for c in model.combinations if c.name == "1.2D + 1.0Ev + 1.0 EQ 0°")
    factors = sorted(t.factor for t in combination.terms)
    assert factors == pytest.approx([1.0, 1.2 + 0.2 * summary.sds])
    low = next(c for c in model.combinations if c.name == "0.9D - 1.0Ev + 1.0 EQ 0°")
    assert sorted(t.factor for t in low.terms) == pytest.approx([0.9 - 0.2 * summary.sds, 1.0])
    envelope = next(c for c in model.combinations if c.name == "TIA-222-H strength envelope")
    assert {t.ref_id for t in envelope.terms} >= {combination.id, low.id}


def test_a_given_period_wins_and_bad_input_is_refused() -> None:
    project = _project()
    given = TowerSeismic(ss=1.0, s1=0.4, period=2.0)
    plan = plan_tower(project, SPEC, loads=TowerLoads(wind=TowerWind(45.0), seismic=given))
    assert plan.seismic is not None
    assert (plan.seismic.period, plan.seismic.method) == (2.0, "given")
    assert plan.seismic.exponent == pytest.approx(1.75)
    with pytest.raises(TowerError, match="negative"):
        plan_tower(project, SPEC, loads=TowerLoads(seismic=TowerSeismic(ss=-1.0, s1=0.4)))


def test_the_pole_period_is_rayleigh_s() -> None:
    project = _project()
    spec = MonopoleSpec(segments=(PoleSegment(12.0, 0.7, 0.5, 0.008),), sides=0)
    plan = plan_monopole(project, spec, loads=TowerLoads(seismic=EQ))
    summary = plan.seismic
    assert summary is not None and summary.method.startswith("Rayleigh")
    assert 0.05 < summary.period < 2.0
    assert [c.name for c in plan.model.cases if c.name.startswith("EQ")] == ["EQ 0°", "EQ 90°"]
    # R = 1.5 for a pole.
    expected = seismic_coefficient(
        summary.sds, summary.sd1, 0.4, summary.period, importance=1.0, pole=True
    )
    assert summary.cs == pytest.approx(expected)


def test_the_guyed_mast_counts_half_its_guys() -> None:
    spec = LatticeTowerSpec(
        legs=3,
        base_width=1.0,
        top_width=1.0,
        taper_height=0.0,
        panels=uniform_panels(30.0, 20, Bracing.X),
    )
    guys = (GuyLevel(30.0, 18.0, "EHS 1/2"),)
    project = _project()
    plan = plan_guyed(project, spec, guys, loads=TowerLoads(seismic=EQ))
    summary = plan.mast.seismic
    assert summary is not None and summary.method == "TIA-222-H 2.7.7.1.3.4"
    assert summary.period == pytest.approx(guyed_period(30.0 / 0.3048))
    plan.model.apply(project)
    coords = {n.id: n.coords for n in project.nodes}
    length = {e.id: math.dist(*(coords[n] for n in e.nodes)) for e in project.elements}
    members = sum(weight_per_length(project, e) * length[e.id] for e in plan.mast.tower.elements)
    guys_half = sum(0.5 * STRANDS["EHS 1/2"].weight * length[g] for g in plan.guys)
    assert summary.weight == pytest.approx(members + guys_half, rel=1e-9)
    assert any(c.name == "Comb: 1.2D + 1.0Ev + 1.0 EQ 0°" for c in project.analyses)
