"""The pedestrian pony truss solved by OpenSees, against the Guide's design example (Sec. 9).

The example loads each truss with 1.038 klf (Strength I) at its panel points and
reads the member forces from a truss analysis: chord U05-U06 134.57 kips
(compression), end post U00-L00 34.27 (compression), diagonal U00-L01 53.52
(tension), vertical U01-L01 28.04 (compression).
"""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project
from opensees_studio.core.analysis import StaticCase
from opensees_studio.core.bridges.aashto_lrfd import FOOT, KIP
from opensees_studio.core.bridges.footbridge import footbridge_spec, plan_footbridge
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.geometry.frame_options import EndRelease, FrameReleases
from opensees_studio.core.loads import LinearTimeSeries, NodalLoad, PlainLoadPattern
from opensees_studio.services.opensees_runner import OpenSeesRunner

PANEL_LOAD = 1.038 * 6.0 * KIP


def _bridge() -> tuple[Project, object, StaticCase]:
    project = Project(ndm=3, ndf=6)
    project.materials.extend(default_materials(1, project.meta.units))
    plan = plan_footbridge(project, footbridge_spec())
    plan.model.apply(project)
    bridge = plan.bridge
    loads = []
    for t in (0, 1):
        last = len(bridge.bottom[t]) - 1
        for k, node in enumerate(bridge.bottom[t]):
            force = PANEL_LOAD / 2.0 if k in (0, last) else PANEL_LOAD
            loads.append(NodalLoad(node_id=node, forces=(0.0, 0.0, -force, 0.0, 0.0, 0.0)))
    project.time_series.append(LinearTimeSeries(id=1))
    project.load_patterns.append(PlainLoadPattern(id=1, time_series_id=1, nodal_loads=loads))
    case = StaticCase(id=1, name="Strength I panel loads", pattern_ids=[1])
    project.analyses.append(case)
    return project, plan, case


def _member(project: Project, plan, group: str, a: tuple[int, int], b: tuple[int, int]) -> int:  # type: ignore[no-untyped-def]
    coords = {n.id: n.coords for n in project.nodes}
    elements = {e.id: e for e in project.elements}
    left = set(plan.bridge.truss_members[0])
    for element_id in plan.bridge.members[group]:
        if element_id not in left:
            continue
        ends = {
            (round(coords[n][0] / FOOT), round(coords[n][2] / FOOT))
            for n in elements[element_id].nodes
        }
        if ends == {a, b}:
            return element_id
    raise AssertionError(f"no {group} member from {a} to {b}")


def _forces(project: Project, plan, case: StaticCase) -> dict[str, float]:  # type: ignore[no-untyped-def]
    results = OpenSeesRunner(project).run(case)
    members = {
        "chord U05-U06": ("top_chords", (30, 5), (36, 5)),
        "end post U00-L00": ("end_posts", (0, 0), (0, 5)),
        "diagonal U00-L01": ("diagonals", (0, 5), (6, 0)),
        "vertical U01-L01": ("verticals", (6, 0), (6, 5)),
    }
    out = {}
    for name, (group, a, b) in members.items():
        element_id = _member(project, plan, group, a, b)
        out[name] = -float(np.asarray(results.element_forces[element_id])[-1][0]) / KIP
    return out


EXAMPLE = {
    "chord U05-U06": -134.57,
    "end post U00-L00": -34.27,
    "diagonal U00-L01": 53.52,
    "vertical U01-L01": -28.04,
}


def test_with_pinned_verticals_it_is_the_examples_truss_analysis() -> None:
    project, plan, case = _bridge()
    pinned = EndRelease(released=("M2", "M3"))
    for element in project.elements:
        if element.id in plan.bridge.members["verticals"] + plan.bridge.members["end_posts"]:
            element.releases = FrameReleases(i=pinned, j=pinned)
    forces = _forces(project, plan, case)
    for name, value in EXAMPLE.items():
        assert forces[name] == pytest.approx(value, rel=0.01), name


def test_the_u_frames_take_a_little_of_the_shear() -> None:
    """Verticals rigid with the floor beams carry some shear by bending: within 7 %."""
    project, plan, case = _bridge()
    forces = _forces(project, plan, case)
    assert forces["chord U05-U06"] == pytest.approx(EXAMPLE["chord U05-U06"], rel=0.01)
    for name in ("end post U00-L00", "diagonal U00-L01", "vertical U01-L01"):
        assert forces[name] == pytest.approx(EXAMPLE[name], rel=0.07), name
        assert abs(forces[name]) < abs(EXAMPLE[name])
