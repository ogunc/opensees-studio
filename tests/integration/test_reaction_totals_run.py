"""Reaction totals of a real run balance the loads, and the workbook of the run opens."""

from __future__ import annotations

import zipfile
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    StaticCase,
)
from opensees_studio.core.combinations import CombinationTerm, LoadCombination
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.reaction_totals import reaction_totals
from opensees_studio.services.results_workbook import evaluate_combinations, workbook_sheets
from opensees_studio.services.workbook import write_workbook

FIXED = (True,) * 6
LOADS = {
    1: {11: (0.0, 0.0, -40e3, 0, 0, 0), 13: (0.0, 0.0, -60e3, 0, 0, 0)},
    2: {12: (15e3, 5e3, 0.0, 0, 0, 2e3)},
}


def _portal() -> Project:
    plan = ((0.0, 0.0), (6.0, 0.0), (6.0, 4.0), (0.0, 4.0))
    nodes = [Node(id=k + 1, coords=(x, y, 0.0), restraint=FIXED) for k, (x, y) in enumerate(plan)]
    nodes += [Node(id=k + 11, coords=(x, y, 3.0)) for k, (x, y) in enumerate(plan)]
    elements = [ElasticBeamColumn(id=k + 1, nodes=(k + 1, k + 11), section_id=1) for k in range(4)]
    elements += [
        ElasticBeamColumn(id=k + 11, nodes=(k + 11, (k + 1) % 4 + 11), section_id=1)
        for k in range(4)
    ]
    return Project(
        ndm=3,
        ndf=6,
        nodes=nodes,
        sections=[ElasticSection(id=1, E=3e10, A=0.09, Iz=6.75e-4, Iy=6.75e-4, G=1.2e10, J=1e-3)],
        elements=elements,
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=pid,
                name=name,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=n, forces=f) for n, f in LOADS[pid].items()],
            )
            for pid, name in ((1, "DEAD"), (2, "WIND"))
        ],
        analyses=[
            StaticCase(id=1, name="DEAD", pattern_ids=[1]),
            StaticCase(id=2, name="WIND", pattern_ids=[2]),
        ],
        combinations=[
            LoadCombination(
                id=1,
                name="ENV",
                combination_type="Envelope",
                terms=[CombinationTerm(ref_id=1), CombinationTerm(ref_id=2, factor=-1.0)],
            )
        ],
    )


def _load_resultant(project: Project, pattern_id: int) -> np.ndarray:
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    total = np.zeros(6)
    for node_id, forces in LOADS[pattern_id].items():
        f = np.asarray(forces, dtype=float)
        total[:3] += f[:3]
        total[3:] += np.cross(coords[node_id], f[:3]) + f[3:]
    return total


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> tuple[Project, dict[int, object]]:
    project = _portal()
    results = {
        case.id: OpenSeesRunner(project).run(case, results_dir=tmp_path_factory.mktemp("r"))
        for case in project.analyses
    }
    return project, results


def test_the_totals_of_each_case_balance_its_loads(run) -> None:  # type: ignore[no-untyped-def]
    project, results = run
    totals = reaction_totals(project, results)
    by_name = {(r.name, r.bound): np.array(r.values) for r in totals.rows}
    for pid, name in ((1, "DEAD"), (2, "WIND")):
        np.testing.assert_allclose(
            by_name[(name, "")], -_load_resultant(project, pid), rtol=1e-8, atol=1e-6
        )
    # The envelope of DEAD and -WIND: Fx is +15 kN from -WIND at most, 0 from DEAD at least.
    assert by_name[("ENV", "Max")][0] == pytest.approx(15e3)
    assert by_name[("ENV", "Min")][0] == pytest.approx(0.0, abs=1e-6)


def test_the_workbook_of_the_run_has_every_sheet(run, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    project, results = run
    combinations, left_out = evaluate_combinations(project, results)
    assert left_out == []
    sheets = workbook_sheets(project, results, combinations)
    assert [s.name for s in sheets] == [
        "Information",
        "Reaction totals",
        "Displacements",
        "Reactions",
        "Element forces",
        "Quantities",
        "By material",
    ]
    reactions = next(s.table for s in sheets if s.name == "Reactions")
    assert {row[1] for row in reactions.rows} == {1, 2, 3, 4}
    assert {row[0] for row in reactions.rows} == {"DEAD", "WIND", "ENV"}
    for suffix in ("xlsx", "ods"):
        path = write_workbook(sheets, tmp_path / f"results.{suffix}")
        with zipfile.ZipFile(path) as package:
            assert package.testzip() is None
