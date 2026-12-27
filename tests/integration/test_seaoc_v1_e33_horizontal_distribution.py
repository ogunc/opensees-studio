"""SEAOC 2012 IBC SSDM Vol. 1, Design Example 33 (horizontal distribution of forces): the program against the manual.

A rigid roof on walls of the example's rigidities under V = 100 kips with the
program's ±5 % accidental eccentricity, and with it amplified by Ax. See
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


@pytest.fixture(scope="module")
def solved():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "seaoc_v1_e33_horizontal_distribution.osmodel")
    runner = OpenSeesRunner(project)
    return project, {case.id: runner.run(case) for case in project.analyses}


def wall_shears(project, results, case: str) -> dict[str, float]:  # type: ignore[no-untyped-def]
    cid = next(c.id for c in project.analyses if c.name == case)
    out = {}
    for element in project.elements:
        force = np.atleast_2d(results[cid].element_forces[element.id])[-1]
        out[element.name[0]] = float(np.hypot(force[1], force[2]))
    return out


def roof_y(project, results, case: str, node: str) -> float:  # type: ignore[no-untyped-def]
    cid = next(c.id for c in project.analyses if c.name == case)
    nid = next(n.id for n in project.nodes if n.name == node)
    return float(np.atleast_2d(results[cid].node_disp[nid])[-1][1])


def test_base_shear_is_100_kips(solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    v = wall_shears(project, results, "EQ Y +e")
    assert v["A"] + v["B"] == pytest.approx(100.0, rel=1e-5)


def test_eccentricity_and_direct_shear(solved) -> None:  # type: ignore[no-untyped-def]
    """xR = 20 ft, e = 20 ft; VD,A = 75, VD,B = 25 kips (pp. 92-93).

    The program reports the static eccentricity es from the floor rotation of the
    ±e cases (``es_ratio`` = es / L); the direct shear is the wall shear with the
    force at the centre of rigidity, interpolated between the ±e cases.
    """
    project, results = solved
    checks = storey_checks(project, results)
    assert checks is not None
    y = next(d for d in checks.directions if d.axis == "Y")
    assert y.rows[0].es_ratio * 80.0 == pytest.approx(20.0, abs=1e-3)
    plus = wall_shears(project, results, "EQ Y +e")  # force at 44 ft
    minus = wall_shears(project, results, "EQ Y -e")  # force at 36 ft
    at_cr = {w: minus[w] + (plus[w] - minus[w]) * (20.0 - 36.0) / 8.0 for w in "AB"}
    assert at_cr["A"] == pytest.approx(75.0, abs=1e-3)
    assert at_cr["B"] == pytest.approx(25.0, abs=1e-3)


def test_initial_shears_and_drifts(solved) -> None:  # type: ignore[no-untyped-def]
    """e + eacc = 24 ft: V'A = 52.5, V'B = 47.5 kips, δA = 0.18, δB = 0.48 in (pp. 93-94)."""
    project, results = solved
    v = wall_shears(project, results, "EQ Y +e")
    assert v["A"] == pytest.approx(52.5, abs=1e-3)
    assert v["B"] == pytest.approx(47.5, abs=1e-3)
    assert roof_y(project, results, "EQ Y +e", "A-1") == pytest.approx(0.175, abs=1e-5)
    assert roof_y(project, results, "EQ Y +e", "B-1") == pytest.approx(0.475, abs=1e-5)


def test_extreme_torsional_irregularity_and_ax(solved) -> None:  # type: ignore[no-untyped-def]
    """δmax / δavg = 1.46 > 1.4 (Type 1b), Ax = 1.47 (p. 94; the manual rounds δ to 0.01 in)."""
    project, results = solved
    checks = storey_checks(project, results)
    assert checks is not None
    y = next(d for d in checks.directions if d.axis == "Y")
    (row,) = y.rows
    assert row.torsion_ratio == pytest.approx(1.46, abs=0.005)
    assert "H1b" in row.irregularities
    assert row.ax == pytest.approx(1.47, abs=0.015)  # 1.483 from unrounded δ


def test_design_shears_with_amplified_eccentricity(solved) -> None:  # type: ignore[no-untyped-def]
    """Ax eacc = 1.47 x 4 ft: VA = 75.0 - 13.2 = 61.8, VB = 25.0 + 24.3 = 49.3 kips (p. 95)."""
    project, results = solved
    minus = wall_shears(project, results, "EQ Y -e Ax")
    plus = wall_shears(project, results, "EQ Y +e Ax")
    assert minus["A"] == pytest.approx(61.8, abs=0.05)
    assert plus["B"] == pytest.approx(49.3, abs=0.05)
    assert 75.0 - minus["A"] == pytest.approx(13.24, abs=0.01)  # VT,A
    assert plus["B"] - 25.0 == pytest.approx(24.3, abs=0.05)  # VT,B
