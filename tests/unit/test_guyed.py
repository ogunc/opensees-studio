"""Guyed masts (core.towers.guyed): strands, Ernst's modulus, guys, anchors and guy wind."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from opensees_studio.core import Project
from opensees_studio.core.lattice_tower import Bracing, LatticeTowerSpec, uniform_panels
from opensees_studio.core.materials import ElasticUniaxial
from opensees_studio.core.materials.library import InitStressMaterial
from opensees_studio.core.towers import TowerError, TowerLoads, TowerWind
from opensees_studio.core.towers.check import ROLE_PREFIXES
from opensees_studio.core.towers.guyed import (
    STRAND_E,
    STRANDS,
    GuyLevel,
    ernst_modulus,
    plan_guyed,
)
from opensees_studio.core.towers.tia_wind import PSF, kz, velocity_pressure
from opensees_studio.services.tower_check import guy_strands, tower_roles

SPEC = LatticeTowerSpec(
    legs=3,
    base_width=1.0,
    top_width=1.0,
    taper_height=0.0,
    panels=uniform_panels(30.0, 20, Bracing.X),
)
GUYS = (GuyLevel(15.0, 18.0, "EHS 3/8"), GuyLevel(30.0, 18.0, "EHS 1/2"))


def test_strands_in_si() -> None:
    s = STRANDS["EHS 1/2"]
    assert s.diameter == pytest.approx(0.0127)
    assert s.breaking == pytest.approx(26900 * 4.4482216152605)
    assert s.weight == pytest.approx(0.517 * 4.4482216152605 / 0.3048)
    assert s.area == pytest.approx(0.6 * 0.0127**2)


def test_ernst_modulus_by_hand() -> None:
    # 1/2" EHS, 20 m horizontal, 10 % of the breaking strength.
    s = STRANDS["EHS 1/2"]
    t = 0.1 * s.breaking
    wl = s.weight * 20.0
    expected = STRAND_E / (1 + wl**2 * s.area * STRAND_E / (12 * t**3))
    assert ernst_modulus(STRAND_E, s.area, s.weight, 20.0, t) == pytest.approx(expected)
    assert expected < STRAND_E
    # A taut guy loses next to nothing.
    assert ernst_modulus(STRAND_E, s.area, s.weight, 20.0, 10 * t) == pytest.approx(
        STRAND_E, rel=1e-3
    )
    with pytest.raises(TowerError):
        ernst_modulus(STRAND_E, s.area, s.weight, 20.0, 0.0)


def test_guys_anchors_and_materials() -> None:
    project = Project()
    plan = plan_guyed(project, SPEC, GUYS)
    model = plan.model
    assert len(plan.guys) == 6 and len(plan.anchors) == 3  # both levels share the anchors
    anchors = {n.id: n for n in model.nodes if n.id in plan.anchors}
    assert all(all(n.restraint) for n in anchors.values())
    assert all(math.hypot(*n.coords[:2]) == pytest.approx(18.0) for n in anchors.values())
    stressed = [m for m in model.materials if isinstance(m, InitStressMaterial)]
    elastic = {m.id: m for m in model.materials if isinstance(m, ElasticUniaxial)}
    assert len(stressed) == 6
    for guy in (e for e in model.elements if e.id in plan.guys):
        material = next(m for m in stressed if m.id == guy.material_id)
        assert elastic[material.material_id].Eneg == 0.0
        assert material.initStress * guy.area == pytest.approx(plan.tensions[guy.id])
    s = STRANDS["EHS 1/2"]
    assert max(plan.tensions.values()) == pytest.approx(0.1 * s.breaking)
    assert [g.name for g in model.groups][-2:] == ["Guys EHS 3/8", "Guys EHS 1/2"]
    assert all(c.algorithm == "Newton" for c in model.cases)


def test_wind_on_a_guy_by_hand() -> None:
    project = Project()
    bare = plan_guyed(
        project, SPEC, GUYS[1:], loads=TowerLoads(wind=TowerWind(45.0, service_speed=None))
    )
    mast_only = plan_guyed(
        project, SPEC, (GuyLevel(30.0, 18.0, "EHS 1/2"),), loads=TowerLoads(wind=None)
    )
    assert mast_only.model.pattern_loads  # the guys' weight
    case = next(c for c in bare.model.cases if c.name == "WIND 0°")
    loads = [
        items
        for pid, kind, items in bare.model.pattern_loads
        if pid == case.pattern_ids[0] and kind == "nodal_loads"
    ]
    # The last nodal loads of the case are the guys' (one per mast joint).
    guy_loads = loads[-1]
    top = max(n.coords[2] for n in bare.model.nodes)
    s = STRANDS["EHS 1/2"]
    total = sum(item.forces[1] for item in guy_loads)
    expected = 0.0
    nodes = {n.id: n for n in bare.model.nodes}
    for guy in (e for e in bare.model.elements if e.id in bare.guys):
        a, b = (nodes[n].coords for n in guy.nodes)
        length = math.dist(a, b)
        e = [(q - p) / length for p, q in zip(a, b, strict=True)]
        w = (0.0, 1.0)
        we = e[1]
        wn = (-we * e[0], 1 - we * e[1], -we * e[2])
        sine = math.sqrt(sum(c * c for c in wn))
        z_ft = (top + 0.0) / 2.0 / 0.3048
        qz = velocity_pressure(kz(z_ft, TowerWind(45.0).exposure), 1.0, 1.0, 45.0 / 0.44704) * PSF
        expected += 0.5 * qz * 0.85 * 1.2 * s.diameter * length * sine * (wn[1] * w[1])
    assert total == pytest.approx(expected, rel=1e-9)


def test_a_guyed_mast_is_straight_and_its_guys_on_it() -> None:
    project = Project()
    tapered = LatticeTowerSpec(3, 3.0, 1.0, 20.0, uniform_panels(30.0, 10))
    with pytest.raises(TowerError, match="straight"):
        plan_guyed(project, tapered, GUYS)
    with pytest.raises(TowerError, match="on the mast"):
        plan_guyed(project, SPEC, (GuyLevel(40.0, 18.0),))
    with pytest.raises(TowerError, match="outside"):
        plan_guyed(project, SPEC, (GuyLevel(20.0, 0.5),))
    with pytest.raises(TowerError, match="Unknown strand"):
        plan_guyed(project, SPEC, (GuyLevel(20.0, 18.0, "EHS 2"),))
    with pytest.raises(TowerError, match="at least one"):
        plan_guyed(project, SPEC, ())


def test_spanish_group_names_are_found() -> None:
    catalog = json.loads(
        (Path(__file__).resolve().parents[2] / "src/opensees_studio/data/i18n/es.json").read_text(
            encoding="utf-8"
        )
    )
    for english in ("Pole", "Legs", "Diagonals", "Horizontals"):
        assert ROLE_PREFIXES[catalog[english]] == ROLE_PREFIXES[english]
    names = {"legs": "Patas", "diagonals": "Diagonales", "horizontals": "Horizontales"}
    project = Project()
    plan = plan_guyed(project, SPEC, GUYS, group_names={**names, "guys": catalog["Guys"]})
    plan.model.apply(project)
    roles = tower_roles(project)
    assert set(roles.values()) == {"leg", "diagonal", "horizontal"}
    assert len(guy_strands(project)) == 6
