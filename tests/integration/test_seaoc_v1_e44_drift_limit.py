"""SEAOC 2012 IBC SSDM Vol. 1, Design Example 44 (storey drift limit with ρ): the program against the manual.

A stick whose ``EQ X`` displacements are the example's δxe (Figure 44-1);
the program's drift check with Cd / Ie = 5.5 against Δa / ρ (Table 44-1).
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

#: Table 44-1 (p. 135), Levels 1 to 4: δx, Δ and the limit (in).
DX = (3.58, 6.22, 8.91, 11.44)
DRIFT = (3.58, 2.64, 2.69, 2.53)
LIMIT = (3.69, 2.76, 2.76, 2.76)


@pytest.fixture(scope="module")
def solved():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "seaoc_v1_e44_drift_limit.osmodel")
    runner = OpenSeesRunner(project)
    return project, {case.id: runner.run(case) for case in project.analyses}


def test_elastic_displacements(solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    (result,) = results.values()
    ux = [float(np.atleast_2d(result.node_disp[n.id])[-1][0]) for n in project.nodes[1:]]
    assert ux == pytest.approx([0.65, 1.13, 1.62, 2.08], abs=1e-6)  # Figure 44-1


def test_design_drifts_against_the_limit_over_rho(solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    (result,) = results.values()
    report = storey_drift_check(project, result, project.design)
    assert report is not None
    drifts = [row.drift[0] * row.height for row in report.rows]
    assert np.cumsum(drifts) == pytest.approx(DX, abs=0.01)
    assert drifts == pytest.approx(DRIFT, abs=0.006)  # 2.695 in the third storey
    limits = [report.limit * row.height for row in report.rows]
    assert limits == pytest.approx(LIMIT, abs=0.01)  # 0.0192 h
    assert all(row.ratio < 1.0 for row in report.rows)  # every storey "o.k."


def test_the_limit_is_not_divided_by_rho_by_the_program(solved) -> None:  # type: ignore[no-untyped-def]
    """12.12.1.1 is the engineer's: the drift check uses the ratio typed in the settings.

    The storey checks know ρ = 1.3, but with the allowable ratio left at the
    table's 0.025 the drift check compares with 0.025 h, not 0.0192 h.
    """
    project, results = solved
    (result,) = results.values()
    checks = storey_checks(project, results)
    assert checks is not None and checks.directions[0].redundancy == 1.3
    design = project.design.model_copy(update={"drift_limit": 0.025})
    report = storey_drift_check(project, result, design)
    assert report is not None and report.limit == 0.025
    assert report.rows[0].ratio == pytest.approx(3.575 / (0.025 * 192.0), rel=1e-6)
