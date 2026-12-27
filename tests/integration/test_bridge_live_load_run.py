"""Design → Bridge Live Load on a planned truss bridge solved by OpenSees."""

from __future__ import annotations

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project
from opensees_studio.core.analysis import InfluenceLineCase
from opensees_studio.core.bridges import aashto_lrfd as lrfd
from opensees_studio.core.bridges.truss import BridgeLoads, TrussBridgeSpec, plan_truss_bridge
from opensees_studio.core.default_materials import default_materials
from opensees_studio.services.bridge_live_load import (
    BridgeLiveLoadError,
    bridge_live_load,
    default_cases,
)
from opensees_studio.services.opensees_runner import OpenSeesRunner


def _solved() -> tuple[Project, object, dict[int, object]]:
    project = Project(ndm=3, ndf=6)
    project.materials.extend(default_materials(1, project.meta.units))
    spec = TrussBridgeSpec(panels=7)
    plan = plan_truss_bridge(project, spec, loads=BridgeLoads(barrier_weight=5.0))
    plan.model.apply(project)
    results = {
        case.id: OpenSeesRunner(project).run(case)
        for case in project.analyses
        if case.name in ("DEAD", "DW") or isinstance(case, InfluenceLineCase)
    }
    return project, plan, results


def test_hl93_lanes_and_the_strength_envelope_of_a_truss_bridge() -> None:
    project, plan, results = _solved()
    dc, dw = default_cases(project)
    report = bridge_live_load(project, results, dc_case=dc, dw_case=dw)
    spec = TrussBridgeSpec(panels=7)
    assert report.roadway == pytest.approx((-spec.roadway / 2.0, spec.roadway / 2.0))
    assert report.lanes == lrfd.design_lanes(spec.roadway)[0]
    assert len(report.members) == len(project.elements)
    rows = {m.element_id: m for m in report.members}

    chord = rows[plan.bridge.members["bottom_chords"][3]]
    assert chord.dc > 0.0 and chord.dw > 0.0
    assert chord.ll_max > 0.1 * chord.dc
    assert chord.ll_min == pytest.approx(0.0, abs=1e-6 * chord.ll_max)
    assert chord.strength_max == pytest.approx(
        1.25 * chord.dc + 1.5 * chord.dw + 1.75 * chord.ll_max
    )
    assert chord.strength_min == pytest.approx(0.9 * chord.dc + 0.65 * chord.dw)
    assert chord.service_max == pytest.approx(chord.dc + chord.dw + chord.ll_max)

    top = rows[plan.bridge.members["top_chords"][3]]
    assert top.dc < 0.0 and top.ll_min < 0.0
    assert top.strength_min == pytest.approx(1.25 * top.dc + 1.5 * top.dw + 1.75 * top.ll_min)

    # IM acts on the axles only: a larger IM gives more, no IM less.
    none = bridge_live_load(project, results, dc_case=dc, dw_case=dw, im=0.0)
    lower = {m.element_id: m for m in none.members}[chord.element_id]
    assert 0.0 < lower.ll_max < chord.ll_max


def test_without_the_influence_lines_it_says_what_to_run() -> None:
    project, _plan, results = _solved()
    statics = {k: v for k, v in results.items() if not hasattr(v, "distances")}
    with pytest.raises(BridgeLiveLoadError, match="Influence stringer"):
        bridge_live_load(project, statics, dc_case=None, dw_case=None)


def test_the_maintenance_vehicle_on_a_pedestrian_bridge() -> None:
    import numpy as np

    from opensees_studio.core.bridges import pedestrian as ped
    from opensees_studio.core.bridges.footbridge import (
        FootbridgeLoads,
        footbridge_spec,
        plan_footbridge,
    )
    from opensees_studio.core.bridges.lanes import lever_weights
    from opensees_studio.core.influence import moving_load_envelope
    from opensees_studio.core.units import metres_per_unit, newtons_per_unit
    from opensees_studio.services.bridge_live_load import stringer_cases

    project = Project(ndm=3, ndf=6)
    project.materials.extend(default_materials(1, project.meta.units))
    plan = plan_footbridge(project, footbridge_spec(), loads=FootbridgeLoads())
    plan.model.apply(project)
    results = {
        case.id: OpenSeesRunner(project).run(case)
        for case in project.analyses
        if case.name == "DEAD" or isinstance(case, InfluenceLineCase)
    }
    dc, _dw = default_cases(project)
    report = bridge_live_load(project, results, dc_case=dc, dw_case=None, vehicle="H5")
    assert report.vehicle == "H5"
    chord = {m.element_id: m for m in report.members}[plan.bridge.members["bottom_chords"][5]]
    assert chord.ll_max > 0.0
    assert chord.strength_max == pytest.approx(
        (1.25 if chord.dc > 0.0 else 0.9) * chord.dc + 1.75 * chord.ll_max
    )
    # The maintenance vehicle is Strength I only.
    assert chord.service_max == pytest.approx(chord.dc)

    # The batch equals the scalar sweep at the worst place across, in project units.
    metres = metres_per_unit(project.meta.units)
    newtons = newtons_per_unit(project.meta.units)
    axles = [lrfd.Axle(a.load / newtons, a.offset / metres) for a in ped.vehicle_named("H5").axles]
    lines = [(y, results[c.id]) for y, c in stringer_cases(project)]
    offsets = [y for y, _ in lines]
    left, right = report.roadway
    gauge = ped.VEHICLE_WHEEL_SPACING / metres
    places = np.concatenate([[left, right - gauge], offsets, np.array(offsets) - gauge])
    best = 0.0
    for y in np.unique(np.clip(places, left, right - gauge)):
        w = (lever_weights(offsets, y) + lever_weights(offsets, y + gauge)) / 2.0
        line = sum(
            wk * -np.asarray(res.element_forces[chord.element_id])[:, 0] / abs(res.load)
            for wk, (_, res) in zip(w, lines, strict=True)
        )
        best = max(best, moving_load_envelope(lines[0][1].distances, line, axles).maximum)
    assert chord.ll_max == pytest.approx(best, rel=1e-9)
