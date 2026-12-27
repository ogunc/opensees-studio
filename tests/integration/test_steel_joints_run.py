"""Flange plates, gussets and HSS joints over OpenSees results, against statics.

Small frames whose member forces are known by hand: a cantilever beam on a column (the
moment, the shear and the axial force of a flange-plated connection), a braced corner (the
uniform force method), a chevron on a beam and a gapped K-joint of a HSS truss.
"""

from __future__ import annotations

import math
from typing import Any

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import (
    ElasticBeamColumn,
    LinearTimeSeries,
    LoadCombination,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    StaticCase,
    UnitSystem,
)
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.combinations import CombinationTerm
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.geometry.frame_options import EndRelease, FrameReleases
from opensees_studio.services.calc_memory import build_member_memory
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.persistence import load_project, save_project
from opensees_studio.services.report import build_report
from opensees_studio.services.report_i18n import translate_html
from opensees_studio.services.steel_design import shape_name, steel_frame_check
from opensees_studio.services.steel_joints_check import SteelJointsReport, steel_joints_check
from opensees_studio.services.steel_joints_defaults import (
    propose_flange_plates,
    propose_gusset,
    propose_hss,
)

KIP_IN = UnitSystem.US_IN_KIP
FIXED = (True,) * 6
MM = 25.4  # per inch
NEWTON = 4448.2216  # per kip


def _model(
    points: list[tuple[float, float]],
    members: list[tuple[int, int, str]],
    fixed: dict[int, tuple[bool, ...]],
    loads: dict[int, tuple[float, float]],
    pinned: tuple[int, ...] = (),
    units: UnitSystem = KIP_IN,
) -> Project:
    """A frame in the X-Z plane, in 3D, its joints held against leaving the plane."""
    stress = 1.0 if units is KIP_IN else NEWTON / MM**2
    names = list(dict.fromkeys(name for _i, _j, name in members))
    sections = [
        shape_to_elastic_section(
            get_shape(shape_name(name)),
            elastic_modulus=29000.0 * stress,
            shear_modulus=11200.0 * stress,
            units=units,
            ndm=3,
        ).model_copy(update={"id": k, "name": name, "material_id": None})
        for k, name in enumerate(names, start=1)
    ]
    both = EndRelease(released=("M2", "M3"))
    return Project(
        meta=ProjectMeta(units=units),
        nodes=[
            Node(
                id=k,
                coords=(x, 0.0, z),
                restraint=fixed.get(k, (False, True, False, True, False, True)),
            )
            for k, (x, z) in enumerate(points, start=1)
        ],
        sections=sections,
        elements=[
            ElasticBeamColumn(
                id=k,
                nodes=(i, j),
                section_id=names.index(name) + 1,
                releases=FrameReleases(i=both, j=both) if k in pinned else FrameReleases(),
            )
            for k, (i, j, name) in enumerate(members, start=1)
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="LIVE",
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(node_id=n, forces=(fx, 0.0, fz, 0.0, 0.0, 0.0))
                    for n, (fx, fz) in loads.items()
                ],
            )
        ],
        analyses=[StaticCase(id=1, name="LIVE", pattern_ids=[1])],
        combinations=[
            LoadCombination(id=1, name="1.6L", terms=[CombinationTerm(ref_id=1, factor=1.6)])
        ],
    )


def _solve(project: Project, *joints: Any) -> tuple[SteelJointsReport, dict[int, Any]]:
    project.design = DesignSettings(steel_joints=list(joints))
    results = {1: OpenSeesRunner(project).run(project.analyses[0])}
    return steel_joints_check(project, results), results


def _demand(report: SteelJointsReport, name: str, row: int = 0) -> float:
    return next(c.check.demand for c in report.rows[row].checks if c.check.name == name)


def _cantilever() -> Project:
    """A W18X50 arm of 60 in on a W14X99 column fixed at both ends."""
    return _model(
        [(0.0, 0.0), (0.0, 120.0), (0.0, 240.0), (60.0, 120.0)],
        [(1, 2, "W14X99"), (2, 3, "W14X99"), (2, 4, "W18X50")],
        {1: FIXED, 3: FIXED},
        {4: (6.0, -20.0)},
    )


def test_flange_plates_take_the_end_forces_of_the_beam() -> None:
    project = _cantilever()
    report, results = _solve(project, propose_flange_plates(project, 3, 1))
    (row,) = report.rows
    assert row.status in ("OK", "NG") and row.members == "B3 / B1"
    m, v, n = 1.6 * 20.0 * 60.0, 1.6 * 20.0, 1.6 * 6.0
    assert _demand(report, "Web plate: shear yielding") == pytest.approx(v, rel=1e-6)
    d = 18.0
    assert _demand(report, "Top plate: bolts, bearing and tearout") == pytest.approx(
        m / d + n / 2.0, rel=1e-6
    )
    plate = row.joint.top_thickness
    # The column takes the beam's whole moment through its panel zone.
    assert _demand(report, "Column: panel zone shear") == pytest.approx(m / (d + plate), rel=1e-6)
    assert {c.load_set for c in row.checks} == {"Combination 1.6L"}
    assert "Column: web compression buckling" not in {c.check.name for c in row.checks}

    page = translate_html(build_report(project, results), "es")
    assert "Placas de ala, gussets y nudos HSS" in page
    assert "Placa superior: pernos, aplastamiento y desgarro" in page


def test_beams_of_both_sides_balance_in_the_panel_zone() -> None:
    project = _model(
        [(0.0, 0.0), (0.0, 120.0), (0.0, 240.0), (60.0, 120.0), (-60.0, 120.0)],
        [(1, 2, "W14X99"), (2, 3, "W14X99"), (2, 4, "W18X50"), (5, 2, "W18X50")],
        {1: FIXED, 3: FIXED},
        {4: (0.0, -20.0), 5: (0.0, -20.0)},
    )
    report, _results = _solve(project, propose_flange_plates(project, 3, 1))
    assert _demand(report, "Column: panel zone shear") == pytest.approx(0.0, abs=1e-6)
    # The two compression flanges squeeze the web between them.
    assert _demand(report, "Column: web compression buckling") > 0.0


def _braced_corner() -> Project:
    """A brace from the column's foot region to a beam-column joint, all pinned."""
    return _model(
        [(0.0, 0.0), (0.0, 144.0), (180.0, 144.0), (180.0, 0.0)],
        [
            (1, 2, "W14X90"),
            (4, 3, "W14X90"),
            (2, 3, "W21X83"),
            (4, 2, "HSS6X6X3/8"),
        ],
        {1: (True, True, True, True, False, True), 4: (True, True, True, True, False, True)},
        {2: (-50.0, 0.0)},
        pinned=(3, 4),
    )


def test_a_corner_gusset_shares_the_brace_force() -> None:
    project = _braced_corner()
    joint = propose_gusset(project, 4, "j")
    assert joint.support == "corner" and (joint.beam_element_id, joint.column_element_id) == (3, 1)
    report, _results = _solve(project, joint)
    (row,) = report.rows
    assert row.status in ("OK", "NG"), row.notes
    # The two columns are pinned at the foot: the brace takes the whole 80 kips.
    p = 80.0 * math.hypot(180.0, 144.0) / 180.0
    assert _demand(report, "B4: weld to the gusset") == pytest.approx(p, rel=1e-3)
    # Uniform force method: shears and normals of the two edges add up to P's components.
    horizontal = _demand(report, "Beam: gusset shear yielding")
    vertical = _demand(report, "Column: gusset shear yielding")
    assert 0.0 < horizontal < 80.0 and 0.0 < vertical < 64.0


def test_a_chevron_gusset_adds_the_two_braces() -> None:
    project = _model(
        [(0.0, 0.0), (240.0, 0.0), (0.0, 120.0), (120.0, 120.0), (240.0, 120.0)],
        [
            (1, 3, "W14X90"),
            (2, 5, "W14X90"),
            (3, 4, "W18X50"),
            (4, 5, "W18X50"),
            (1, 4, "HSS5X5X3/8"),
            (2, 4, "HSS5X5X3/8"),
        ],
        {1: FIXED, 2: FIXED},
        {4: (40.0, 0.0)},
        pinned=(5, 6),
    )
    joint = propose_gusset(project, 5, "j")
    assert joint.support == "single" and joint.second_brace_element_id == 6
    report, _results = _solve(project, joint)
    (row,) = report.rows
    assert row.status in ("OK", "NG"), row.notes
    p1 = _demand(report, "B5: weld to the gusset")
    p2 = _demand(report, "B6: weld to the gusset")
    shear = _demand(report, "Support: gusset shear yielding")
    # One brace pulls and the other pushes: their components along the beam add up.
    assert shear == pytest.approx((p1 + p2) * math.cos(math.pi / 4), rel=1e-6)


def _hss_truss() -> Project:
    """A Warren truss of square HSS, 8 ft panels and 4 ft deep, loaded at the top joints."""
    return _model(
        [
            (0.0, 0.0),
            (96.0, 0.0),
            (192.0, 0.0),
            (288.0, 0.0),
            (48.0, 48.0),
            (144.0, 48.0),
            (240.0, 48.0),
        ],
        [
            (1, 2, "HSS8X8X1/2"),
            (2, 3, "HSS8X8X1/2"),
            (3, 4, "HSS8X8X1/2"),
            (5, 6, "HSS8X8X1/2"),
            (6, 7, "HSS8X8X1/2"),
            (1, 5, "HSS4X4X1/4"),
            (5, 2, "HSS4X4X1/4"),
            (2, 6, "HSS4X4X1/4"),
            (6, 3, "HSS4X4X1/4"),
            (3, 7, "HSS4X4X1/4"),
            (7, 4, "HSS4X4X1/4"),
        ],
        {1: (True, True, True, True, False, True), 4: (False, True, True, True, False, True)},
        {5: (0.0, -10.0), 6: (0.0, -10.0), 7: (0.0, -10.0)},
        pinned=(6, 7, 8, 9, 10, 11),
    )


def test_a_k_joint_of_a_hss_truss() -> None:
    project = _hss_truss()
    joint = propose_hss(project, 2)
    assert joint.chord_element_id in (1, 2)
    report, results = _solve(project, joint)
    (row,) = report.rows
    assert row.status in ("OK", "NG"), row.notes
    names = {c.check.name for c in row.checks}
    # No load at the bottom joint: the two diagonals balance, a pure K-connection.
    assert "B7: chord wall plastification (K)" in names
    assert not any("sum of ratios" in name for name in names)
    first = _demand(report, "B7: chord wall plastification (K)")
    second = _demand(report, "B8: chord wall plastification (K)")
    assert first == pytest.approx(second, rel=0.05)

    # The loaded top joint in the middle: the diagonals push alike, in shear of the chord.
    top, _ = _solve(project, propose_hss(project, 6))
    assert any("(T, Y)" in c.check.name for c in top.rows[0].checks)

    frame = steel_frame_check(project, results, project.design)
    assert frame.steel_joints is not None
    memory = build_member_memory(project, frame, language="es")
    assert "Placas de ala, gussets y nudos HSS" in memory


def test_a_joint_the_model_cannot_check_says_why() -> None:
    project = _cantilever()
    joint = propose_flange_plates(project, 3, 1).model_copy(update={"column_element_id": 99})
    report, _results = _solve(project, joint)
    assert report.rows[0].status == "Not checked"
    assert report.rows[0].notes == ["A member of the joint is no longer in the model."]


def _in_metric(project: Project) -> Project:
    """The same frame in N and mm."""
    metric = _model(
        [(n.coords[0] * MM, n.coords[2] * MM) for n in project.nodes],
        [
            (e.nodes[0], e.nodes[1], str(project.sections[e.section_id - 1].name))
            for e in project.elements
        ],
        {n.id: n.restraint for n in project.nodes},
        {
            load.node_id: (load.forces[0] * NEWTON, load.forces[2] * NEWTON)
            for load in project.load_patterns[0].nodal_loads
        },
        tuple(e.id for e in project.elements if e.releases.i.released),
        units=UnitSystem.SI_MM_N,
    )
    return metric


@pytest.mark.parametrize(
    ("frame", "propose"),
    [
        (_cantilever, lambda p: propose_flange_plates(p, 3, 1)),
        (_braced_corner, lambda p: propose_gusset(p, 4, "j")),
        (_hss_truss, lambda p: propose_hss(p, 2)),
    ],
    ids=["flange plates", "gusset", "hss"],
)
def test_the_ratios_do_not_depend_on_the_units(frame: Any, propose: Any) -> None:
    imperial, metric = frame(), _in_metric(frame())
    a, _ = _solve(imperial, propose(imperial))
    b, _ = _solve(metric, propose(metric))
    ours = {c.check.name: c.check.ratio for c in a.rows[0].checks}
    theirs = {c.check.name: c.check.ratio for c in b.rows[0].checks}
    assert ours and theirs == pytest.approx(ours, rel=2e-3)


def test_the_joints_survive_a_save_and_leave_other_files_alone(tmp_path: Any) -> None:
    project = _cantilever()
    project.design = DesignSettings()
    assert "steel_joints" not in project.model_dump_json()
    joint = propose_flange_plates(project, 3, 1)
    project.design = DesignSettings(steel_joints=[joint])
    save_project(project, tmp_path / "joints.osmodel")
    loaded = load_project(tmp_path / "joints.osmodel")
    assert loaded.design is not None and loaded.design.steel_joints == [joint]
