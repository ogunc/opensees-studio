"""Cases and combinations a run or a design leaves out: empty, or equal to another."""

from __future__ import annotations

from opensees_studio.core import Project
from opensees_studio.core.analysis import ModalCase, StaticCase
from opensees_studio.core.code_combinations import generate_for_code
from opensees_studio.core.combination_pruning import (
    describe_skip,
    effective_project,
    pattern_has_loads,
    prune,
    skip_reason,
)
from opensees_studio.core.combinations import (
    CombinationTerm,
    LoadCombination,
    required_case_ids,
)
from opensees_studio.core.geometry.node import Node
from opensees_studio.core.loads import (
    ImposedDisplacement,
    LinearTimeSeries,
    NodalLoad,
    PlainLoadPattern,
    UniformElementLoad,
)

DEAD, LIVE, WIND, EQ = 1, 2, 3, 4


def _pattern(pid: int, *, load: float = 0.0, self_weight: float = 0.0) -> PlainLoadPattern:
    return PlainLoadPattern(
        id=pid,
        time_series_id=1,
        nodal_loads=[NodalLoad(node_id=2, forces=(0.0, 0.0, -load, 0.0, 0.0, 0.0))] if load else [],
        self_weight=self_weight,
    )


def _project(*, wind: float = 0.0, eq: float = 0.0) -> Project:
    """DEAD and LIVE loaded; WIND and EQ empty unless given a load."""
    return Project(
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True,) * 6),
            Node(id=2, coords=(0.0, 0.0, 3.0)),
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            _pattern(DEAD, self_weight=1.0),
            _pattern(LIVE, load=10.0),
            _pattern(WIND, load=wind),
            _pattern(EQ, load=eq),
        ],
        analyses=[
            StaticCase(id=DEAD, name="DEAD", pattern_ids=[DEAD]),
            StaticCase(id=LIVE, name="LIVE", pattern_ids=[LIVE]),
            StaticCase(id=WIND, name="WIND", pattern_ids=[WIND]),
            StaticCase(id=EQ, name="EQ", pattern_ids=[EQ]),
            ModalCase(id=9, name="Modal", n_modes=1),
        ],
    )


def _with_code(project: Project, code: str) -> Project:
    roles = {"D": [DEAD], "L": [LIVE], "W": [WIND], "E": [EQ]}
    names = {c.id: c.name for c in project.analyses}
    generated = generate_for_code(code, roles, case_names=names)
    combos = [LoadCombination(id=i, name=g.name, terms=g.terms) for i, g in enumerate(generated, 1)]
    envelope = LoadCombination(
        id=len(combos) + 1,
        name="envelope",
        combination_type="Envelope",
        terms=[CombinationTerm(source="combination", ref_id=c.id) for c in combos],
    )
    return project.model_copy(update={"combinations": [*combos, envelope]})


def test_a_pattern_with_only_zero_loads_is_unloaded() -> None:
    assert not pattern_has_loads(PlainLoadPattern(id=1, time_series_id=1))
    assert not pattern_has_loads(
        PlainLoadPattern(
            id=1,
            time_series_id=1,
            element_loads=[UniformElementLoad(element_id=3)],
            imposed_displacements=[ImposedDisplacement(node_id=2, dof=1, value=0.0)],
        )
    )
    assert pattern_has_loads(_pattern(1, self_weight=1.0))
    assert pattern_has_loads(_pattern(1, load=1.0))
    assert pattern_has_loads(
        PlainLoadPattern(
            id=1,
            time_series_id=1,
            imposed_displacements=[ImposedDisplacement(node_id=2, dof=1, value=0.01)],
        )
    )


def test_a_model_with_every_load_present_leaves_nothing_out() -> None:
    project = _with_code(_project(wind=1.0, eq=1.0), "rnc07")
    pruning = prune(project)
    assert not pruning
    assert effective_project(project, pruning) is project


def test_empty_cases_and_the_combinations_they_empty_or_repeat_are_left_out() -> None:
    project = _with_code(_project(), "rnc07")
    pruning = prune(project)
    names = {c.id: c.name for c in project.combinations}

    assert pruning.empty_cases == {WIND, EQ}
    assert not pruning.case_twins
    kept = [names[c] for c in names if c not in pruning.skipped_combinations]
    # 1.4D, 1.2D+1.6L, 1.2D+L (what the wind and earthquake rows leave) and 0.9D
    # stay once each; the envelope still has members.
    assert len(kept) == 5
    assert "envelope" in kept
    # A combination with a sign or a different factor is never a twin.
    for twin, original in pruning.combination_twins.items():
        a = {(t.ref_id, t.factor) for t in project.combination(twin).terms if t.ref_id < WIND}
        b = {(t.ref_id, t.factor) for t in project.combination(original).terms if t.ref_id < WIND}
        assert a == b
    reason = skip_reason(project, pruning, "case", WIND)
    assert reason == ("empty", "")
    assert describe_skip(reason, "case") == "no loads"


def test_the_effective_project_needs_only_the_cases_that_run() -> None:
    project = _with_code(_project(), "rnc07")
    pruning = prune(project)
    effective = effective_project(project, pruning)
    envelope = effective.combinations[-1]
    assert required_case_ids(effective, envelope.id) == [DEAD, LIVE]
    # The envelope reads each kept combination once.
    refs = [t.ref_id for t in envelope.terms]
    assert len(refs) == len(set(refs))
    assert not set(refs) & pruning.skipped_combinations
    # The project itself is untouched.
    assert required_case_ids(project, project.combinations[-1].id) == [DEAD, LIVE, WIND, EQ]


def test_the_same_factors_written_twice_are_kept() -> None:
    project = _project(wind=1.0, eq=1.0)
    uls = LoadCombination(id=1, name="ULS G", terms=[CombinationTerm(ref_id=DEAD)])
    sls = LoadCombination(id=2, name="SLS quasi G", terms=[CombinationTerm(ref_id=DEAD)])
    project = project.model_copy(update={"combinations": [uls, sls]})
    assert not prune(project)


def test_plus_and_minus_earthquake_stay_apart() -> None:
    project = _with_code(_project(eq=1.0), "rnc07")
    pruning = prune(project)
    for twin, original in pruning.combination_twins.items():
        signs = {t.factor > 0 for t in project.combination(original).terms if t.ref_id == EQ}
        twin_signs = {t.factor > 0 for t in project.combination(twin).terms if t.ref_id == EQ}
        assert signs == twin_signs


def test_a_per_combination_case_with_an_empty_pattern_is_a_twin() -> None:
    project = _project()
    project = project.model_copy(
        update={
            "analyses": [
                *project.analyses,
                StaticCase(
                    id=20,
                    name="1.2D+1.6L",
                    pattern_ids=[DEAD, LIVE],
                    pattern_factors=[1.2, 1.6],
                    p_delta=True,
                ),
                StaticCase(
                    id=21,
                    name="1.2D+1.6L+0.5W",
                    pattern_ids=[DEAD, LIVE, WIND],
                    pattern_factors=[1.2, 1.6, 0.5],
                    p_delta=True,
                ),
                StaticCase(
                    id=22,
                    name="1.2D+1.6L linear",
                    pattern_ids=[DEAD, LIVE],
                    pattern_factors=[1.2, 1.6],
                ),
            ]
        }
    )
    pruning = prune(project)
    assert pruning.case_twins == {21: 20}
    assert skip_reason(project, pruning, "case", 21) == ("twin", "1.2D+1.6L")


def test_a_case_another_starts_from_is_never_left_out() -> None:
    project = _project()
    project = project.model_copy(
        update={
            "analyses": [
                *project.analyses,
                StaticCase(id=30, name="after wind", pattern_ids=[DEAD], preload_case_ids=[WIND]),
            ]
        }
    )
    assert WIND not in prune(project).empty_cases


def test_en1990_wind_row_with_no_wind_equals_the_row_without_it() -> None:
    project = _project()
    roles = {"D": [DEAD], "L": [LIVE], "W": [WIND]}
    generated = generate_for_code("en1990", roles, case_names={WIND: "WIND"})
    combos = [LoadCombination(id=i, name=g.name, terms=g.terms) for i, g in enumerate(generated, 1)]
    project = project.model_copy(update={"combinations": combos})
    pruning = prune(project)
    by_name = {c.name: c.id for c in combos}
    twin = pruning.combination_twins[by_name["ULS 1.35G+1.5Q+0.9W"]]
    assert project.combination(twin).name == "ULS 1.35G+1.5Q"
    twin = pruning.combination_twins[by_name["SLS char G+Q+0.6W"]]
    assert project.combination(twin).name == "SLS char G+Q"
    assert by_name["SLS char G+Q"] not in pruning.skipped_combinations


def test_an_envelope_keeps_the_zero_of_an_empty_case() -> None:
    """``Envelope(D, W)`` with no wind is ``max(D, 0)``, ``min(D, 0)``: W is computed."""
    project = _project()
    wind_only = LoadCombination(id=1, name="W", terms=[CombinationTerm(source="case", ref_id=WIND)])
    direct = LoadCombination(
        id=2,
        name="env direct",
        combination_type="Envelope",
        terms=[
            CombinationTerm(source="case", ref_id=DEAD),
            CombinationTerm(source="case", ref_id=EQ),
        ],
    )
    nested = LoadCombination(
        id=3,
        name="env nested",
        combination_type="Envelope",
        terms=[
            CombinationTerm(source="case", ref_id=DEAD),
            CombinationTerm(source="combination", ref_id=1),
        ],
    )
    pruning = prune(project.model_copy(update={"combinations": [wind_only, direct, nested]}))
    assert pruning.empty_cases == set()
    assert not pruning.skipped_combinations
    # Without an envelope reading them, the same empty cases are still left out.
    linear = LoadCombination(
        id=4, name="D+W", terms=[CombinationTerm(source="case", ref_id=DEAD), *wind_only.terms]
    )
    assert prune(project.model_copy(update={"combinations": [linear]})).empty_cases == {WIND, EQ}
