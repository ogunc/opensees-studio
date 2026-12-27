"""SEAOC 2012 IBC SSDM Vol. 4, Design Example 3 (BRBF): the program against the manual.

The book values are the manual's (page numbers of Vol. 4). The manual's
displacements and brace forces come from its 3D computer model; the program's
model is rebuilt from the sizes the example publishes. See
``docs/validation/seaoc.md``.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.equivalent_lateral import equivalent_lateral_forces
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.storey_checks import storey_checks

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
FT = 12.0

#: Table 3-4 (p. 80): storey forces, 2nd floor to roof, kips.
BOOK_FORCES = (35.0, 75.0, 118.0, 164.0, 210.0, 128.0)
#: Table 3-2 (p. 76), EQ X +e: displacement at line 1 and line 5, 2nd floor to roof, in.
BOOK_LINE_1 = (0.18, 0.36, 0.55, 0.76, 0.97, 1.10)
BOOK_LINE_5 = (0.22, 0.44, 0.68, 0.94, 1.19, 1.35)
#: Table 3-12 (p. 92): elastic storey drift of the frame on line 4, 1st to 6th storey, in.
BOOK_LINE_4_DRIFTS = (0.23, 0.26, 0.26, 0.28, 0.27, 0.17)
#: Table 3-13 (p. 93): brace force on line 4, 1st to 6th storey, kips.
BOOK_BRACE_FORCES = (159.2, 151.0, 135.0, 108.6, 72.0, 29.9)


@pytest.fixture(scope="module")
def building():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "seaoc_v4_e3_brbf.osmodel")
    runner = OpenSeesRunner(project)
    return project, {case.id: runner.run(case) for case in project.analyses}


def _case(project, name: str) -> int:  # type: ignore[no-untyped-def]
    return next(c.id for c in project.analyses if c.name == name)


def _line_x(project, results, case: int, y_ft: float) -> list[float]:  # type: ignore[no-untyped-def]
    """X displacement of each floor on the line y = ``y_ft`` (rigid diaphragm)."""
    out = []
    for k in range(2, 8):
        node = next(n for n in project.nodes if n.name == f"CM{k}")
        u = np.atleast_2d(np.asarray(results[case].node_disp[node.id]))[-1]
        out.append(float(u[0] - u[5] * (y_ft * FT - node.coords[1])))
    return out


def test_equivalent_lateral_force_matches_table_3_4() -> None:
    from examples.seaoc_v4_e3_brbf import elf_parameters

    project = load_project(EXAMPLES / "seaoc_v4_e3_brbf.osmodel")
    result = equivalent_lateral_forces(project, 0, elf_parameters())
    assert result.coefficient == pytest.approx(0.101, abs=5e-4)  # Eq. 12.8-3, p. 78
    assert result.base_shear == pytest.approx(730.0, rel=0.005)
    assert "k = 1.12" in result.notes[0]
    assert [level.force for level in result.levels] == pytest.approx(BOOK_FORCES, rel=0.02)


def test_displacements_match_table_3_2(building) -> None:  # type: ignore[no-untyped-def]
    project, results = building
    case = _case(project, "EQ X +e")
    line_1 = _line_x(project, results, case, 0.0)
    line_5 = _line_x(project, results, case, 120.0)
    # The model is 8 to 13 % more flexible than the manual's (see the docs).
    assert line_1 == pytest.approx(BOOK_LINE_1, rel=0.14)
    assert line_5 == pytest.approx(BOOK_LINE_5, rel=0.14)
    assert line_5[-1] / ((line_1[-1] + line_5[-1]) / 2.0) == pytest.approx(1.10, abs=0.02)


def test_line_4_drifts_and_brace_forces(building) -> None:  # type: ignore[no-untyped-def]
    project, results = building
    case = _case(project, "EQ X +e")
    floors = [0.0, *_line_x(project, results, case, 90.0)]
    drifts = np.diff(floors)
    assert drifts == pytest.approx(BOOK_LINE_4_DRIFTS, abs=0.025)
    forces = []
    for storey in range(1, 7):
        element = next(e for e in project.elements if e.name == f"BRB4-C4D4-{storey}a")
        forces.append(abs(float(np.atleast_2d(results[case].element_forces[element.id])[0][0])))
    assert forces == pytest.approx(BOOK_BRACE_FORCES, rel=0.09)


def test_periods_are_pinned(building) -> None:  # type: ignore[no-untyped-def]
    # The manual reports 0.97 s (X) and 0.87 s (Y) for its final design (p. 76),
    # but a Rayleigh quotient of its own Table 3-2 gives 0.83 s in X: see the docs.
    project, results = building
    modal = results[_case(project, "Modal")]
    periods = [2.0 * math.pi / math.sqrt(v) for v in modal.eigenvalues[:2]]
    assert periods == pytest.approx([0.868, 0.725], abs=0.005)


def test_storey_checks(building) -> None:  # type: ignore[no-untyped-def]
    project, results = building
    checks = storey_checks(project, results)
    assert checks is not None
    x, y = checks.directions
    for d in (x, y):
        assert max(row.torsion_ratio or 0.0 for row in d.rows) < 1.2  # no type 1a, p. 76
        assert max(5.0 * row.drift / row.height for row in d.rows) < 0.020  # p. 92
    assert y.redundancy == 1.0  # two braced bays on lines A and F: 12.3.4.2 b


@pytest.mark.xfail(
    strict=True,
    reason="the program evaluates only ASCE 7 12.3.4.2 b (two perimeter bays); the manual takes "
    "ρ = 1.0 in X by 12.3.4.2 a, removing one brace in its 3D model (Table 3-3)",
)
def test_redundancy_in_x_is_one(building) -> None:  # type: ignore[no-untyped-def]
    project, results = building
    checks = storey_checks(project, results)
    assert checks is not None
    assert checks.directions[0].redundancy == 1.0


#: Table 3-14 (p. 93): 2Δbm at twice the design drift, scaled to 2 %, 1st to 6th storey, in.
BOOK_TWO_DELTA_BM = (2.17, 1.93, 1.83, 1.75, 1.69, 1.39)


def test_brb_braces_of_line_4(building) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.services.brbf_check import brbf_check

    project, results = building
    report = brbf_check(project, results)
    rows = {row.label: row for row in report.rows}
    line_4 = [rows[f"BRB4-C4D4-{storey}a"] for storey in range(1, 7)]
    # Adjusted strengths of the 1st storey brace (pp. 86 and 88).
    assert line_4[0].tension == pytest.approx(354.2, abs=0.05)
    assert line_4[0].compression == pytest.approx(368.37, abs=0.05)
    # φPysc = 0.9 x 38 x 5 = 171 kips against the largest brace force.
    assert line_4[0].strength == pytest.approx(171.0)
    expected = [row.deformation.two_delta_bm for row in line_4 if row.deformation]
    # Brace forces within 4 % and drifts within 0.02 in of the manual (Tables 3-12, 3-13).
    assert expected == pytest.approx(BOOK_TWO_DELTA_BM, rel=0.07)
    strains = [row.deformation.strain for row in line_4 if row.deformation]
    assert max(strains) == pytest.approx(0.0135, abs=0.0006)  # 1.3 % in the manual


@pytest.mark.xfail(
    strict=True,
    reason="the manual takes ω and β at 1.3 % as enough for all floors, but its own 1st storey "
    "strain is 1.1 % x 1.23 = 1.35 % (Table 3-13 rounds it to 1.3 %); the program flags it",
)
def test_brb_strain_within_the_tested_one(building) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.services.brbf_check import brbf_check

    project, results = building
    report = brbf_check(project, results)
    assert not report.failing


#: Table 3-10 (p. 89): PEmh = βωRyPysc sin θ of the brace below each level, roof to 2nd,
#: and the reaction of the unbalanced load of each inverted-V beam, kips.
BOOK_PEMH = (0.0, 92.0, 115.0, 161.0, 207.0, 230.0)
BOOK_UNBALANCED = (-1.8, -2.2, -3.1, -4.0, -4.4, -4.4)


def test_brbf_capacity_column_forces_of_line_4(building) -> None:  # type: ignore[no-untyped-def]
    """F4.3: the column below each level takes the braces above at their adjusted strength.

    The manual sums PEmh and the unbalanced-load reactions from the roof down
    (Table 3-10): 1st storey 805 - 19.9 = 785 kips in compression.
    """
    from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
    from opensees_studio.services.brbf_capacity import brbf_capacity_alternatives
    from opensees_studio.services.steel_design import CapacityDesign, _member_role, static_field

    project, results = building
    case = _case(project, "EQ X +e")
    fields = {case: static_field(project, results[case])}
    roles = {
        e.id: _member_role(project, e, project.design)
        for e in project.elements
        if isinstance(e, FRAME_ELEMENT_CLASSES)
    }
    extra: dict = {}
    alternatives, records = brbf_capacity_alternatives(
        project,
        fields,
        # The earthquake towards -X is the one that compresses the columns of line 4.
        [("EQ X", {case: -1.0})],
        project.design,
        roles,
        extra=extra,
        record=CapacityDesign,
    )
    assert len(alternatives) == 1 and len(records) == 1
    # The frames along Y (lines A and F) do not yield in an X earthquake.
    assert len(records[0].skipped) == 48
    axial = extra[min(extra)]["N"]
    names = {e.name: e.id for e in project.elements}
    pemh = np.cumsum(BOOK_PEMH)
    unbalanced = np.cumsum(BOOK_UNBALANCED)
    book = [float(p + u) for p, u in zip(pemh, unbalanced, strict=True)][::-1]  # 1st to 6th
    compression = [-float(axial[names[f"C4-C4-{k}"]][0]) for k in range(1, 7)]
    assert compression == pytest.approx(book, abs=0.6)
