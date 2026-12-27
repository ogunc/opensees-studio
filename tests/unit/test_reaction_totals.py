"""Reaction totals: ΣF and ΣM about the origin per case, and combined by each rule."""

from __future__ import annotations

import numpy as np
import pytest

from opensees_studio.core import Node, Project
from opensees_studio.core.analysis import StaticCase
from opensees_studio.core.combinations import CombinationTerm, LoadCombination
from opensees_studio.services.reaction_totals import (
    case_rows,
    combination_rows,
    reaction_totals,
    spectrum_totals,
    static_totals,
)
from opensees_studio.services.results import ResponseSpectrumResults, StaticResults
from opensees_studio.services.spectrum import ModeContribution
from opensees_studio.services.summary_tables import reaction_totals_table

FIXED = (True,) * 6


def _project() -> Project:
    return Project(
        ndm=3,
        ndf=6,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=FIXED),
            Node(id=2, coords=(6.0, 0.0, 0.0), restraint=FIXED),
            Node(id=3, coords=(3.0, 2.0, 4.0)),
        ],
        analyses=[
            StaticCase(id=1, name="DEAD", pattern_ids=[1]),
            StaticCase(id=2, name="WIND", pattern_ids=[2]),
        ],
    )


def _static(case_id: int, r1: list[float], r2: list[float], free: list[float]) -> StaticResults:
    return StaticResults(
        case_id=case_id,
        case_name="",
        n_steps=1,
        node_disp={n: np.zeros((1, 6)) for n in (1, 2, 3)},
        node_reaction={
            1: np.array([r1]),
            2: np.array([r2]),
            # A free joint's "reaction" (a constraint force) is not a support.
            3: np.array([free]),
        },
        element_forces={},
    )


DEAD = _static(1, [0, 0, 50, 0, 0, 0], [0, 0, 70, 0, 0, 0], [9, 9, 9, 9, 9, 9])
WIND = _static(2, [-10, 0, -5, 0, 0, 0], [-10, 0, 5, 0, 0, 0], [0, 0, 0, 0, 0, 0])


def test_the_totals_of_a_case_add_the_supports_and_take_moments_about_the_origin() -> None:
    total = static_totals(_project(), DEAD)
    # Fz 50 at x = 0 and 70 at x = 6: My = z Fx - x Fz = -420.
    np.testing.assert_allclose(total, [0, 0, 120, 0, -420, 0])


def test_a_spring_counts_as_a_support() -> None:
    project = _project()
    project.nodes[2] = Node(id=3, coords=(3.0, 2.0, 4.0), spring=(0, 0, 1000.0, 0, 0, 0))
    results = _static(1, [0] * 6, [0] * 6, [0] * 6)
    results.node_disp[3] = np.array([[0, 0, -0.01, 0, 0, 0]])
    total = static_totals(project, results)
    # 10 up at (3, 2, 4): Mx = y Fz = 20, My = -x Fz = -30.
    np.testing.assert_allclose(total, [0, 0, 10, 20, -30, 0])


def test_the_springs_of_a_restrained_joint_count_once() -> None:
    """Its recorded reaction already carries the spring (a footing: X and Y fixed, Z sprung)."""
    project = _project()
    foot = project.nodes[0]
    project.nodes[0] = foot.model_copy(update={"spring": (0.0, 0.0, 1000.0, 0.0, 0.0, 0.0)})
    results = _static(1, [0, 0, 50, 0, 0, 0], [0, 0, 70, 0, 0, 0], [0] * 6)
    results.node_disp[foot.id] = np.array([[0, 0, -0.05, 0, 0, 0]])
    np.testing.assert_allclose(static_totals(project, results), [0, 0, 120, 0, -420, 0])


def test_a_linear_add_sums_the_totals_of_its_cases() -> None:
    project = _project()
    project.combinations.append(
        LoadCombination(
            id=1,
            name="1.2D+W",
            terms=[CombinationTerm(ref_id=1, factor=1.2), CombinationTerm(ref_id=2)],
        )
    )
    (row,) = combination_rows(project, 1, {1: DEAD, 2: WIND})
    assert row.bound == ""
    expected = 1.2 * static_totals(project, DEAD) + static_totals(project, WIND)
    np.testing.assert_allclose(row.values, expected)


def test_an_envelope_takes_the_extreme_total_of_its_terms_and_names_it() -> None:
    project = _project()
    project.combinations.append(
        LoadCombination(
            id=1,
            name="ENV",
            combination_type="Envelope",
            terms=[CombinationTerm(ref_id=1), CombinationTerm(ref_id=2)],
        )
    )
    high, low = combination_rows(project, 1, {1: DEAD, 2: WIND})
    assert (high.bound, low.bound) == ("Max", "Min")
    # Fx: DEAD 0, WIND -20; Fz: DEAD 120, WIND 0. Not a sum of joint extremes.
    assert high.values[0] == pytest.approx(0.0) and low.values[0] == pytest.approx(-20.0)
    assert high.values[2] == pytest.approx(120.0) and low.values[2] == pytest.approx(0.0)
    assert high.governing[2] == "DEAD" and low.governing[0] == "WIND"


def test_a_spectrum_case_combines_its_totals_mode_by_mode() -> None:
    project = Project(
        ndm=3,
        ndf=6,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=FIXED),
            Node(id=2, coords=(0.0, 0.0, 3.0), mass=(2.0, 2.0, 0, 0, 0, 0)),
        ],
    )
    modes = [
        ModeContribution(1, 1.0, 1.0, 2.0, 1.0, 1.0, 1.0, 1.0, {2: np.array([0.3, 0, 0])}),
        ModeContribution(2, 0.5, 2.0, 4.0, 1.0, 1.0, 1.0, 1.0, {2: np.array([-0.1, 0, 0])}),
    ]
    results = ResponseSpectrumResults(
        case_id=7, case_name="RS X", direction=1, combination="SRSS", modes=modes
    )
    peaks = spectrum_totals(project, results)
    assert peaks is not None
    # Base shear per mode: w² m u = 4·2·0.3 = 2.4 and 16·2·0.1 = 3.2; SRSS 4.0.
    assert peaks[0] == pytest.approx(4.0)
    assert peaks[4] == pytest.approx(12.0)  # the overturning moment, 3 m above the origin
    high, low = case_rows(project, results)
    assert (high.values[0], low.values[0]) == (pytest.approx(4.0), pytest.approx(-4.0))


def test_a_combination_whose_cases_have_not_run_is_left_out_and_named() -> None:
    project = _project()
    project.combinations.append(
        LoadCombination(
            id=1, name="D+W", terms=[CombinationTerm(ref_id=1), CombinationTerm(ref_id=2)]
        )
    )
    totals = reaction_totals(project, {1: DEAD})
    assert [r.name for r in totals.rows] == ["DEAD"]
    assert any("D+W" in note for note in totals.notes)


def test_a_2d_table_has_fx_fz_and_my_only() -> None:
    project = Project(ndm=2, ndf=3, nodes=[Node(id=1, coords=(1.0, 0.0, 0.0), restraint=FIXED)])
    results = StaticResults(
        case_id=1,
        case_name="DEAD",
        n_steps=1,
        node_disp={1: np.zeros((1, 3))},
        node_reaction={1: np.array([[2.0, 10.0, 0.5]])},
        element_forces={},
    )
    table = reaction_totals_table(project, case_rows(project, results))
    assert table.columns[3:] == ["Fx [N]", "Fz [N]", "My [N·m]"]
    # My about the origin: the joint's own 0.5, plus z Fx - x Fz = -10.
    assert table.rows[0][3:] == [2.0, 10.0, pytest.approx(-9.5)]
