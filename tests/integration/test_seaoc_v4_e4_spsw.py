"""SEAOC 2012 IBC SSDM Vol. 4, Design Example 4 (SPSW 5D, strip model): the program against the manual.

The book values are the manual's (page numbers of Vol. 4); the comparison and
the reasons for the differences are in ``docs/validation/seaoc.md``.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
STOREY = 152.0

#: Table 4-13 (p. 134): elastic deflection, 2nd floor to roof, in.
BOOK_DEFLECTIONS = (0.28, 0.64, 1.06, 1.49, 1.92, 2.26)


@pytest.fixture(scope="module")
def wall():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "seaoc_v4_e4_spsw.osmodel")
    runner = OpenSeesRunner(project)
    return project, {case.id: runner.run(case) for case in project.analyses}


def _floor_deflections(project, results) -> list[float]:  # type: ignore[no-untyped-def]
    out = []
    for k in range(1, 7):
        node = next(n for n in project.nodes if n.coords[0] == 0.0 and n.coords[2] == k * STOREY)
        out.append(float(np.atleast_2d(results[1].node_disp[node.id])[-1][0]))
    return out


def test_base_shear_is_table_4_5(wall) -> None:  # type: ignore[no-untyped-def]
    project, _results = wall
    total = sum(load.forces[0] for load in project.load_patterns[0].nodal_loads)
    assert total == pytest.approx(207.0, abs=1.0)  # 206: the table rounds


def test_deflections_against_table_4_13(wall) -> None:  # type: ignore[no-untyped-def]
    project, results = wall
    ours = _floor_deflections(project, results)
    # The model is 15 to 22 % stiffer than the manual's strip model (see the docs).
    assert ours == pytest.approx(BOOK_DEFLECTIONS, rel=0.23)
    assert ours == pytest.approx([0.218, 0.544, 0.904, 1.278, 1.643, 1.916], abs=0.005)
    # Every storey within the drift limit: Cd = 6, 0.020 hsx (p. 134).
    assert max(6.0 * d for d in np.diff([0.0, *ours])) < 0.020 * STOREY


def test_period_matches_the_final_design(wall) -> None:  # type: ignore[no-untyped-def]
    _project, results = wall
    period = 2.0 * math.pi / math.sqrt(results[2].eigenvalues[0])
    assert period == pytest.approx(0.92, abs=0.02)  # p. 105
