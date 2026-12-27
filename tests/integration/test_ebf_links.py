"""Design → EBF Links on a one-storey inverted-V EBF: the forces and drift the check reads.

The frame has the second-floor link of SEAOC 2012 IBC SSDM Vol. 4 Example 5
(W10x68, e = 48 in, a 30 ft bay, 12 ft storey); the load is a round number so
the link shear and the drift can be told by statics.
"""

from __future__ import annotations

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
from opensees_studio.core.design.ebf_model import EbfLink, EbfSettings
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.geometry.frame_options import EndRelease, FrameReleases
from opensees_studio.services.ebf_check import ebf_check
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.steel_design import steel_frame_check

FIXED = (True, True, True, False, False, False)
PINNED = FrameReleases(i=EndRelease(released=("M3",)))


def _section(name: str, sid: int):  # type: ignore[no-untyped-def]
    return shape_to_elastic_section(
        get_shape(name),
        elastic_modulus=29_000.0,
        shear_modulus=11_200.0,
        section_id=sid,
        name=name,
        units=UnitSystem.US_IN_KIP,
        ndm=2,
    )


def _frame(load: float = 100.0) -> Project:
    nodes = [
        Node(id=1, coords=(0.0, 0.0, 0.0), restraint=FIXED),
        Node(id=2, coords=(360.0, 0.0, 0.0), restraint=FIXED),
        Node(id=3, coords=(0.0, 0.0, 144.0)),
        Node(id=4, coords=(156.0, 0.0, 144.0)),
        Node(id=5, coords=(204.0, 0.0, 144.0)),
        Node(id=6, coords=(360.0, 0.0, 144.0)),
    ]
    beam = {"section_id": 1}
    elements = [
        ElasticBeamColumn(id=1, nodes=(1, 3), section_id=2),
        ElasticBeamColumn(id=2, nodes=(2, 6), section_id=2),
        ElasticBeamColumn(id=3, nodes=(3, 4), **beam),
        ElasticBeamColumn(id=4, nodes=(4, 5), **beam),
        ElasticBeamColumn(id=5, nodes=(5, 6), **beam),
        ElasticBeamColumn(id=6, nodes=(1, 4), section_id=3, releases=PINNED),
        ElasticBeamColumn(id=7, nodes=(2, 5), section_id=3, releases=PINNED),
    ]
    return Project(
        meta=ProjectMeta(units=UnitSystem.US_IN_KIP),
        ndm=2,
        ndf=3,
        nodes=nodes,
        sections=[_section("W10X68", 1), _section("W12X96", 2), _section("W10X77", 3)],
        elements=elements,
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=3, forces=(load, 0.0, 0.0, 0.0, 0.0, 0.0))],
            )
        ],
        analyses=[StaticCase(id=1, name="EQ", pattern_ids=[1])],
        design=DesignSettings(
            fy=50.0,
            fu=65.0,
            ry=1.1,
            seismic_system="EBF",
            ebf=EbfSettings(links=[EbfLink(element_id=4)], cd=4.0),
        ),
    )


@pytest.fixture(scope="module")
def checked():  # type: ignore[no-untyped-def]
    project = _frame()
    runner = OpenSeesRunner(project)
    results = {case.id: runner.run(case) for case in project.analyses}
    return project, results, ebf_check(project, results)


def test_link_shear_follows_statics(checked) -> None:  # type: ignore[no-untyped-def]
    _project, _results, report = checked
    (row,) = report.rows
    # Moments about the right base: the link shear is H h / L = 100 x 144 / 360 = 40 k,
    # less what the columns take in bending.
    assert 30.0 < row.vr < 40.5
    assert row.shape == "W10X68"
    assert row.strength is not None and row.strength.vp == pytest.approx(124.9, abs=0.1)
    assert row.available == pytest.approx(0.9 * row.strength.vp)
    assert row.ratio == pytest.approx(row.vr / row.available)
    assert row.v_e == pytest.approx(row.vr)
    assert row.alpha == pytest.approx(1.25 * 1.1 * row.strength.vp / row.vr)
    assert row.rotation_limit == 0.08
    assert report.drift_cases == ["EQ"]


def test_link_rotation_from_the_storey_drift(checked) -> None:  # type: ignore[no-untyped-def]
    _project, results, report = checked
    (row,) = report.rows
    assert row.rotation is not None
    assert row.rotation.bay == pytest.approx(360.0)
    u = results[1].node_disp
    drift = max(abs(float(u[n][-1][0])) for n in (4, 5)) / 144.0
    assert row.rotation.theta_e == pytest.approx(drift, rel=1e-6)
    assert row.rotation.gamma_p == pytest.approx(360.0 / 48.0 * 3.0 * drift, rel=1e-6)
    assert row.stiffeners is not None and row.stiffeners.spacing is not None
    assert row.status == "OK"


def test_steel_frame_check_carries_the_link_report() -> None:
    project = _frame(load=200.0)
    runner = OpenSeesRunner(project)
    results = {case.id: runner.run(case) for case in project.analyses}
    report = steel_frame_check(project, results, project.design)
    assert report.ebf is not None and len(report.ebf.rows) == 1
    assert any(m.element_id == 4 for m in report.members)


def test_capacity_design_amplifies_braces_beams_and_columns(checked) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.services.ebf_capacity import ebf_capacity_alternatives
    from opensees_studio.services.steel_design import CapacityDesign, static_field

    project, results, report = checked
    (row,) = report.rows
    fields = {1: static_field(project, results[1])}
    extra: dict = {}
    out, records = ebf_capacity_alternatives(
        project,
        fields,
        [("EQ", {1: 1.0})],
        project.design,
        report,
        extra=extra,
        record=CapacityDesign,
    )
    (label, alt), (record,) = out[0], records
    assert label == "EQ (EBF capacity)" and list(alt.values()) == [1.0]
    field = extra[next(iter(alt))]
    alpha = row.adjusted / row.v_e
    assert record.factor == pytest.approx(alpha) and record.brace_element_id == 4
    analysis = fields[1]
    for brace in (6, 7):
        assert field["N"][brace] == pytest.approx(alpha * analysis["N"][brace])
        assert field["M3"][brace] == pytest.approx(alpha * analysis["M3"][brace])
    for beam in (3, 5):  # outside the link: 0.88 α (F3.3 exception (a))
        assert field["M3"][beam] == pytest.approx(0.88 * alpha * analysis["M3"][beam])
    for column in (1, 2):  # one link above: its α on the axial force, moments as analysed
        assert field["N"][column] == pytest.approx(alpha * analysis["N"][column])
        assert field["M3"][column] == pytest.approx(analysis["M3"][column])
    assert field["V2"][4] == pytest.approx(analysis["V2"][4])


def test_steel_frame_check_designs_members_for_the_link_capacity() -> None:
    project = _frame(load=200.0)
    runner = OpenSeesRunner(project)
    results = {case.id: runner.run(case) for case in project.analyses}
    report = steel_frame_check(project, results, project.design)
    assert [c.brace_element_id for c in report.capacity_design] == [4]
    braces = [m for m in report.members if m.element_id in (6, 7)]
    assert braces and all(m.capacity_ratio > 0.0 for m in braces)
