"""Design → Mat Foundations over real runs: statics, a stiff mat by hand, one-sided soil."""

from __future__ import annotations

import html

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import (
    AreaSpring,
    ElasticBeamColumn,
    ElasticMembranePlateSection,
    ElasticSection,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ShellMITC4Element,
    StaticCase,
)
from opensees_studio.core.design.settings import DesignLoadSet, DesignSettings
from opensees_studio.services import mat_design
from opensees_studio.services.mat_strips import StripCuts, mat_shells
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.report_i18n import translate_html
from opensees_studio.services.report_mats import mats_section
from opensees_studio.services.slab_strips import Strip, strip_moments

PLANE = (True, True, False, False, False, True)


def mat_model(  # type: ignore[no-untyped-def]
    loads: dict[tuple[int, int], tuple[float, float]],
    *,
    n=(16, 12),
    size=0.5,
    h=0.7,
    e=2.5e10,
    k=2e7,
    behaviour="both",
    columns=False,
    **case,
) -> Project:
    """A mat of ``n`` shells; ``loads`` puts (force down, moment about Y) on grid joints.

    ``columns`` stands a column 3 m tall on each loaded joint and loads its top.
    """
    nx, ny = n
    ids = {(i, j): 1 + i + j * (nx + 1) for j in range(ny + 1) for i in range(nx + 1)}
    nodes = [
        Node(id=nid, coords=(i * size, j * size, 0.0), restraint=PLANE)
        for (i, j), nid in ids.items()
    ]
    shells = [
        ShellMITC4Element(
            id=1000 + i + j * nx,
            nodes=(ids[i, j], ids[i + 1, j], ids[i + 1, j + 1], ids[i, j + 1]),
            section_id=1,
        )
        for j in range(ny)
        for i in range(nx)
    ]
    sections = [ElasticMembranePlateSection(id=1, E=e, nu=0.2, h=h)]
    bars, where = [], dict(ids)
    if columns:
        sections.append(ElasticSection(id=2, E=e, A=0.16, Iz=2e-3, Iy=2e-3, G=1e10, J=3e-3))  # type: ignore[arg-type]
        for m, (i, j) in enumerate(loads):
            nodes.append(Node(id=5000 + m, coords=(i * size, j * size, 3.0)))
            bars.append(ElasticBeamColumn(id=5000 + m, nodes=(ids[i, j], 5000 + m), section_id=2))
            where[i, j] = 5000 + m
    return Project(
        nodes=nodes,
        sections=sections,
        elements=[*shells, *bars],
        area_springs=[
            AreaSpring(element_id=s.id, stiffness=k, direction="Z", behaviour=behaviour)
            for s in shells
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="P",
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(node_id=where[at], forces=(0.0, 0.0, -p, 0.0, m, 0.0))
                    for at, (p, m) in loads.items()
                ],
            )
        ],
        analyses=[StaticCase(id=1, name="P", pattern_ids=[1], **case)],
    )


SETS = [DesignLoadSet(source="case", ref_id=1)]
SETTINGS = DesignSettings(footing_service_sets=SETS, footing_strength_sets=SETS)
GRID = {(i, j): (8e5 + 1e5 * i, 5e4) for i in (2, 8, 14) for j in (2, 10)}


def _run(project: Project):  # type: ignore[no-untyped-def]
    return {1: OpenSeesRunner(project).run(project.analyses[0])}


def test_every_cut_across_the_mat_is_in_equilibrium() -> None:
    project = mat_model(GRID)
    results = _run(project)
    whole = Strip("all", (0.0, 3.0), (8.0, 3.0), 3.0, 3.0, 0.0)
    shells = mat_shells(project, 0.0)
    # At the middle of a row of shells: a shell carries its mean resultants.
    at = [0.75, 2.25, 4.75, 6.25]
    cuts = StripCuts(project, shells, whole, at)
    assert cuts.net_width == pytest.approx([6.0] * 4)
    moments, shears = cuts.forces(results[1])
    soil = mat_design._soil(project, shells)
    assert soil is not None
    up = soil.pressure(results, {1: 1.0}) * soil.area
    for s, moment, shear in zip(at, moments, shears, strict=True):
        before = soil.xy[:, 0] < s
        loads = [(i * 0.5, p, m) for (i, _j), (p, m) in GRID.items() if i * 0.5 < s]
        v = up[before].sum() - sum(p for _x, p, _m in loads)
        m = (up[before] * (s - soil.xy[before, 0])).sum()
        m += sum(my - p * (s - x) for x, p, my in loads)
        assert shear == pytest.approx(v, rel=1e-6)
        assert moment == pytest.approx(m, rel=1e-6)
    # The cuts of Design → Slabs give the same moments.
    slab = strip_moments(project, results[1], whole, stations=5)[1:4]
    assert StripCuts(project, shells, whole, [2.0, 4.0, 6.0]).forces(results[1])[
        0
    ] == pytest.approx([m for _s, m in slab])


def test_the_layout_covers_the_mat_from_edge_to_edge() -> None:
    project = mat_model(GRID)
    strips, columns = mat_design.mat_layout(project, 0.0, 0.4)
    assert len(columns) == 6
    for letter, width in (("X", 6.0), ("Y", 8.0)):
        own = [s for s in strips if s.name[3] == letter]
        assert sum(s.width_left + s.width_right for s in own) == pytest.approx(width)
    first = strips[0]
    assert (first.start, first.end) == ((0.0, 1.0), (8.0, 1.0))
    assert first.width_right == pytest.approx(1.0)  # out to the edge
    assert first.width_left == pytest.approx(0.75)  # a quarter of the 3 m span


def test_a_mat_loaded_through_columns_and_on_its_joints_gives_the_same() -> None:
    direct, through = mat_model(GRID), mat_model(GRID, columns=True)
    reports = []
    for project in (direct, through):
        design = mat_design.default_mat(project)
        reports.append(mat_design.check_mat(project, _run(project), SETTINGS, design))
    a, b = reports
    assert [r.column_load for r in a.punching] == pytest.approx([r.column_load for r in b.punching])
    assert [r.ratio for r in a.punching] == pytest.approx([r.ratio for r in b.punching], rel=1e-6)
    assert a.soil[0].reaction == pytest.approx(sum(p for p, _m in GRID.values()))
    assert a.worst == pytest.approx(b.worst, rel=1e-6)


def test_the_needed_thickness_passes_and_one_step_less_does_not() -> None:
    project = mat_model(GRID)
    results = _run(project)
    design = mat_design.default_mat(project)
    h = mat_design.needed_thickness(project, results, SETTINGS, design)
    assert h is not None

    def concrete(thickness: float) -> float:
        trial = design.model_copy(update={"thickness": thickness})
        return mat_design.check_mat(project, results, SETTINGS, trial).concrete

    assert concrete(h) <= 1.0 < concrete(h - 0.05)
    assert mat_design.needed_thickness(project, {}, SETTINGS, design) is None


def test_linear_springs_that_pull_are_pointed_out_and_one_sided_ones_let_go() -> None:
    loads = {(1, 6): (5e5, 0.0), (8, 6): (1e5, 0.0)}
    linear = mat_model(loads, h=1.0)
    design = mat_design.default_mat(linear)
    pulled = mat_design.check_mat(linear, _run(linear), SETTINGS, design)
    assert pulled.soil[0].q_min < 0.0 and pulled.soil[0].contact < 1.0
    assert mat_design.UPLIFT in pulled.notes
    lifted = mat_model(loads, h=1.0, behaviour="compression", algorithm="Newton")
    report = mat_design.check_mat(lifted, _run(lifted), SETTINGS, design)
    assert report.soil[0].q_min == 0.0 and report.soil[0].contact < 1.0
    assert report.soil[0].reaction == pytest.approx(6e5, rel=1e-6)
    assert report.soil[0].q_max > pulled.soil[0].q_max
    assert mat_design.UPLIFT not in report.notes


def test_what_the_check_says_when_the_model_does_not_fit() -> None:
    project = mat_model(GRID)
    results = _run(project)
    design = mat_design.default_mat(project).model_copy(update={"thickness": 1.0})
    report = mat_design.check_mat(project, results, SETTINGS, design)
    assert any("thick" in n for n in report.notes)
    nowhere = design.model_copy(update={"elevation": 9.0})
    assert "No flat shells" in mat_design.check_mat(project, results, SETTINGS, nowhere).notes[0]
    assert mat_design.check_mat(project, {}, SETTINGS, design).worst == 0.0


def test_the_report_section_in_both_languages() -> None:
    project = mat_model(GRID)
    settings = SETTINGS.model_copy(update={"mats": [mat_design.default_mat(project)]})

    def table(headers, rows) -> str:  # type: ignore[no-untyped-def]
        return "".join(f"<td>{html.escape(str(v))}</td>" for r in [headers, *rows] for v in r)

    page = mats_section(project, _run(project), settings, table)
    assert "Mat foundations" in page and "Settlement [m]" in page
    spanish = translate_html(page, "es")
    assert "Losas de fundación" in spanish and "Asentamiento [m]" in spanish
    for word in ("Bottom", "Station", "Two-way", "Strip", "In contact"):
        assert word not in spanish, word
