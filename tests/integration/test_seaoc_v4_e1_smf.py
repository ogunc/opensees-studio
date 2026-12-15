"""SEAOC 2012 IBC SSDM Vol. 4, Design Example 1 (steel SMF): the program against the manual.

The book values are the manual's (page numbers of Vol. 4). What agrees is
asserted against them; what the program computes differently is pinned as an
``xfail`` with the reason, so the comparison in ``docs/validation/seaoc.md``
stays true and a fix shows up as an unexpected pass.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.equivalent_lateral import equivalent_lateral_forces
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.steel_design import steel_frame_check
from opensees_studio.services.storey_checks import storey_checks

SEAOC = Path(__file__).resolve().parents[2] / "examples"

#: Table 1-4 (p. 9): storey forces from the second floor to the roof, kips.
BOOK_FORCES = (27.0, 62.0, 101.0, 142.0, 185.0, 114.0)


@pytest.fixture(scope="module")
def building():  # type: ignore[no-untyped-def]
    project = load_project(SEAOC / "seaoc_v4_e1_smf.osmodel")
    runner = OpenSeesRunner(project)
    return project, {case.id: runner.run(case) for case in project.analyses}


@pytest.fixture(scope="module")
def line1():  # type: ignore[no-untyped-def]
    project = load_project(SEAOC / "seaoc_v4_e1_smf_line1.osmodel")
    runner = OpenSeesRunner(project)
    results = {case.id: runner.run(case) for case in project.analyses}
    return project, steel_frame_check(project, results, project.design)


def _named(project, prefix: str) -> dict[str, int]:  # type: ignore[no-untyped-def]
    return {e.name: e.id for e in project.elements if e.name.startswith(prefix)}


def test_equivalent_lateral_force_matches_table_1_4() -> None:
    from examples.seaoc_v4_e1_smf import TA, elf_parameters

    project = load_project(SEAOC / "seaoc_v4_e1_smf.osmodel")
    result = equivalent_lateral_forces(project, 0, elf_parameters(TA))
    assert result.total_weight == pytest.approx(7231.0, abs=0.5)  # Table 1-4
    assert result.coefficient == pytest.approx(0.087, abs=5e-4)  # p. 8, Eq. 12.8-3
    assert result.base_shear == pytest.approx(631.0, abs=1.0)  # p. 8
    assert "k = 1.18" in result.notes[0]  # p. 10
    forces = [level.force for level in result.levels]
    assert forces == pytest.approx(BOOK_FORCES, abs=1.0)  # rounded in the book


def test_periods_of_the_model(building) -> None:  # type: ignore[no-untyped-def]
    """The published sizes give a stiffer building than the manual's model (Tx 1.35 s, Ty 1.64 s, p. 13).

    The manual does not give the frames on lines A and F ("vary", p. 2) nor
    its model; its own drift table (Table 1-9) gives Tx = 1.35 s by Rayleigh,
    so its model is about 2.3 times as flexible as the frames of Figure 1-2.
    """
    project, results = building
    modal = next(c for c in project.analyses if c.name == "Modal")
    periods = [2.0 * math.pi / math.sqrt(v) for v in results[modal.id].eigenvalues[:2]]
    assert periods == pytest.approx([1.073, 0.889], abs=0.002)  # Y, then X
    assert periods[0] < 1.64 and periods[1] < 1.35


def test_seismic_member_forces_are_close_to_the_example(building) -> None:  # type: ignore[no-untyped-def]
    """pp. 17 and 21: the forces of the manual's model under the design ELF (V = 631 kips)."""
    import numpy as np

    project, results = building
    case = next(c for c in project.analyses if c.name == "EQ X +e")
    forces = results[case.id].element_forces
    ids = {e.name: e.id for e in project.elements}
    column = np.atleast_2d(forces[ids["C1-C1-4"]])[-1]
    assert abs(column[2]) == pytest.approx(66.0, rel=0.02)  # Vseis
    assert max(abs(column[4]), abs(column[10])) == pytest.approx(5559.0, rel=0.10)  # Mseis
    beam = np.atleast_2d(forces[ids["B1-CD-4"]])[-1]
    face = abs(beam[4]) - abs(beam[2]) * 33.9 / 2.0  # W33x221: dc = 33.9 in
    assert face == pytest.approx(3208.0, rel=0.10)


def test_a_uniformly_softer_model_gives_the_example_periods(building) -> None:  # type: ignore[no-untyped-def]
    """E / 2.3 in every member reproduces Tx = 1.35 s and Ty = 1.64 s (p. 13)."""
    project, _results = building
    softer = project.model_copy(
        update={"sections": [s.model_copy(update={"E": s.E / 2.3}) for s in project.sections]}
    )
    modal = next(c for c in softer.analyses if c.name == "Modal")
    values = OpenSeesRunner(softer).run(modal).eigenvalues[:2]
    periods = [2.0 * math.pi / math.sqrt(v) for v in values]
    assert periods == pytest.approx([1.64, 1.35], abs=0.015)


def test_storey_checks_agree_with_the_example(building) -> None:  # type: ignore[no-untyped-def]
    project, results = building
    checks = storey_checks(project, results)
    assert checks is not None
    for d in checks.directions:
        # No torsional irregularity (p. 6), ρ = 1 (p. 9), P-delta not needed
        # (θ < 0.10 and θmax = 0.5 / Cd = 0.091, p. 14), drift ratio < 0.020.
        assert max(row.torsion_ratio or 0.0 for row in d.rows) < 1.2
        assert d.redundancy == 1.0
        assert max(row.theta for row in d.rows) < 0.10
        assert d.theta_limit == pytest.approx(0.5 / 5.5, abs=1e-4)
        assert max(5.5 * row.drift / row.height for row in d.rows) < 0.020


def test_rbs_geometry_and_probable_moment(line1) -> None:  # type: ignore[no-untyped-def]
    project, report = line1
    beam = _named(project, "B1-CD-4")["B1-CD-4"]
    rbs = next(c for c in report.connections if c.beam_element_id == beam)
    assert rbs.sh == pytest.approx(19.0)  # p. 22
    assert rbs.z_rbs == pytest.approx(298.0, rel=2e-3)  # Eq. 5.8-4
    assert rbs.mpr == pytest.approx(18_849.0, rel=2e-3)  # Cpr = 1.15, Ry = 1.1
    assert rbs.mpe == pytest.approx(24_035.0, rel=1e-4)  # p. 24
    assert rbs.shear_capacity == pytest.approx(559.0, abs=0.5)  # φVn, p. 20
    assert rbs.span_ratio > 7.0  # AISC 358 5.3 clear span to depth


@pytest.mark.xfail(
    strict=True,
    reason="Vh = 2 Mpr / (L - 2 Sh) uses the centre-line span; AISC 358 Eq. 5.8-9 "
    "takes the hinges' distance L - dc - 2 Sh and adds the gravity shear (VRBS = 140 kips, p. 23)",
)
def test_rbs_shear_at_the_hinge(line1) -> None:  # type: ignore[no-untyped-def]
    project, report = line1
    beam = _named(project, "B1-CD-4")["B1-CD-4"]
    rbs = next(c for c in report.connections if c.beam_element_id == beam)
    assert rbs.vh == pytest.approx(140.0, rel=0.03)
    assert rbs.mf == pytest.approx(21_509.0, rel=0.01)


def _joint(project, report, name: str):  # type: ignore[no-untyped-def]
    node = next(n.id for n in project.nodes if n.name == name)
    return next(j for j in report.joints if j.node_id == node)


def test_continuity_plates_are_required(line1) -> None:  # type: ignore[no-untyped-def]
    project, report = line1
    joint = _joint(project, report, "C1-4")
    assert joint.continuity_tcf == pytest.approx(1.28)  # W33x221, p. 25
    assert joint.continuity_required  # tcf = 1.28 < 1.74 in (AISC 341-10 E3-8)


def test_strong_column_weak_beam(line1) -> None:  # type: ignore[no-untyped-def]
    """2.03 in the manual (p. 30), which projects the column moments to the beam centre line."""
    project, report = line1
    joint = _joint(project, report, "C1-4")
    assert joint.status == "OK"
    assert 1.0 < joint.ratio < 2.03


@pytest.mark.xfail(
    strict=True,
    reason="the panel zone demand comes from the analysis moments; AISC 341 E3.6e takes the "
    "face moments Mf projected from Mpr (Ru = 1034 kips, p. 28) and φv = 1.0 (φRv = 870 kips)",
)
def test_panel_zone(line1) -> None:  # type: ignore[no-untyped-def]
    project, report = line1
    joint = _joint(project, report, "C1-4")
    assert joint.panel_capacity == pytest.approx(870.0, rel=0.01)
    assert joint.panel_demand == pytest.approx(1034.0, rel=0.05)
    assert joint.panel_status == "NG"  # the manual adds doubler plates
