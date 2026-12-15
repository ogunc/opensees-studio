"""SEAOC 2012 IBC SSDM Vol. 1, Design Example 36 (P-delta effects): the program against the manual.

A fifteen-storey stick whose first storey has the example's V, δ1e and gravity
load (p. 104); the program's θ and θmax, and a P-delta analysis in place of
ad = 1 / (1 - θ). See ``docs/validation/seaoc.md``.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.steel_design import storey_drift_check
from opensees_studio.services.storey_checks import direction_notes, storey_checks

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


@pytest.fixture(scope="module")
def solved():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "seaoc_v1_e36_p_delta.osmodel")
    runner = OpenSeesRunner(project)
    return project, {case.id: runner.run(case) for case in project.analyses}


def _case(project, results, name: str):  # type: ignore[no-untyped-def]
    return results[next(c.id for c in project.analyses if c.name == name)]


def test_first_storey_shear_and_drift(solved) -> None:  # type: ignore[no-untyped-def]
    """V = 0.042 W = 363.0 kips, δ1e = 0.72 in, Δ = Cd δ1e / I = 3.96 in (p. 104)."""
    project, results = solved
    result = _case(project, results, "EQ X")
    base = np.atleast_2d(result.element_forces[1])[-1]
    assert abs(base[1]) == pytest.approx(363.0, abs=0.05)
    assert float(np.atleast_2d(result.node_disp[2])[-1][0]) == pytest.approx(0.72, abs=1e-6)
    report = storey_drift_check(project, result, project.design)
    assert report is not None
    first = report.rows[0]
    assert first.drift[0] * first.height == pytest.approx(3.96, abs=1e-5)


def test_stability_coefficient(solved) -> None:  # type: ignore[no-untyped-def]
    """P1 = 12,493 kips, θ1 = 0.103 > 0.10, θmax = 0.5 / (β Cd) = 0.1136 (p. 105)."""
    project, results = solved
    checks = storey_checks(project, results)
    assert checks is not None
    (x,) = checks.directions
    first = x.rows[0]
    assert first.gravity == pytest.approx(12_493.0, rel=1e-6)
    assert first.theta == pytest.approx(0.103, abs=5e-4)
    assert x.theta_limit == pytest.approx(0.1136, abs=5e-5)
    assert any("amplify by 1/(1 - θ)" in note for note in direction_notes(checks, x))


def test_p_delta_analysis_gives_the_amplified_drift_and_shear(solved) -> None:  # type: ignore[no-untyped-def]
    """ad = 1.115: Δ = 4.415 in < 0.020 h1 = 4.80 in, V1 = 404.7 kips (p. 106).

    The P-delta case reaches them by analysis: the first storey's spring
    carries ad V once the gravity load acts on its drift.
    """
    project, results = solved
    result = _case(project, results, "EQ X P-Delta")
    report = storey_drift_check(project, result, project.design)
    assert report is not None
    first = report.rows[0]
    assert first.drift[0] * first.height == pytest.approx(4.415, abs=0.002)
    assert report.limit * first.height == pytest.approx(4.80)
    assert first.ratio < 1.0
    column = np.atleast_2d(result.element_forces[1])[-1]
    assert abs(column[1]) == pytest.approx(404.7, abs=0.2)
