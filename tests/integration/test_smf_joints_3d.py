"""SMF joints of a 3D model: one check per frame plane, the column's axis in that plane.

The SEAOC 2012 IBC SSDM Vol. 4 Example 1 building is 3D; its line 1 is also an
example of its own as a 2D frame. The panel zone of a joint is the same in both
(the face moments come from Mpr and the hinge shears, not from the analysis).
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import (
    ElasticBeamColumn,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    StaticCase,
    UnitSystem,
)
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.geometry.frame_options import EndRelease, FrameReleases
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.steel_design import steel_frame_check

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def _report(stem: str):  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / f"{stem}.osmodel")
    runner = OpenSeesRunner(project)
    results = {case.id: runner.run(case) for case in project.analyses}
    return project, steel_frame_check(project, results, project.design)


def _joints(project, report, name: str):  # type: ignore[no-untyped-def]
    node = next(n.id for n in project.nodes if n.name == name)
    return {j.direction: j for j in report.joints if j.node_id == node}


@pytest.fixture(scope="module")
def building():  # type: ignore[no-untyped-def]
    return _report("seaoc_v4_e1_smf")


def test_the_3d_building_has_the_panel_zone_of_its_2d_line(building) -> None:  # type: ignore[no-untyped-def]
    """SEAOC p. 28: φRv = 870 kips; Ru = 1160 kips (see test_seaoc_v4_e1_smf.test_panel_zone)."""
    project, report = building
    line_project, line_report = _report("seaoc_v4_e1_smf_line1")
    flat = _joints(line_project, line_report, "C1-4")[""]
    joints = _joints(project, report, "C1-4")
    assert set(joints) == {"X"}
    joint = joints["X"]
    assert joint.panel_capacity == pytest.approx(flat.panel_capacity, rel=1e-6)
    assert joint.panel_demand == pytest.approx(flat.panel_demand, rel=1e-4)  # gravity shears
    assert joint.panel_demand == pytest.approx(1160.0, rel=0.02)
    assert joint.continuity_required == flat.continuity_required
    # The column axial force differs between the building and the line alone.
    assert 1.0 < joint.ratio < 2.03


def test_the_frames_of_both_directions_are_checked(building) -> None:  # type: ignore[no-untyped-def]
    project, report = building
    directions = {j.direction for j in report.joints}
    assert directions == {"X", "Y"}
    assert set(_joints(project, report, "A2-4")) == {"Y"}


FIXED = (True,) * 6
PIN = (True, True, True, False, False, False)


def _section(name: str, sid: int):  # type: ignore[no-untyped-def]
    return shape_to_elastic_section(
        get_shape(name),
        elastic_modulus=29_000.0,
        shear_modulus=11_200.0,
        section_id=sid,
        name=name,
        units=UnitSystem.US_IN_KIP,
        ndm=3,
    )


def _corner() -> Project:
    """A column with a beam along X (its flanges), one along Y (its web), one pinned."""
    pinned = FrameReleases(i=EndRelease(released=("M2", "M3")))
    return Project(
        meta=ProjectMeta(units=UnitSystem.US_IN_KIP),
        ndm=3,
        ndf=6,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=FIXED),
            Node(id=2, coords=(0.0, 0.0, 144.0)),
            Node(id=3, coords=(240.0, 0.0, 144.0), restraint=PIN),
            Node(id=4, coords=(0.0, 240.0, 144.0), restraint=PIN),
            Node(id=5, coords=(0.0, -240.0, 144.0), restraint=PIN),
        ],
        sections=[_section("W14X90", 1), _section("W18X35", 2)],
        elements=[
            ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1),
            ElasticBeamColumn(id=2, nodes=(2, 3), section_id=2),
            ElasticBeamColumn(id=3, nodes=(2, 4), section_id=2),
            ElasticBeamColumn(id=4, nodes=(2, 5), section_id=2, releases=pinned),
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=2, forces=(10.0, 10.0, -50.0, 0.0, 0.0, 0.0))],
            )
        ],
        analyses=[StaticCase(id=1, name="EQ", pattern_ids=[1])],
        design=DesignSettings(fy=50.0, fu=65.0, ry=1.1, seismic_system="SMF"),
    )


def test_a_beam_on_the_column_web_has_no_panel_zone() -> None:
    project = _corner()
    runner = OpenSeesRunner(project)
    results = {case.id: runner.run(case) for case in project.analyses}
    report = steel_frame_check(project, results, project.design)
    joints = {j.direction: j for j in report.joints if j.node_id == 2}
    assert set(joints) == {"X", "Y"}
    strong, weak = joints["X"], joints["Y"]
    # The pinned beam along -Y takes no part: one beam in each plane.
    assert strong.beams == 1 and weak.beams == 1
    assert strong.panel_capacity > 0.0 and strong.panel_status in ("OK", "NG")
    assert weak.panel_capacity == 0.0 and weak.panel_status == ""
    assert weak.continuity_status == ""
    # The same beam and column load: the weak axis (Zy) gives the lower ratio.
    column, beam = get_shape("W14X90"), get_shape("W18X35")
    assert column.zy < column.zx
    assert weak.ratio < strong.ratio
    assert beam.zx > 0.0
