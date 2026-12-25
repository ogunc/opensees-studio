"""SEAOC 2012 IBC SSDM Vol. 1, Design Example 26 (redundancy factor ρ): the program against the manual.

Two models: the building with its eight walls and the same without wall C
(the removal of ASCE 7 12.3.4.2 a). The wall shares of the base shear are the
example's Figure 26-2 (p. 70); ρ is evaluated by the storey checks. See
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


def _solve(stem: str):  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / f"{stem}.osmodel")
    runner = OpenSeesRunner(project)
    return project, {case.id: runner.run(case) for case in project.analyses}


@pytest.fixture(scope="module")
def full():  # type: ignore[no-untyped-def]
    return _solve("seaoc_v1_e26_redundancy")


@pytest.fixture(scope="module")
def removed():  # type: ignore[no-untyped-def]
    return _solve("seaoc_v1_e26_redundancy_wall_c_removed")


def shares(project, results, case: str) -> dict[str, float]:  # type: ignore[no-untyped-def]
    """Each wall's shear over the base shear, percent."""
    cid = next(c.id for c in project.analyses if c.name == case)
    out = {}
    for element in project.elements:
        force = np.atleast_2d(results[cid].element_forces[element.id])[-1]
        out[element.name[0]] = float(np.hypot(force[1], force[2]))
    total = sum(v for k, v in out.items() if k in "ABCD")
    return {k: 100.0 * v / total for k, v in out.items()}


def test_shares_with_every_wall(full) -> None:  # type: ignore[no-untyped-def]
    """Figure 26-2 (a): 26.25 % and 23.75 % on the two lines, 1.25 % across."""
    project, results = full
    s = shares(project, results, "EQ Y +e")
    assert [s[w] for w in "ABCD"] == pytest.approx([23.75, 23.75, 26.25, 26.25], abs=1e-4)
    assert [s[w] for w in "EFGH"] == pytest.approx([1.25] * 4, abs=1e-4)
    assert s["C"] + s["D"] == pytest.approx(52.5, abs=1e-4)  # p. 69


def test_shares_without_wall_c(removed) -> None:  # type: ignore[no-untyped-def]
    """Figure 26-2 (b): 42 % on D, 29 % on A and B, 6.5 % across; 62 % with -e (p. 69)."""
    project, results = removed
    s = shares(project, results, "EQ Y +e")
    assert [s[w] for w in "ABD"] == pytest.approx([29.0, 29.0, 42.0], abs=1e-4)
    assert [s[w] for w in "EFGH"] == pytest.approx([6.5] * 4, abs=1e-4)
    other = shares(project, results, "EQ Y -e")
    assert other["A"] + other["B"] == pytest.approx(62.0, abs=1e-4)


def test_loss_of_strength_by_the_elastic_method(full, removed) -> None:  # type: ignore[no-untyped-def]
    """42 / 26.25 = 1.6 on the most loaded wall: a 37.5 % loss of storey strength (p. 69)."""
    worst_full = max(shares(*full, "EQ Y +e")[w] for w in "ABCD")
    worst_removed = max(shares(*removed, "EQ Y +e")[w] for w in "ABD")
    assert worst_removed / worst_full == pytest.approx(1.6, abs=1e-4)
    assert 1.0 - worst_full / worst_removed == pytest.approx(0.375, abs=1e-4)


def test_no_extreme_torsion_without_wall_c(removed) -> None:  # type: ignore[no-untyped-def]
    """Table 12.3-3: removing C must not cause an extreme torsional irregularity (p. 71).

    The manual uses a plastic mechanism (1.325 Rn / Ka at the edge against
    Rn / Ka); the program's elastic ratio with ±e is 0.42 / 0.355 = 1.18.
    Both are below 1.4.
    """
    project, results = removed
    checks = storey_checks(project, results)
    assert checks is not None
    y = next(d for d in checks.directions if d.axis == "Y")
    (row,) = y.rows
    assert row.torsion_ratio == pytest.approx(0.42 / 0.355, rel=1e-5)
    assert "H1b" not in row.irregularities


def test_redundancy_is_1_3_without_the_removal_analysis(full) -> None:  # type: ignore[no-untyped-def]
    """12.3.4.2 b fails (fewer than two bays per side, p. 69) and the program stops there.

    The example concludes ρ = 1.0 by 12.3.4.2 a (one wall removed: 25 % loss by
    the plastic mechanism, no extreme torsion), a removal analysis the program
    leaves to the engineer, who then sets ρ = 1.0 in the storey check settings.
    """
    project, results = full
    checks = storey_checks(project, results)
    assert checks is not None
    for d in checks.directions:
        assert d.redundancy == 1.3
        assert d.rows[0].bays == (0, 0)
        assert "Table 12.3-3" in d.redundancy_note
