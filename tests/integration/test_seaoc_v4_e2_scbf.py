"""SEAOC 2012 IBC SSDM Vol. 4, Design Example 2 (steel SCBF): the program against the manual.

The book values are the manual's (page numbers of Vol. 4). What agrees is
asserted against them; what the program computes differently is pinned as an
``xfail`` with the reason, so the comparison in ``docs/validation/seaoc.md``
stays true and a fix shows up as an unexpected pass.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import UnitSystem
from opensees_studio.core.design.aisc341 import expected_brace_strength
from opensees_studio.core.design.aisc360 import Steel
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.steel_design import shape_in_units, steel_frame_check

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

#: Table 2-4 (p. 53): brace seismic force by storey, 1st to 6th, kips.
BOOK_BRACE_FORCES = (208.0, 198.0, 176.0, 142.0, 191.0, 72.0)
#: Table 2-10 (p. 62): column forces with Omega0 = 2, storeys 1-2 (B/E, C/D), kips.
BOOK_OMEGA_COLUMNS = (646.0, 316.0)
#: Table 2-10: the same at the base (column plus the first-storey brace), kips.
BOOK_OMEGA_BASE = (906.0, 576.0)


@pytest.fixture(scope="module")
def frame():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "seaoc_v4_e2_scbf.osmodel")
    runner = OpenSeesRunner(project)
    results = {case.id: runner.run(case) for case in project.analyses}
    return project, results


@pytest.fixture(scope="module")
def design(frame):  # type: ignore[no-untyped-def]
    project, results = frame
    report = steel_frame_check(project, results, project.design)
    names = {e.id: e.name for e in project.elements}
    return report, {names[m.element_id]: m for m in report.members}


def _axial(project, results, name: str) -> float:  # type: ignore[no-untyped-def]
    element = next(e for e in project.elements if e.name == name)
    return float(np.atleast_2d(results[1].element_forces[element.id])[0][0])


def test_brace_forces_match_table_2_4(frame) -> None:  # type: ignore[no-untyped-def]
    project, results = frame
    for storey, book in enumerate(BOOK_BRACE_FORCES, start=1):
        forces = [
            abs(_axial(project, results, e.name))
            for e in project.elements
            if e.name.startswith("BR-") and e.name.split("-")[2] == str(storey)
        ]
        assert np.mean(forces) == pytest.approx(book, rel=0.05), storey


def test_column_forces_with_overstrength_match_table_2_10(frame) -> None:  # type: ignore[no-untyped-def]
    project, results = frame
    exterior = 2.0 * abs(_axial(project, results, "C1-B-1"))
    interior = 2.0 * abs(_axial(project, results, "C1-C-1"))
    assert (exterior, interior) == pytest.approx(BOOK_OMEGA_COLUMNS, rel=0.03)
    # The base adds the vertical component of the first-storey brace.
    sin = 12.0 / np.hypot(12.0, 15.0)
    base_b = exterior + 2.0 * abs(_axial(project, results, "BR-BC-1-B")) * sin
    base_c = interior + 2.0 * abs(_axial(project, results, "BR-BC-1-C")) * sin
    assert (base_b, base_c) == pytest.approx(BOOK_OMEGA_BASE, rel=0.03)


def test_brace_compression_strength_matches_table_2_6(design) -> None:  # type: ignore[no-untyped-def]
    _report, members = design
    check = next(c for c in members["BR-BC-3-C"].checks if c.name == "Compression")
    assert check.capacity == pytest.approx(183.0, rel=0.01)  # HSS7x0.375, p. 54


def test_expected_brace_strengths_match_table_2_7() -> None:
    shape = shape_in_units("HSS7_000X0_375", UnitSystem.US_IN_KIP)
    length = 82.0 * 2.35  # kL of Table 2-6
    strength = expected_brace_strength(
        shape,
        Steel(Fy=42.0, E=29000.0, G=11200.0, Fu=58.0),
        ry=1.4,
        length_x=length,
        length_y=length,
    )
    assert strength.tension == pytest.approx(429.0, rel=0.01)
    assert strength.compression == pytest.approx(275.0, rel=0.01)
    # F2.3: 0.3 x the expected compression = 82 kips. Table 2-7 prints 72, which
    # is 0.3 Fcre Ag (without the 1.14 its own text applies).
    assert strength.post_buckling == pytest.approx(0.3 * strength.compression)


def test_capacity_design_uses_the_brace_grade(design) -> None:  # type: ignore[no-untyped-def]
    report, _members = design
    record = report.capacity_design[0]
    assert record.state == "tension"
    assert record.expected_force == pytest.approx(429.0, rel=0.01)


def test_round_hss_braces_meet_the_wall_limit(design) -> None:  # type: ignore[no-untyped-def]
    """D/t = 21.8 against 0.053 E / (Ry Fy) (AISC 341-22; 0.038 E / Fy = 26.2 in 341-10, p. 53)."""
    _report, members = design
    assert members["BR-BC-3-C"].ratios["AISC 341 Wall (case 3)"] <= 1.0


def test_first_storey_columns_pass_the_capacity_design(design) -> None:  # type: ignore[no-untyped-def]
    _report, members = design
    assert members["C1-B-1"].status == "OK"


def test_capacity_design_amplification_is_pinned(design) -> None:  # type: ignore[no-untyped-def]
    report, members = design
    record = report.capacity_design[0]
    assert record.expected_force == pytest.approx(1.4 * 42.0 * 7.29, rel=1e-6)  # A500 Gr. B
    assert record.factor == pytest.approx(5.68, abs=0.01)  # the 6th-storey brace
    assert members["C1-C-1"].status == "OK"  # interior W12x96: as the book


def test_capacity_limited_column_and_beam_forces(frame) -> None:  # type: ignore[no-untyped-def]
    """Tables 2-8 and 2-9 (B/1, B/3) and pp. 58-60 (beams) by statics of the expected brace forces."""
    from opensees_studio.services import steel_design

    project, results = frame
    seen: list[dict] = []
    original = steel_design.capacity_field

    def spy(*args, **kwargs):  # type: ignore[no-untyped-def]
        out = original(*args, **kwargs)
        seen.append(out["N"])
        return out

    steel_design.capacity_field = spy
    try:
        steel_design.steel_frame_check(project, results, project.design)
    finally:
        steel_design.capacity_field = original
    ids = {e.name: e.id for e in project.elements}
    first, second = seen[0], seen[1]  # conditions 1 and 2 of the example, one direction
    assert first[ids["C1-B-1"]][0] == pytest.approx(647.0, rel=0.02)  # tension
    assert first[ids["C1-B-3"]][0] == pytest.approx(172.0, rel=0.02)
    assert second[ids["C1-B-1"]][0] == pytest.approx(368.0, rel=0.04)
    # Third floor (p. 58): Pu = 296 kips under condition 2; fifth floor (p. 60): 335 kips
    # at the right end of the right-hand beam under condition 1.
    assert max(abs(second[ids["B1-DE-2"]])) == pytest.approx(296.0, rel=0.01)
    assert max(abs(first[ids["B1-DE-4"]])) == pytest.approx(335.0, rel=0.01)
