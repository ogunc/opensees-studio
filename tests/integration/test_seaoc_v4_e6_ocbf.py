"""SEAOC 2012 IBC SSDM Vol. 4, Design Example 6 (multi-panel OCBF): the program against the manual.

The book values are the manual's (page numbers of Vol. 4). What agrees is
asserted against them; what differs is pinned as an ``xfail`` with the reason.
See ``docs/validation/seaoc.md``.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import UnitSystem
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.design.aisc360 import Steel, compression
from opensees_studio.core.design.settings_base import DesignLoadSet
from opensees_studio.core.equivalent_lateral import equivalent_lateral_forces
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.steel_design import shape_in_units, steel_frame_check

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
FT = 12.0
#: Table 6-3 (p. 208): elastic displacement δxe at the panel points, in.
BOOK_DISPLACEMENTS = (0.7, 1.5, 2.58)
LEVELS = ("P1", "P2", "Roof")
#: p. 196: Combination 5 and 7 with Omega0 (columns), and the cantilever analysis.
OMEGA_COMBINATIONS = (5, 6, 7)


def _run(project):  # type: ignore[no-untyped-def]
    runner = OpenSeesRunner(project)
    return {case.name: runner.run(case) for case in project.analyses}


@pytest.fixture(scope="module")
def frame():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "seaoc_v4_e6_ocbf.osmodel")
    return project, _run(project)


@pytest.fixture(scope="module")
def cantilever():  # type: ignore[no-untyped-def]
    """BF-1 with the critical panel's braces out (p. 205)."""
    project = load_project(EXAMPLES / "seaoc_v4_e6_ocbf_cantilever.osmodel")
    return project, _run(project)


def _id(items, name: str) -> int:  # type: ignore[no-untyped-def]
    return next(item.id for item in items if item.name == name)


def _forces(project, results, case: str, name: str) -> np.ndarray:  # type: ignore[no-untyped-def]
    return np.atleast_2d(results[case].element_forces[_id(project.elements, name)])[-1]


def _combined(project, results, combination: str, name: str) -> np.ndarray:  # type: ignore[no-untyped-def]
    combo = next(c for c in project.combinations if c.name == combination)
    cases = {c.id: c.name for c in project.analyses}
    return sum(t.factor * _forces(project, results, cases[t.ref_id], name) for t in combo.terms)


def _displacements(project, results, frame: str = "BF1") -> list[float]:  # type: ignore[no-untyped-def]
    eq = results["EQ"]
    return [
        float(np.atleast_2d(eq.node_disp[_id(project.nodes, f"{frame}-L-{level}")])[-1][0])
        for level in LEVELS
    ]


def _check(project, results, combinations):  # type: ignore[no-untyped-def]
    design = project.design.model_copy(
        update={"load_sets": [DesignLoadSet(source="combination", ref_id=c) for c in combinations]}
    )
    by_id = {c.id: results[c.name] for c in project.analyses}
    report = steel_frame_check(project, by_id, design)
    names = {e.id: e.name for e in project.elements}
    return {names[m.element_id]: m for m in report.members}, report


def test_base_shear_matches_p_196() -> None:
    from examples.seaoc_v4_e6_ocbf import elf_parameters

    project = load_project(EXAMPLES / "seaoc_v4_e6_ocbf.osmodel")
    result = equivalent_lateral_forces(project, 0, elf_parameters())
    # V = F SDS W / R = 545 kips (Eq. 12.14-11, p. 195) shared by four frames.
    assert result.coefficient == pytest.approx(1.0 / 3.25)
    assert result.base_shear == pytest.approx(545.0 / 4.0, rel=0.002)  # 136.2 kips, p. 196


def test_brace_forces_match_p_197(frame) -> None:  # type: ignore[no-untyped-def]
    project, results = frame
    for panel in (1, 2, 3):
        for brace in ("a1", "b1"):
            force = abs(_forces(project, results, "EQ", f"BF1-BR-{panel}{brace}")[0])
            # 68.1 sqrt(2) = 96.3 kips; the continuous columns take a little shear.
            assert force == pytest.approx(96.3, rel=0.035), (panel, brace)


def test_column_axial_forces_match_p_198(frame) -> None:  # type: ignore[no-untyped-def]
    project, results = frame

    def reaction(case: str, node: str) -> float:
        return float(np.atleast_2d(results[case].node_reaction[_id(project.nodes, node)])[-1][1])

    def combined(name: str, node: str) -> float:
        combo = next(c for c in project.combinations if c.name == name)
        cases = {c.id: c.name for c in project.analyses}
        return sum(t.factor * reaction(cases[t.ref_id], node) for t in combo.terms)

    assert abs(reaction("EQ", "BF1-R-Base")) == pytest.approx(408.6, rel=0.002)
    assert combined("1.4D + 0.5L + 2QE", "BF1-R-Base") == pytest.approx(856.7, rel=0.002)
    assert combined("0.7D - 2QE", "BF1-R-Base") == pytest.approx(-798.4, rel=0.002)


def test_cantilever_column_matches_p_206(cantilever) -> None:  # type: ignore[no-untyped-def]
    project, results = cantilever
    combination = "1.4(D + SW) + 0.5L + 2QE"
    top = _combined(project, results, combination, "BF1-CP-CR-3")
    assert abs(top[0]) == pytest.approx(46.0, rel=0.02)
    assert abs(top[2]) / FT == pytest.approx(2750.0, rel=0.015)
    # "only 200 k-ft" lower down: 244 kip-ft at the first panel point in the program.
    below = _combined(project, results, combination, "BF1-CP-CL-1")
    assert abs(below[5]) / FT == pytest.approx(244.0, abs=3.0)


def test_strengths_match_pp_198_to_206(frame) -> None:  # type: ignore[no-untyped-def]
    project, results = frame
    members, _report = _check(project, results, (1, 2, 3, 4))
    # Top-panel brace, HSS 3/8: Pu = 96.3 kips against φcPn = 114.4 kips (p. 198).
    assert members["BF1-BR-3a1"].ratios["Compression"] == pytest.approx(96.3 / 114.4, rel=0.02)
    beam = {c.name: c.capacity for c in members["BF1-B-1"].checks}
    assert beam["Major flexure"] / FT == pytest.approx(54.6, rel=0.01)  # p. 202


def test_column_with_overstrength_matches_p_206(cantilever) -> None:  # type: ignore[no-untyped-def]
    project, results = cantilever
    members, _report = _check(project, results, OMEGA_COMBINATIONS)
    column = members["BF1-CP-CR-3"]
    capacity = {c.name: c.capacity for c in column.checks}
    assert capacity["Major flexure"] / FT == pytest.approx(2820.0, rel=0.005)
    assert column.ratios["P-M interaction"] == pytest.approx(0.99, abs=0.02)  # H1-1b


def test_column_compression_strength(cantilever) -> None:  # type: ignore[no-untyped-def]
    project, results = cantilever
    members, _report = _check(project, results, OMEGA_COMBINATIONS)
    capacity = {c.name: c.capacity for c in members["BF1-CP-CR-3"].checks}
    # The program takes the panel points (20 ft) as the out-of-plane bracing:
    # the weak axis governs.
    assert capacity["Compression"] == pytest.approx(1984.0, rel=0.005)
    # The manual's 2530 kips is the strong axis alone (KL = 40 ft, p. 206), which
    # governs once the weak axis is braced at 10.8 ft or less.
    steel = Steel(Fy=50.0, E=29000.0, G=11200.0, Fu=65.0)
    shape = shape_in_units("W30X211", UnitSystem.US_IN_KIP)
    strong = compression(shape, steel, "LRFD", length_x=40.0 * FT, length_y=10.0 * FT)
    assert strong.available == pytest.approx(2530.0, rel=0.005)


@pytest.mark.xfail(
    strict=True,
    reason="the program applies the V / inverted-V slenderness limit of AISC 341 F1.5b, "
    "4 sqrt(E/Fy) = 100, to every OCBF brace (its note says so, conservative); these are X "
    "braces, which the manual checks against KL/r < 200 only (p. 198): KL/r = 101 to 105",
)
def test_x_braces_pass_the_ocbf_slenderness_check(frame) -> None:  # type: ignore[no-untyped-def]
    project, results = frame
    members, _report = _check(project, results, (1, 2, 3, 4))
    assert members["BF1-BR-3a1"].ratios["OCBF brace slenderness (F1.5b)"] <= 1.0


def test_displacements_are_pinned(frame) -> None:  # type: ignore[no-untyped-def]
    project, results = frame
    assert _displacements(project, results) == pytest.approx([0.280, 0.628, 1.061], abs=0.005)


@pytest.mark.xfail(
    strict=True,
    reason="with both braces of each X the frame is 2.4 times stiffer than Table 6-3; the "
    "manual's displacements are those of the frame with the compression braces left out (and "
    "the preliminary W21x111 columns turned weak axis), see the next test",
)
def test_displacements_match_table_6_3(frame) -> None:  # type: ignore[no-untyped-def]
    project, results = frame
    assert _displacements(project, results) == pytest.approx(BOOK_DISPLACEMENTS, rel=0.10)


def test_table_6_3_is_the_frame_without_compression_braces(frame) -> None:  # type: ignore[no-untyped-def]
    """Leave out the brace of each X in compression under +EQ and turn W21x111 weak axis."""
    project, _results = frame
    elements = [
        e for e in project.elements if not ("-BR-" in e.name and e.name[-2:] in ("b1", "b2"))
    ]
    tension_only = project.model_copy(update={"elements": elements})
    results = _run(tension_only)
    assert _displacements(tension_only, results) == pytest.approx([0.682, 1.407, 2.199], abs=0.005)
    # p. 201: the beams then carry the 136.2 kips from one tension brace to the next.
    beam = abs(_forces(tension_only, results, "EQ", "BF1-B-1")[0])
    assert beam == pytest.approx(136.2, rel=0.02)

    shape = get_shape("W21X111")
    column_id = _id(project.sections, "W30X211")
    weak = shape_to_elastic_section(
        shape,
        elastic_modulus=29000.0,
        shear_modulus=11200.0,
        section_id=column_id,
        name="W21X111",
        units=UnitSystem.US_IN_KIP,
        ndm=2,
    ).model_copy(update={"Iz": shape.iy})
    sections = [weak if s.id == column_id else s for s in project.sections]
    preliminary = tension_only.model_copy(update={"sections": sections})
    displacements = _displacements(preliminary, _run(preliminary))
    assert displacements == pytest.approx(BOOK_DISPLACEMENTS, rel=0.05)
