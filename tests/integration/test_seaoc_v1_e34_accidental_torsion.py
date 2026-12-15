"""SEAOC 2012 IBC SSDM Vol. 1, Design Example 34 (amplification of accidental torsion): the program against the manual.

The model reproduces the second-storey table of the example's computer
analysis (p. 97) with the example's storey forces and ±4 ft; the storey checks
then compute the irregularity, A2 and the new eccentricity (p. 98). See
``docs/validation/seaoc.md``.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.storey_checks import storey_checks

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

#: p. 97, second storey, force at CM / -eacc / +eacc.
TABLE = {
    "EQ Y": {"VA": 185.0, "VB": 115.0, "ΔA": 0.35, "ΔB": 0.62, "δA": 0.80, "δB": 1.31},
    "EQ Y -e": {"VA": 196.0, "VB": 104.0, "ΔA": 0.37, "ΔB": 0.56, "δA": 0.85, "δB": 1.18},
    "EQ Y +e": {"VA": 174.0, "VB": 126.0, "ΔA": 0.33, "ΔB": 0.68, "δA": 0.75, "δB": 1.44},
}


@pytest.fixture(scope="module")
def solved():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "seaoc_v1_e34_accidental_torsion.osmodel")
    runner = OpenSeesRunner(project)
    return project, {case.id: runner.run(case) for case in project.analyses}


def second_storey(project, results, case: str) -> dict[str, float]:  # type: ignore[no-untyped-def]
    cid = next(c.id for c in project.analyses if c.name == case)
    r = results[cid]
    ids = {n.name: n.id for n in project.nodes}
    elements = {e.name: e.id for e in project.elements}

    def uy(node: str) -> float:
        return float(np.atleast_2d(r.node_disp[ids[node]])[-1][1])

    def shear(name: str) -> float:
        force = np.atleast_2d(r.element_forces[elements[name]])[-1]
        return float(np.hypot(force[1], force[2]))

    return {
        "VA": shear("A2"),
        "VB": shear("B2"),
        "ΔA": uy("A-2") - uy("A-1"),
        "ΔB": uy("B-2") - uy("B-1"),
        "δA": uy("A-2"),
        "δB": uy("B-2"),
    }


@pytest.mark.parametrize("case", list(TABLE))
def test_second_storey_table(solved, case: str) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    ours = second_storey(project, results, case)
    for key, book in TABLE[case].items():
        tolerance = 0.05 if key.startswith("V") else 0.005  # the table's rounding
        assert ours[key] == pytest.approx(book, abs=tolerance), key


def test_storey_shears_are_the_example_forces(solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    ours = second_storey(project, results, "EQ Y")
    assert ours["VA"] + ours["VB"] == pytest.approx(323.0 - 23.0, rel=1e-5)  # p. 96


def test_maximum_wall_forces(solved) -> None:  # type: ignore[no-untyped-def]
    """VA = 196 kips (force at -eacc), VB = 126 kips (+eacc), p. 97."""
    project, results = solved
    va = max(second_storey(project, results, c)["VA"] for c in TABLE)
    vb = max(second_storey(project, results, c)["VB"] for c in TABLE)
    assert va == pytest.approx(196.0, abs=0.05)
    assert vb == pytest.approx(126.0, abs=0.05)


def test_irregularity_ax_and_new_eccentricity(solved) -> None:  # type: ignore[no-untyped-def]
    """Δmax / Δavg = 1.33 (Type 1a), A2 = 1.19, eacc = 4.76 ft (p. 98).

    The manual rounds Δavg to 0.51 in and δavg to 1.10 in; unrounded the same
    displacements give 1.347 and 1.201 (4.80 ft).
    """
    project, results = solved
    checks = storey_checks(project, results)
    assert checks is not None
    y = next(d for d in checks.directions if d.axis == "Y")
    row = y.rows[1]
    assert row.torsion_ratio == pytest.approx(1.33, abs=0.02)
    assert "H1a" in row.irregularities and "H1b" not in row.irregularities
    assert row.ax == pytest.approx(1.19, abs=0.015)
    assert row.ax * 4.0 == pytest.approx(4.76, abs=0.05)


@pytest.mark.xfail(
    strict=True,
    reason="the example's table (p. 97) is not consistent with its centres of mass (p. 96): "
    "with the forces at x̄ the walls that give the table take VA = 196.5 and VB = 103.5 kips "
    "with +eacc, not 174 and 126; the model moves the centres of mass to reproduce the table",
)
def test_the_table_with_the_example_centres_of_mass() -> None:
    from examples.seaoc_v1_e34_accidental_torsion import X_BAR, build_model

    project = build_model(tuple(x * 12.0 for x in X_BAR))
    case = next(c for c in project.analyses if c.name == "EQ Y +e")
    ours = second_storey(project, {case.id: OpenSeesRunner(project).run(case)}, case.name)
    for key, book in TABLE[case.name].items():
        assert ours[key] == pytest.approx(book, rel=0.05), key
