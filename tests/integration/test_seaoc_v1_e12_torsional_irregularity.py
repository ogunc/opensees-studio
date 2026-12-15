"""SEAOC 2012 IBC SSDM Vol. 1, Design Example 12 (torsional irregularity 1a / 1b): the program against the manual.

The model is built so that ``EQ X +e`` gives the example's displacements
(p. 32); the storey checks then have to find the irregularity and Ax the
example computes (pp. 33-34). See ``docs/validation/seaoc.md``.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.storey_checks import LateralField, StoreyData, direction_checks
from opensees_studio.core.storeys import storey_levels
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.storey_checks import check_settings, storey_checks

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


@pytest.fixture(scope="module")
def solved():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "seaoc_v1_e12_torsional_irregularity.osmodel")
    runner = OpenSeesRunner(project)
    return project, {case.id: runner.run(case) for case in project.analyses}


def _ux(project, results, case: str, node: str) -> float:  # type: ignore[no-untyped-def]
    cid = next(c.id for c in project.analyses if c.name == case)
    nid = next(n.id for n in project.nodes if n.name == node)
    return float(np.atleast_2d(results[cid].node_disp[nid])[-1][0])


def test_displacements_are_the_example(solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    book = {"L-1": 1.00, "R-1": 1.20, "L-2": 1.20, "R-2": 1.90}  # p. 32
    for node, value in book.items():
        assert _ux(project, results, "EQ X +e", node) == pytest.approx(value, abs=1e-6)


def test_torsional_irregularity_and_ax(solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    checks = storey_checks(project, results)
    assert checks is not None
    (x,) = checks.directions
    first, second, _third = x.rows
    # Δmax / Δavg = 0.70 / 0.45 = 1.55 > 1.4: Types 1a and 1b (pp. 33-34).
    assert second.torsion_ratio == pytest.approx(0.70 / 0.45, rel=1e-6)
    assert "H1b" in second.irregularities
    # A2 = (1.90 / (1.2 x 1.55))² = 1.04 (Eq. 12.8-14, p. 34).
    assert second.ax == pytest.approx(1.04, abs=0.005)
    # Level 1: δmax / 1.2 δavg < 1, Ax is not less than 1.0.
    assert first.ax == 1.0
    # 1.20 / 1.10 = 1.09 with +e; the -e case gives 1.11 at Level 1, still regular.
    assert first.torsion_ratio < 1.2
    assert not {"H1a", "H1b"} & set(first.irregularities)
    # Extreme torsional irregularity: ρ = 1.3 in SDC D (12.3.4.2).
    assert x.redundancy == 1.3


def _with_level3(project, results, d_left: float, d_right: float) -> LateralField:  # type: ignore[no-untyped-def]
    """``EQ X +e`` with Level 3 moved to the commentary's displacements (p. 35)."""
    cid = next(c.id for c in project.analyses if c.name == "EQ X +e")
    result = results[cid]
    disp = {k: np.atleast_2d(v)[-1].copy() for k, v in result.node_disp.items()}
    names = {n.name: n.id for n in project.nodes}
    disp[names["L-3"]][0] = d_left
    disp[names["R-3"]][0] = d_right
    disp[names["CM3"]][0] = (d_left + d_right) / 2.0
    shear = {k: np.atleast_2d(v)[-1] for k, v in result.storey_shear.items()}
    return LateralField(disp=disp, storey_shear=shear, base_shear=np.array([1.0, 0.0]))


@pytest.mark.xfail(
    strict=True,
    reason="δavg of Eq. 12.8-14 is the mean of |δL| and |δR|; the manual's commentary takes "
    "the algebraic average when the ends move opposite ways (δavg = 0.70 in for "
    "δL = -0.40, δR = 1.80 in, p. 35), which gives a larger Ax",
)
def test_ax_uses_the_algebraic_average(solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    field = _with_level3(project, results, -0.40, 1.80)
    levels = tuple(storey_levels(project))
    data = StoreyData(levels=levels, weights=np.ones(len(levels)), gravity=None)
    checks = direction_checks(project, check_settings(project), 0, "EQ X", field, [field], data)
    # (1.80 / (1.2 x 0.70))² = 4.59, capped at 3.0; the program's mean of |δ| (1.10 in)
    # gives (1.80 / 1.32)² = 1.86.
    assert checks.rows[2].ax == pytest.approx(3.0)


def test_ax_when_the_ends_move_opposite_ways(solved) -> None:  # type: ignore[no-untyped-def]
    """What the program gives for the commentary's case: δavg = (0.40 + 1.80) / 2 = 1.10 in."""
    project, results = solved
    field = _with_level3(project, results, -0.40, 1.80)
    levels = tuple(storey_levels(project))
    data = StoreyData(levels=levels, weights=np.ones(len(levels)), gravity=None)
    checks = direction_checks(project, check_settings(project), 0, "EQ X", field, [field], data)
    assert checks.rows[2].ax == pytest.approx((1.80 / (1.2 * 1.10)) ** 2, rel=1e-6)
