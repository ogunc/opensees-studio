"""An envelope names the case or combination that gives each maximum and minimum."""

from __future__ import annotations

import numpy as np

from opensees_studio.core import CombinationTerm, LoadCombination
from opensees_studio.core.reactions import envelope_reaction_rows
from opensees_studio.services.combination import combine_results
from opensees_studio.services.result_tables import combination_tables
from tests.unit.test_combinations import _cases_project, _static

A_FORCES = [1.0, 2.0, 3.0, -1.0, -2.0, 4.0]
B_FORCES = [5.0, -1.0, 0.0, -5.0, 1.0, -7.0]


def _project():  # type: ignore[no-untyped-def]
    project = _cases_project()
    project.nodes[0].restraint = (True,) * 6  # the support: only a support has a reaction row
    project.combinations.extend(
        [
            LoadCombination(id=1, name="1.2D", terms=[CombinationTerm(ref_id=1, factor=1.2)]),
            LoadCombination(id=2, name="1.6L", terms=[CombinationTerm(ref_id=2, factor=1.6)]),
            LoadCombination(
                id=3,
                name="ULS envelope",
                combination_type="Envelope",
                terms=[
                    CombinationTerm(source="combination", ref_id=1),
                    CombinationTerm(source="combination", ref_id=2),
                ],
            ),
            LoadCombination(
                id=4,
                name="Envelope of cases",
                combination_type="Envelope",
                terms=[CombinationTerm(ref_id=1), CombinationTerm(ref_id=2, factor=-1.0)],
            ),
            LoadCombination(
                id=5,
                name="Envelope of envelopes",
                combination_type="Envelope",
                terms=[
                    CombinationTerm(source="combination", ref_id=3),
                    CombinationTerm(source="combination", ref_id=1),
                ],
            ),
        ]
    )
    return project


def _results():  # type: ignore[no-untyped-def]
    a = _static(1, A_FORCES, [0.1, 0.2, 0.01])
    b = _static(2, B_FORCES, [0.3, -0.1, 0.0])
    return {1: a, 2: b}


def test_each_reaction_bound_names_the_combination_that_gives_it() -> None:
    project = _project()
    out = combine_results(project, 3, _results())
    # Reaction of node 1 is minus the displacement of node 2 in _static.
    # 1.2D: (-0.12, -0.24, -0.012); 1.6L: (-0.48, 0.16, 0.0).
    assert out.governing_of("max", "node_reaction", 1) == ["1.2D", "1.6L", "1.6L"]
    assert out.governing_of("min", "node_reaction", 1) == ["1.6L", "1.2D", "1.2D"]
    assert out.governing_of("max", "node_disp", 2) == ["1.6L", "1.2D", "1.2D"]


def test_a_linear_add_names_nothing() -> None:
    out = combine_results(_project(), 1, _results())
    assert out.governing == {}


def test_a_negative_factor_swaps_the_names_of_its_bounds_and_cases_are_named() -> None:
    out = combine_results(_project(), 4, _results())
    # DEAD (-0.1, -0.2, -0.01) against -LIVE (+0.3, -0.1, 0.0).
    assert out.governing_of("max", "node_reaction", 1) == ["LIVE", "LIVE", "LIVE"]
    assert out.governing_of("min", "node_reaction", 1) == ["DEAD", "DEAD", "DEAD"]


def test_an_envelope_of_envelopes_names_the_combination_underneath() -> None:
    out = combine_results(_project(), 5, _results())
    names = set(out.governing_of("max", "node_reaction", 1))
    names |= set(out.governing_of("min", "node_reaction", 1))
    assert names <= {"1.2D", "1.6L"}
    assert "ULS envelope" not in names


def test_the_reactions_of_an_envelope_are_a_max_and_a_min_row_per_node() -> None:
    project = _project()
    out = combine_results(project, 3, _results())
    rows = envelope_reaction_rows(
        project,
        out.max.node_reaction,
        out.min.node_reaction,
        out.governing["max"]["node_reaction"],
        out.governing["min"]["node_reaction"],
    )
    assert [(r.node_id, r.bound) for r in rows] == [(1, "Max"), (1, "Min")]
    # 2D: (Ux, Uz, Ry) becomes Fx, Fz and My.
    assert rows[0].governing == ("1.2D", "", "1.6L", "", "1.6L", "")
    assert rows[0].forces[0] == -0.12


def test_the_tables_add_a_from_column() -> None:
    project = _project()
    out = combine_results(project, 3, _results())
    tabs = dict(combination_tables(out, project))
    reactions = tabs["Reactions"]
    assert reactions.columns[-1].endswith(" from")
    assert reactions.rows[0][-3:] == ["1.2D", "1.6L", "1.6L"]
    forces = tabs["Element forces"]
    assert forces.columns[-2:] == ["Max from", "Min from"]
    by_component = {row[2]: row for row in forces.rows}
    # Every row names one of the two combinations for each bound, matching its value.
    for row in forces.rows:
        assert row[-2] in {"1.2D", "1.6L"} and row[-1] in {"1.2D", "1.6L"}
    assert by_component  # the element has rows
    # The displacements table stays as it was.
    assert not any(c.endswith(" from") for c in tabs["Displacements"].columns)


def test_the_element_force_names_follow_the_values() -> None:
    project = _project()
    out = combine_results(project, 3, _results())
    forces = dict(combination_tables(out, project))["Element forces"]
    # The table shows the axial force tension positive: N i is OpenSees' end-i force
    # with its sign turned (element_forces.AXIAL_SIGN).
    shown = np.array([-1.0 if row[2] == "N i" else 1.0 for row in forces.rows])
    a = 1.2 * np.array(A_FORCES) * shown
    b = 1.6 * np.array(B_FORCES) * shown
    for i, row in enumerate(forces.rows):
        hi, lo = row[4], row[5]
        if a[i] != b[i]:
            assert row[6] == ("1.2D" if np.isclose(hi, a[i]) else "1.6L")
            assert row[7] == ("1.2D" if np.isclose(lo, a[i]) else "1.6L")
