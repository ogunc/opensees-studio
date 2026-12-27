"""SEAOC 2012 IBC SSDM Vol. 3, Design Example 2: wall with coupling beams.

The wide-column model of ``examples/seaoc_v3_e2_coupled_wall`` against
Figure 2-2 (p. 31, the manual's ETABS model, not published) and the coupling
beam design of Table 2-1 (p. 33) and Part 9.4 (pp. 66-67).
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.services import load_project
from opensees_studio.services.concrete_walls import concrete_wall_check
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "seaoc_v3_e2_coupled_wall.osmodel"

#: Figure 2-2: storey displacements under QE, in.
BOOK_DISPLACEMENTS = {"3rd": 0.358, "4th": 0.556, "5th": 0.912, "6th": 1.30, "Roof": 1.66}
#: Table 2-1: Vu of each coupling beam, kips.
BOOK_SHEAR = {
    "C-D Roof": 151.0,
    "C-D 6th": 325.0,
    "C-D 5th": 447.0,
    "C-D 4th": 211.0,
    "C-D 3rd": 180.0,
    "C-D 2nd": 285.0,
    "D-E 4th": 319.0,
    "D-E 3rd": 454.0,
    "D-E 2nd": 406.0,
}
#: Table 2-1: φVn with φ = 0.75, kips.
BOOK_PHI_VN = {
    "C-D Roof": 175.0,
    "C-D 6th": 345.0,
    "C-D 5th": 495.0,
    "C-D 4th": 221.0,
    "C-D 3rd": 221.0,
    "C-D 2nd": 288.0,
    "D-E 4th": 317.0,
    "D-E 3rd": 495.0,
    "D-E 2nd": 449.0,
}


@pytest.fixture(scope="module")
def solved():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    runner = OpenSeesRunner(project)
    results = {case.id: runner.run(case) for case in project.analyses}
    report = concrete_wall_check(project, results, project.design)
    return project, results, {c.name: c for c in report.coupling}


def test_storey_displacements_are_figure_2_2(solved) -> None:  # type: ignore[no-untyped-def]
    """Within 8 % from the 3rd floor up (the 2nd floor is 23 % lower: 0.135 in vs 0.176)."""
    project, results, _beams = solved
    disp = results[1].node_disp
    for node in project.nodes:
        level = node.name.removeprefix("C ") if node.name else ""
        if level in BOOK_DISPLACEMENTS:
            ux = float(disp[node.id][-1][0])
            assert ux == pytest.approx(BOOK_DISPLACEMENTS[level], rel=0.08), level


def test_coupling_beam_shears_add_up_to_the_axial_force_of_pier_c(solved) -> None:  # type: ignore[no-untyped-def]
    """Σ Vu of the C-D beams is the earthquake axial force of pier C: 1600 kips in
    Figure 2-2, 1904 in the wide-column model (stiffer coupling, +19 %)."""
    _project, _results, beams = solved
    total = sum(b.vu for name, b in beams.items() if name.startswith("C-D"))
    assert sum(v for k, v in BOOK_SHEAR.items() if k.startswith("C-D")) == pytest.approx(1599.0)
    assert total == pytest.approx(1904.0, rel=0.01)


@pytest.mark.xfail(
    strict=True, reason="coupling beam shears depend on the model: ±25 %, roof +75 %"
)
def test_each_coupling_beam_shear_is_table_2_1(solved) -> None:  # type: ignore[no-untyped-def]
    _project, _results, beams = solved
    for name, vu in BOOK_SHEAR.items():
        assert beams[name].vu == pytest.approx(vu, rel=0.1), name


def test_diagonal_strength_is_table_2_1(solved) -> None:  # type: ignore[no-untyped-def]
    """2 Avd fy sin α of Table 2-1; φ is 0.85 by ACI 318-19 21.2.4.4, 0.75 in the manual."""
    _project, _results, beams = solved
    for name, book in BOOK_PHI_VN.items():
        beam = beams[name]
        assert beam.phi == 0.85
        assert 0.75 * beam.vn == pytest.approx(book, rel=0.01), name


def test_whole_section_confinement_is_part_9_4(solved) -> None:  # type: ignore[no-untyped-def]
    """#4 hoops at 4 in, 3 vertical and 16 (10) horizontal legs: Ash 0.336 and 2.83 in²."""
    _project, _results, beams = solved
    second = {c.name: c.ratio for c in beams["C-D 2nd"].checks}
    assert second["Confinement Ash, across the width"] == pytest.approx(0.336 / 0.6, abs=0.002)
    assert second["Confinement Ash, over the depth"] == pytest.approx(2.83 / 3.2, abs=0.003)
    for beam in beams.values():
        ratios = {c.name: c.ratio for c in beam.checks}
        assert ratios["Hoop spacing"] < 1.0
        assert ratios["Spacing of legs"] <= 1.0


def test_with_the_manuals_shears_every_beam_passes_with_phi_085(solved) -> None:  # type: ignore[no-untyped-def]
    """Table 2-1 has φVn / Vu ≥ 0.99 with φ = 0.75; with 0.85 every beam passes."""
    _project, _results, beams = solved
    for name, vu in BOOK_SHEAR.items():
        assert vu / beams[name].phi_vn < 1.0, name
