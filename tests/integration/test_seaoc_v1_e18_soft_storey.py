"""SEAOC 2012 IBC SSDM Vol. 1, Design Example 18 (soft storey 1a / 1b): the program against the manual.

The book values are the manual's (page numbers of Vol. 1). The manual compares
storey drift ratios; the program compares storey stiffnesses V / Δe (the
definition of Table 12.3-2). Both find an extreme soft first storey.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.storey_checks import storey_checks

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

#: Figure 18-1 (p. 44): δxe of the floors, second floor to roof, in.
BOOK_DISPLACEMENTS = (0.71, 1.08, 1.45, 1.75, 2.02)
#: Table 18-1 (p. 47): storey drift ratios, first storey up.
BOOK_DRIFT_RATIOS = (0.00493, 0.00308, 0.00308, 0.00250, 0.00225)


@pytest.fixture(scope="module")
def checks():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "seaoc_v1_e18_soft_storey.osmodel")
    results = {case.id: OpenSeesRunner(project).run(case) for case in project.analyses}
    out = storey_checks(project, results)
    assert out is not None
    return project, results, out.directions[0]


def test_the_elf_case_gives_the_example_displacements(checks) -> None:  # type: ignore[no-untyped-def]
    project, results, _x = checks
    disp = results[1].node_disp
    floors = [n.id for n in sorted(project.nodes, key=lambda n: n.coords[2])][1:]
    assert [float(disp[n][-1][0]) for n in floors] == pytest.approx(BOOK_DISPLACEMENTS, abs=1e-6)


def test_drift_ratios(checks) -> None:  # type: ignore[no-untyped-def]
    _project, _results, x = checks
    assert [row.drift_ratio for row in x.rows] == pytest.approx(BOOK_DRIFT_RATIOS, abs=5e-6)


def test_exception_1_does_not_apply(checks) -> None:  # type: ignore[no-untyped-def]
    """0.00493 / 0.00308 = 1.60 > 1.30 (p. 46): the vertical irregularities are checked."""
    _project, _results, x = checks
    assert x.vertical_exempt == ""
    assert x.rows[0].drift_ratio / x.rows[1].drift_ratio == pytest.approx(1.60, abs=0.005)


def test_extreme_soft_first_storey(checks) -> None:  # type: ignore[no-untyped-def]
    """1b in the first storey and nowhere else (pp. 46-47, Tables 18-1 and 18-2)."""
    _project, _results, x = checks
    assert x.rows[0].irregularities == ["V1b"]
    assert all(not row.irregularities for row in x.rows[1:])


def test_stiffness_ratios_of_the_first_storey(checks) -> None:  # type: ignore[no-untyped-def]
    """The program's ratios (stiffness) are not the manual's (drift ratios), the verdict is.

    Manual: Δ2/h2 over Δ1/h1 = 0.625 (≥ 0.60, so 1b fails only on the
    three-storey mean, 0.586 < 0.70). Program: K1/K2 = 0.563 (< 0.60) and
    K1 over the mean of K2..K4 = 0.642 (< 0.70): the first storey carries more
    shear than the second, so its stiffness ratio is lower than its drift ratio.
    """
    _project, _results, x = checks
    k = [row.stiffness for row in x.rows]
    assert k[0] / k[1] == pytest.approx(0.563, abs=0.001)
    assert k[0] / (sum(k[1:4]) / 3.0) == pytest.approx(0.642, abs=0.001)
    ratios = BOOK_DRIFT_RATIOS
    assert ratios[1] / ratios[0] == pytest.approx(0.625, abs=0.001)
    assert sum(ratios[1:4]) / 3.0 / ratios[0] == pytest.approx(0.586, abs=0.001)
