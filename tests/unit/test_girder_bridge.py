"""The girder bridge planner against Steel Bridge Design Handbook (2022) Design
Example 2B, section 4.1 (loads per girder)."""

from __future__ import annotations

import pytest

from opensees_studio.core import Project
from opensees_studio.core.bridges import aashto_lrfd as lrfd
from opensees_studio.core.bridges.girder import (
    GirderBridgeLoads,
    GirderBridgeSpec,
    plan_girder_bridge,
)
from opensees_studio.core.bridges.truss import BridgeError
from opensees_studio.core.default_materials import default_materials

FT = lrfd.FOOT
IN = FT / 12.0
KLF = lrfd.KLF / 1000.0  # kN/m

SPEC = GirderBridgeSpec(
    spans=(90 * FT, 90 * FT), girders=4, spacing=10 * FT, overhang=3.5 * FT, barrier_width=1.5 * FT
)
LOADS = GirderBridgeLoads(concrete_unit_weight=0.150 * lrfd.KIP / FT**3)


def _project() -> Project:
    project = Project(ndm=3, ndf=6)
    project.materials.extend(default_materials(project.next_material_id(), project.meta.units))
    return project


def test_loads_of_example_2b() -> None:
    plan = plan_girder_bridge(_project(), SPEC, LOADS)
    b = plan.summary.breakdown
    assert b["slab"] / KLF == pytest.approx(0.983, abs=5e-4)
    assert b["haunch"] / KLF == pytest.approx(0.010, abs=5e-4)
    assert b["overhang taper"] / KLF == pytest.approx(0.018, abs=5e-4)
    assert b["forms"] / KLF == pytest.approx(0.098, abs=5e-4)
    assert b["details"] / KLF == pytest.approx(0.018)
    # DC1 1.376 klf with the 0.249 klf beam; DC2 0.260; DW 0.213.
    assert plan.summary.dc1 / KLF + 0.249 == pytest.approx(
        1.376, abs=2e-3
    )  # the example sums rounded parts
    assert plan.summary.dc2 / KLF == pytest.approx(0.260)
    assert plan.summary.dw / KLF == pytest.approx(0.2125)
    assert plan.summary.lanes == 2


def test_model_and_design_record() -> None:
    project = _project()
    plan = plan_girder_bridge(project, SPEC, LOADS)
    model = plan.model
    # One girder line stands for the four (line-girder analysis).
    assert len(plan.lines) == 1
    assert len(plan.lines[0]) == 12
    assert len(model.nodes) == 13
    pinned = [n for n in model.nodes if n.restraint[0]]
    assert len(pinned) == 1  # one fixed bearing, the others slide
    assert sum(1 for n in model.nodes if n.restraint[2]) == 3
    deck = model.design.girder_bridge
    assert deck.girders == 4 and len(deck.lines) == 1
    assert deck.de == pytest.approx(2.0 * FT)
    assert deck.slab == pytest.approx(8.0 * IN)
    assert deck.haunch == pytest.approx((2.0 - 1.42) * IN, rel=1e-6)
    assert deck.bracing == pytest.approx(15.0 * FT)
    assert deck.rebar_top == pytest.approx(0.01 * 8.0 * IN * 2 / 3)
    assert {c.name for c in model.combinations} == {"Strength I (DC, DW)", "Service I (DC, DW)"}
    influence = [c for c in model.cases if c.type == "InfluenceLine"]
    assert [c.id for c in influence] == [line.influence_case for line in deck.lines]
    applied = project.model_copy(deep=True)
    model.apply(applied)
    applied.validate_references()


def test_bad_bridges_are_refused() -> None:
    with pytest.raises(BridgeError):
        plan_girder_bridge(_project(), GirderBridgeSpec(girders=3))
    with pytest.raises(BridgeError):
        plan_girder_bridge(_project(), GirderBridgeSpec(spans=()))
    with pytest.raises(BridgeError):
        plan_girder_bridge(Project(ndm=2, ndf=3), SPEC)
