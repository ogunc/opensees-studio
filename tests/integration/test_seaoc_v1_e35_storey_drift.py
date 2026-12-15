"""SEAOC 2012 IBC SSDM Vol. 1, Design Example 35 (storey drift): the program against the manual.

A stick whose ``EQ X`` displacements are the example's δxe (p. 101); the
program's drift check amplifies them by Cd / Ie and compares with 0.025 h.
See ``docs/validation/seaoc.md``.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.steel_design import storey_drift_check
from opensees_studio.services.storey_checks import storey_checks

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


@pytest.fixture(scope="module")
def solved():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "seaoc_v1_e35_storey_drift.osmodel")
    runner = OpenSeesRunner(project)
    return project, {case.id: runner.run(case) for case in project.analyses}


def test_elastic_displacements(solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    (result,) = results.values()
    ux = [float(np.atleast_2d(result.node_disp[n.id])[-1][0]) for n in project.nodes[1:]]
    assert ux == pytest.approx([0.30, 0.63, 1.03, 1.51], abs=1e-6)  # p. 101


def test_design_drifts_and_limit(solved) -> None:  # type: ignore[no-untyped-def]
    """δx = 5.5 δxe (1.65, 3.47, 5.67, 8.31 in); Δ3 = 2.20 in < 0.025 h = 3.60 in (p. 102)."""
    project, results = solved
    (result,) = results.values()
    report = storey_drift_check(project, result, project.design)
    assert report is not None
    assert report.amplification == 5.5 and report.limit == 0.025
    drifts = [row.drift[0] * row.height for row in report.rows]
    deflections = np.cumsum(drifts)
    assert deflections == pytest.approx([1.65, 3.47, 5.67, 8.31], abs=0.01)
    third = report.rows[2]
    assert third.drift[0] * third.height == pytest.approx(2.20, abs=1e-6)
    assert third.ratio == pytest.approx(2.20 / 3.60, rel=1e-6)
    assert report.worst < 1.0


def test_no_torsion_in_a_plane_model(solved) -> None:  # type: ignore[no-untyped-def]
    """The example has no Type 1a / 1b; a 2D model has none to find and θ stays below 0.10."""
    project, results = solved
    checks = storey_checks(project, results)
    assert checks is not None
    (x,) = checks.directions
    assert all(row.torsion_ratio is None for row in x.rows)
    assert max(row.theta for row in x.rows) < 0.10
