"""An axial force is shown tension positive everywhere (the owner's ruling, slice 26).

Two bars in a line, the joint between them pushed along the line: the bar behind
the load is pulled and the one ahead of it pushed, each by half the load. Built as
a truss, an elastic frame and a fibre frame, in 2D and in 3D, every place that shows
or exports an axial force must give the pulled bar +P/2 and the pushed one -P/2: the
force diagram, the curve and the point reads behind the member diagram window, the
Results table and its CSV export, the envelope of a combination, the influence line
and the diagram's legend.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import ClassVar

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    ForceBeamColumn,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    StaticCase,
)
from opensees_studio.core.combinations import CombinationTerm, LoadCombination
from opensees_studio.core.geometry.elements import TrussElement
from opensees_studio.core.materials import ElasticUniaxial
from opensees_studio.core.sections import FiberSection, RectangularPatch
from opensees_studio.services.combination import combine_results
from opensees_studio.services.element_forces import (
    ForceComponent,
    element_force_at,
    element_force_curve,
    extract_diagram_data,
)
from opensees_studio.services.influence import influence_line
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.result_tables import combination_tables, static_tables, write_csv

P, L, E, A = 100.0, 2.0, 2e8, 1e-3
PULLED, PUSHED = 1, 2
KINDS = ("truss", "elastic", "fibre")


def _project(kind: str, ndm: int) -> Project:
    ndf = (2 if ndm == 2 else 3) if kind == "truss" else (3 if ndm == 2 else 6)
    held = (False, True, True, True, True, True)  # the middle joint moves along X only
    if kind != "truss" and ndm == 3:
        held = (False, True, True, True, True, True)
    nodes = [
        Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True,) * 6),
        Node(id=2, coords=(L, 0.0, 0.0), restraint=held),
        Node(id=3, coords=(2 * L, 0.0, 0.0), restraint=(True,) * 6),
    ]
    materials: list = []
    sections: list = []
    if kind == "truss":
        materials = [ElasticUniaxial(id=1, E=E)]
        elements: list = [
            TrussElement(id=PULLED, nodes=(1, 2), area=A, material_id=1),
            TrussElement(id=PUSHED, nodes=(2, 3), area=A, material_id=1),
        ]
    elif kind == "elastic":
        sections = [ElasticSection(id=1, E=E, A=A, Iz=1e-6, Iy=1e-6, G=8e7, J=1e-6)]
        elements = [
            ElasticBeamColumn(id=PULLED, nodes=(1, 2), section_id=1),
            ElasticBeamColumn(id=PUSHED, nodes=(2, 3), section_id=1),
        ]
    else:
        materials = [ElasticUniaxial(id=1, E=E)]
        patch = RectangularPatch(
            material_id=1, n_fib_y=4, n_fib_z=2, y_i=-0.025, z_i=-0.01, y_j=0.025, z_j=0.01
        )
        sections = [FiberSection(id=1, patches=[patch], GJ=1e3)]
        elements = [
            ForceBeamColumn(id=PULLED, nodes=(1, 2), section_id=1),
            ForceBeamColumn(id=PUSHED, nodes=(2, 3), section_id=1),
        ]
    case = StaticCase(id=1, name="push", pattern_ids=[1])
    return Project(
        ndm=ndm,
        ndf=ndf,
        nodes=nodes,
        materials=materials,
        sections=sections,
        elements=elements,
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=2, forces=(P, 0, 0, 0, 0, 0))],
            )
        ],
        analyses=[case],
        combinations=[
            LoadCombination(
                id=1,
                name="env",
                combination_type="Envelope",
                terms=[
                    CombinationTerm(ref_id=1, factor=1.0),
                    CombinationTerm(ref_id=1, factor=-0.5),
                ],
            )
        ],
    )


EXPECTED = {PULLED: P / 2, PUSHED: -P / 2}


@pytest.fixture(params=[(k, n) for k in KINDS for n in (2, 3)], ids=lambda p: f"{p[0]}-{p[1]}D")
def solved(request):  # type: ignore[no-untyped-def]
    kind, ndm = request.param
    project = _project(kind, ndm)
    return project, OpenSeesRunner(project).run(project.analyses[0])


def test_the_force_diagram_and_its_reads(solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    data = extract_diagram_data(project, results, ForceComponent.N)
    for k, eid in enumerate(data.element_ids):
        expected = EXPECTED[int(eid)]
        assert data.values_i[k] == pytest.approx(expected, rel=1e-6)
        assert data.values_j[k] == pytest.approx(expected, rel=1e-6)
    for eid, expected in EXPECTED.items():
        curve = element_force_curve(project, results, eid, ForceComponent.N)
        assert curve is not None
        assert np.allclose(curve[1], expected, rtol=1e-6)
        at = element_force_at(project, results, eid, ForceComponent.N, [0.0, 0.5, 1.0])
        if at is not None:  # frames only
            assert np.allclose(at, expected, rtol=1e-6)


def _axial_rows(table) -> dict[tuple[int, str], float]:  # type: ignore[no-untyped-def]
    return {
        (int(row[0]), str(row[2])): row[4] for row in table.rows if str(row[2]).startswith("N ")
    }


def test_the_results_table_and_its_csv_export(solved, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    table = static_tables(results, project)[2]
    rows = _axial_rows(table)
    for eid, expected in EXPECTED.items():
        assert rows[(eid, "N i")] == pytest.approx(expected, rel=1e-6)
        assert rows[(eid, "N j")] == pytest.approx(expected, rel=1e-6)
    path = write_csv(table, tmp_path / "forces.csv")
    with path.open(encoding="utf-8") as fh:
        exported = {
            (int(r["Element"]), r["Component"]): float(r["Value"])
            for r in csv.DictReader(fh)
            if r["Component"].startswith("N ")
        }
    assert exported == pytest.approx(rows)


def test_an_envelopes_maximum_is_the_largest_tension(solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    combined = combine_results(project, 1, {1: results})
    upper = extract_diagram_data(project, combined.max, ForceComponent.N)
    lower = extract_diagram_data(project, combined.min, ForceComponent.N)
    for data, pick in ((upper, max), (lower, min)):
        for k, eid in enumerate(data.element_ids):
            expected = pick(EXPECTED[int(eid)], -0.5 * EXPECTED[int(eid)])
            assert data.values_i[k] == pytest.approx(expected, rel=1e-6)
    table = dict(combination_tables(combined, project))["Element forces"]
    for row in table.rows:
        if str(row[2]).startswith("N "):
            expected = EXPECTED[int(row[0])]
            assert row[4] == pytest.approx(max(expected, -0.5 * expected), rel=1e-6)
            assert row[5] == pytest.approx(min(expected, -0.5 * expected), rel=1e-6)


def test_the_influence_line_reads_the_same_sign(solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved

    class Stops:  # an influence line case's results: one stop, a unit load
        load = 1.0
        element_forces: ClassVar[dict] = {
            eid: np.atleast_2d(f)[-1:] for eid, f in results.element_forces.items()
        }

    if project.elements[0].type == "Truss":
        pytest.skip("an influence line reads frame members")
    for eid, expected in EXPECTED.items():
        for end in ("i", "j"):
            line = influence_line(project, Stops(), "force", eid, "N", end=end)  # type: ignore[arg-type]
            assert line[0] == pytest.approx(expected, rel=1e-6)


def test_the_diagram_legend_states_the_convention() -> None:
    pytest.importorskip("pyvista")
    from opensees_studio.views.canvas3d.diagram_renderer import _legend_title

    assert _legend_title("N", "kN") == "N [kN], tension +"
    assert _legend_title("M3", "kN·m") == "M3 [kN·m]"
