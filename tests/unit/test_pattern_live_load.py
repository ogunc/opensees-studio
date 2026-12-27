"""Pattern live load: bays, arrangements, loads, combinations; moments against coefficients."""

from __future__ import annotations

import pytest

from opensees_studio.core import CombinationTerm, LoadCombination, Project, StaticCase
from opensees_studio.core.design.live_load_model import (
    LiveLoadReduction,
    PatternLiveLoad,
    ReducibleLiveCase,
)
from opensees_studio.core.loads import NodalLoad, PlainLoadPattern, UniformElementLoad
from opensees_studio.core.pattern_live_load import (
    BayGrid,
    guessed_pattern_cases,
    pattern_envelopes,
    plan_pattern_live_load,
    stale_note,
    without_pattern_live_load,
)
from opensees_studio.services.live_load_reduction import reduced_fields
from opensees_studio.services.steel_design import default_load_sets, expand
from tests.unit.test_live_load_reduction import Model, building


def three_spans(length: float = 6.0) -> Project:
    """A beam on four columns, 12 N/mm of live load, with a dead case and combinations."""
    m = Model()
    for k in range(4):
        m.line((k * length, 0.0, 0.0), (k * length, 0.0, 3.0))
    beam = m.line(*((x * length / 2, 0.0, 3.0) for x in range(7)))
    project = m.project()
    project.load_patterns[0].element_loads[:] = [
        UniformElementLoad(element_id=e, wz=-12.0e3) for e in beam
    ]
    project.load_patterns.append(
        PlainLoadPattern(
            id=2,
            name="DEAD",
            time_series_id=1,
            element_loads=[UniformElementLoad(element_id=e, wz=-10.0e3) for e in beam],
        )
    )
    project.analyses += [
        StaticCase(id=2, name="DEAD", pattern_ids=[2]),
        StaticCase(id=3, name="WIND", pattern_ids=[2]),
    ]
    project.combinations += [
        LoadCombination(
            id=1,
            name="1.2D+1.6L",
            terms=[CombinationTerm(ref_id=2, factor=1.2), CombinationTerm(ref_id=1, factor=1.6)],
        ),
        LoadCombination(
            id=2,
            name="1.2D+L+W",
            terms=[CombinationTerm(ref_id=i, factor=f) for i, f in ((2, 1.2), (1, 1.0), (3, 1.0))],
        ),
    ]
    return project


def loaded(project: Project, case_id: int) -> set[int]:
    """Elements with load in the case's patterns."""
    case = next(c for c in project.analyses if c.id == case_id)
    patterns = {p.id: p for p in project.load_patterns}
    return {x.element_id for i in case.pattern_ids for x in patterns[i].element_loads}


def test_a_three_span_beam_gets_alternate_and_adjacent_spans() -> None:
    project = three_spans()
    plan = plan_pattern_live_load(project, PatternLiveLoad(case_ids=[1]))
    assert plan.bays == [(3.0, 3, 0)]
    plan.apply(project)
    spans = [{5, 6}, {7, 8}, {9, 10}]
    found = [loaded(project, i) for _n, i in plan.arrangements]
    # Odd spans, even span, and the pairs at each interior column (one pair is "odd spans").
    assert found == [
        spans[0] | spans[2],
        spans[1],
        spans[0] | spans[1],
        spans[1] | spans[2],
    ]


def test_the_envelope_takes_the_live_term_of_gravity_combinations_only() -> None:
    project = three_spans()
    plan = plan_pattern_live_load(project, PatternLiveLoad(case_ids=[1]))
    assert plan.changed == 1
    plan.apply(project)
    options = expand(project, "combination", 1)
    assert options[0] == {2: 1.2, 1: 1.6}  # the full live load stays, first
    assert len(options) == 5
    assert expand(project, "combination", 2) == [{2: 1.2, 1: 1.0, 3: 1.0}]
    # The envelope itself is no load set.
    assert {s.ref_id for s in default_load_sets(project)} == {1, 2}
    assert len(pattern_envelopes(project)) == 1
    everywhere = plan_pattern_live_load(project, PatternLiveLoad(case_ids=[1], lateral=True))
    assert everywhere.changed == 2


def test_planning_again_replaces_and_removing_gives_the_project_back() -> None:
    project = three_spans()
    before = project.model_dump_json()
    settings = PatternLiveLoad(case_ids=[1])
    plan_pattern_live_load(project, settings).apply(project)
    sizes = len(project.load_patterns), len(project.analyses), len(project.combinations)
    again = Project.model_validate_json(project.model_dump_json())
    assert stale_note(again) == ""
    plan_pattern_live_load(again, settings).apply(again)
    assert (len(again.load_patterns), len(again.analyses), len(again.combinations)) == sizes
    assert stale_note(again) == ""
    without_pattern_live_load(again).apply(again)
    assert again.design is not None
    again.design = None
    assert again.model_dump_json() == before


def test_a_change_of_the_live_load_or_the_combinations_is_noticed() -> None:
    project = three_spans()
    assert stale_note(project) == ""
    plan_pattern_live_load(project, PatternLiveLoad(case_ids=[1])).apply(project)
    project.load_patterns[0].element_loads[0] = UniformElementLoad(element_id=5, wz=-1.0)
    assert "Pattern Live Load" in stale_note(project)
    plan_pattern_live_load(project, PatternLiveLoad(case_ids=[1])).apply(project)
    assert stale_note(project) == ""
    project.combinations.append(
        LoadCombination(id=90, name="1.4L", terms=[CombinationTerm(ref_id=1, factor=1.4)])
    )
    assert "Pattern Live Load" in stale_note(project)


def test_floor_panels_alternate_in_both_directions_and_as_a_checkerboard() -> None:
    project, _names = building(2)
    grid = BayGrid(project)
    assert [(len(a.ids), len(b.ids)) for a, b in grid.levels.values()] == [(2, 2), (2, 2)]
    plan = plan_pattern_live_load(project, PatternLiveLoad(case_ids=[1], share=0.75))
    names = [n for n, _ in plan.arrangements]
    assert len(names) == 6
    assert sum("checkerboard" in n for n in names) == 2
    for name, case_id in plan.arrangements:
        case = next(c for c in plan.cases if c.id == case_id)
        pattern = next(p for p in plan.patterns if p.id == case.pattern_ids[0])
        assert len(pattern.floor_loads) == 4, name  # two panels of four, on two floors
        assert {x.value for x in pattern.floor_loads} == {0.75 * 2400.0}


def test_a_load_on_a_column_line_takes_the_mean_of_its_bays() -> None:
    project = three_spans()
    joint = next(n.id for n in project.nodes if n.coords == (6.0, 0.0, 3.0))
    project.load_patterns[0].nodal_loads[:] = [
        NodalLoad(node_id=joint, forces=(0.0, 0.0, -10.0, 0.0, 0.0, 0.0))
    ]
    plan = plan_pattern_live_load(project, PatternLiveLoad(case_ids=[1]))
    values = []
    for _name, case_id in plan.arrangements:
        case = next(c for c in plan.cases if c.id == case_id)
        pattern = next(p for p in plan.patterns if p.id == case.pattern_ids[0])
        values.append(pattern.nodal_loads[0].forces[2] if pattern.nodal_loads else 0.0)
    assert values == [-5.0, -5.0, -10.0, -5.0]


def test_cantilevers_are_bays_and_columns_out_of_line_are_not() -> None:
    m = Model()
    for x in (0.0, 6.0, 12.3):
        m.line((x, 0.0, 0.0), (x, 0.0, 3.0))
    m.line(*((x, 0.0, 3.0) for x in (-2.0, 0.0, 6.0, 12.3, 14.0)))
    for x in (0.0, 6.0, 12.0):
        m.line((x, 5.0, 0.0), (x, 5.0, 3.0))
    m.line(*((x, 5.0, 3.0) for x in (0.0, 6.0, 12.0)))
    (bays, _y) = BayGrid(m.project()).levels[3.0]
    assert bays.ids == [0, 1, 2, 3]


def test_a_rotated_plan_has_the_same_bays() -> None:
    import math

    c, s = math.cos(math.radians(30.0)), math.sin(math.radians(30.0))
    m = Model()

    def at(x: float, y: float, z: float) -> tuple[float, float, float]:
        return (round(c * x - s * y, 9), round(s * x + c * y, 9), z)

    for x in (0.0, 6.0, 12.0, 18.0):
        for y in (0.0, 5.0):
            m.line(at(x, y, 0.0), at(x, y, 3.0))
    for y in (0.0, 5.0):
        m.line(*(at(x, y, 3.0) for x in (0.0, 6.0, 12.0, 18.0)))
    for x in (0.0, 6.0, 12.0, 18.0):
        m.line(at(x, 0.0, 3.0), at(x, 5.0, 3.0))
    ((first, second),) = BayGrid(m.project()).levels.values()
    assert sorted((len(first.ids), len(second.ids))) == [1, 3]


def test_one_bay_has_nothing_to_alternate_and_self_weight_is_refused() -> None:
    m = Model()
    m.line((0.0, 0.0, 0.0), (0.0, 0.0, 3.0), (6.0, 0.0, 3.0), (6.0, 0.0, 0.0))
    project = m.project()
    project.load_patterns[0].element_loads[:] = [UniformElementLoad(element_id=2, wz=-1.0)]
    plan = plan_pattern_live_load(project, PatternLiveLoad(case_ids=[1]))
    assert plan.arrangements == [] and "single loaded bay" in plan.notes[0]
    assert plan.design is None
    project.load_patterns[0].self_weight = 1.0
    with pytest.raises(ValueError, match="not a live load alone"):
        plan_pattern_live_load(project, PatternLiveLoad(case_ids=[1]))


def test_the_arrangements_take_the_reduction_of_their_live_case() -> None:
    import numpy as np

    project, names = building(1)
    beam = names["X11"][0]
    plan = plan_pattern_live_load(project, PatternLiveLoad(case_ids=[1]))
    plan.apply(project)
    assert guessed_pattern_cases(project) == [1]  # an arrangement is not a live case
    assert project.design is not None
    settings = project.design.model_copy(
        update={"live_load_reduction": LiveLoadReduction(cases=[ReducibleLiveCase(case_id=1)])}
    )
    arrangement = plan.arrangements[0][1]
    fields = {i: {"M3": {beam: np.ones(3)}} for i in (1, arrangement)}
    out = reduced_fields(project, settings, fields)
    assert out[1]["M3"][beam][0] < 1.0
    assert out[arrangement]["M3"][beam] == pytest.approx(out[1]["M3"][beam])


def test_a_combination_that_adds_a_gravity_envelope_is_alternated_and_a_wind_one_is_not() -> None:
    project = three_spans()
    for cid, name, case in ((10, "CRANE", 2), (11, "WINDS", 3)):
        project.combinations += [
            LoadCombination(
                id=cid,
                name=name,
                combination_type="Envelope",
                terms=[CombinationTerm(ref_id=case)],
            ),
            LoadCombination(
                id=cid + 10,
                name=f"1.6L + {name}",
                terms=[
                    CombinationTerm(ref_id=1, factor=1.6),
                    CombinationTerm(source="combination", ref_id=cid),
                ],
            ),
        ]
    plan = plan_pattern_live_load(project, PatternLiveLoad(case_ids=[1]))
    (envelope,) = (c.id for c in plan.combinations if c.name.startswith("PLL"))
    using = {c.id for c in plan.combinations if any(t.ref_id == envelope for t in c.terms)}
    assert using == {1, 20}
