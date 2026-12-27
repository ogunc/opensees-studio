"""Design → Slabs on a 2 × 2 bay flat plate on columns, against statics.

* The shear the interior column takes from the slab is its base reaction.
* The full-width strip of one bay carries ``q l2 l1² / 8`` between its
  mid-span sagging moment and the mean of its end hogging moments.
* The check gives bars, a punching ratio and a deflection for every strip.
"""

from __future__ import annotations

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    LinearTimeSeries,
    Node,
    PlainLoadPattern,
    Project,
    StaticCase,
)
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.settings_base import DesignLoadSet
from opensees_studio.core.design.slab_model import SlabColumnSpec, SlabDesign, SlabStripSpec
from opensees_studio.core.geometry.elements import ShellMITC4Element
from opensees_studio.core.loads import SurfaceLoad
from opensees_studio.core.sections import ElasticMembranePlateSection
from opensees_studio.core.units import UnitSystem
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.slab_design import check_slab, column_transfer
from opensees_studio.services.slab_strips import Strip, strip_moments

SPAN, H_COL, Q = 6.0, 3.0, -10.0e3  # m, m, N/m²
N = 12  # shells per span
STEP = SPAN / N
FIXED = (True,) * 6


def _plate() -> Project:
    project = Project(ndm=3, ndf=6)
    project.meta.units = UnitSystem.SI_M_N
    count = 2 * N + 1
    for j in range(count):
        for i in range(count):
            project.nodes.append(Node(id=j * count + i + 1, coords=(i * STEP, j * STEP, H_COL)))
    for j in range(2 * N):
        for i in range(2 * N):
            n1 = j * count + i + 1
            project.elements.append(
                ShellMITC4Element(
                    id=j * 2 * N + i + 1,
                    nodes=(n1, n1 + 1, n1 + count + 1, n1 + count),
                    section_id=1,
                )
            )
    shells = list(project.elements)
    column_id = 10_000
    for j in range(3):
        for i in range(3):
            top = (j * N) * count + i * N + 1
            base = 5_000 + j * 3 + i
            x, y = i * SPAN, j * SPAN
            project.nodes.append(Node(id=base, coords=(x, y, 0.0), restraint=FIXED))
            column_id += 1
            project.elements.append(
                ElasticBeamColumn(id=column_id, nodes=(base, top), section_id=2)
            )
    project.sections += [
        ElasticMembranePlateSection(id=1, E=25e9, nu=0.2, h=0.2),
        ElasticSection(id=2, E=25e9, A=0.16, Iz=2.13e-3, Iy=2.13e-3, G=10e9, J=3.6e-3),
    ]
    project.time_series.append(LinearTimeSeries(id=1))
    project.load_patterns.append(
        PlainLoadPattern(
            id=1,
            time_series_id=1,
            surface_loads=[SurfaceLoad(element_id=e.id, value=Q) for e in shells],
        )
    )
    project.analyses.append(StaticCase(id=1, name="U", pattern_ids=[1]))
    return project


@pytest.fixture(scope="module")
def solved(tmp_path_factory: pytest.TempPathFactory) -> tuple[Project, dict[int, object]]:
    project = _plate()
    results = OpenSeesRunner(project).run(
        project.analyses[0], results_dir=tmp_path_factory.mktemp("slab")
    )
    return project, {1: results}


def test_the_interior_column_takes_its_reaction(solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    centre = (N * (2 * N + 1)) + N + 1
    transfer = column_transfer(project, results[1], centre)
    reaction = float(results[1].node_reaction[5_004][-1][2])
    assert abs(transfer[2]) == pytest.approx(abs(reaction), rel=1e-9)
    assert abs(transfer[3]) < 1e-6 * abs(reaction) and abs(transfer[4]) < 1e-6 * abs(reaction)


def test_a_full_width_bay_strip_meets_statics(solved) -> None:  # type: ignore[no-untyped-def]
    """Between two cuts at a from either end, M(L/2) - mean(M(a), M(L - a)) = q b (L/2 - a)² / 2."""
    project, results = solved
    # The whole width of the plate (free long sides): 12 m.
    strip = Strip("A", (0.0, SPAN), (SPAN, SPAN), SPAN, SPAN, H_COL)
    moments = strip_moments(project, results[1], strip, stations=N + 1)
    by_station = {round(s / STEP): m for s, m in moments}
    middle = by_station[N // 2]
    ends = (by_station[1] + by_station[N - 1]) / 2.0
    statics = -Q * 2.0 * SPAN * (SPAN / 2.0 - STEP) ** 2 / 2.0
    assert middle - ends == pytest.approx(statics, rel=0.02)


def test_the_slab_check(solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    design = SlabDesign(
        elevation=H_COL,
        thickness=0.2,
        cover=0.03,
        bar_diameter=0.012,
        fc=28e6,
        fy=420e6,
        strips=[
            SlabStripSpec(name="CS", start=(0.0, SPAN), end=(SPAN, SPAN), width_left=1.5, width_right=1.5),
            SlabStripSpec(
                name="MS", start=(0.0, 1.5 * SPAN), end=(SPAN, 1.5 * SPAN), width_left=1.5,
                width_right=1.5, kind="middle",
            ),
        ],
        columns=[SlabColumnSpec(node_id=N * (2 * N + 1) + N + 1, c_x=0.4, c_y=0.4)],
        strength_sets=[DesignLoadSet(source="case", ref_id=1)],
        service_set=DesignLoadSet(source="case", ref_id=1),
    )  # fmt: skip
    report = check_slab(project, results, design)
    faces = {(r.strip, r.face): r for r in report.strips}
    assert faces["CS", "Top"].mu < 0.0 < faces["CS", "Bottom"].mu
    # The column strip takes more hogging than the middle strip.
    assert abs(faces["CS", "Top"].mu) > abs(faces["MS", "Top"].mu)
    assert all(r.steel.bars >= 1 for r in report.strips)
    (punch,) = report.punching
    assert punch.vu > 0.0 and 0.0 < punch.ratio < 5.0
    assert {r.strip for r in report.deflections} == {"CS", "MS"}
    assert all(r.deflection.ie <= r.deflection.ig for r in report.deflections)
    assert report.notes == []
    # The report lists the strips, the columns and the deflection beside its limit.
    from opensees_studio.services.report_i18n import _phrase
    from opensees_studio.services.report_slabs import slabs_section

    project.design = DesignSettings(slabs=[design])
    html = slabs_section(project, results, lambda h, rows: f"{h}{rows}")
    assert "Deflection (ACI 318-19 24.2)" in html and "'CS'" in html
    assert _phrase("Slabs — ACI 318-19") == "Losas — ACI 318-19"


def test_the_layout_follows_the_column_grid(solved) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.services.slab_layout import auto_layout

    project, _results = solved
    strips, columns = auto_layout(project, H_COL, 0.4)
    names = {s.name: s for s in strips}
    assert len(columns) == 9
    assert sorted(c.position for c in columns).count("corner") == 4
    assert {c.position for c in columns if c.node_id == N * (2 * N + 1) + N + 1} == {"interior"}
    # Column strips: 1.5 m each side of an inner line, one side only at an edge.
    inner = names["CS X 2"]
    assert (inner.width_left, inner.width_right) == (1.5, 1.5)
    edge = names["CS X 1"]
    assert (edge.width_left, edge.width_right) == (1.5, 0.0)
    middle = names["MS X 1"]
    assert middle.start == (0.0, 3.0) and middle.width_left == middle.width_right == 1.5
    assert len(strips) == 2 * (3 + 2)
