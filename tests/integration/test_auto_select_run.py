"""Auto select over real OpenSees results: the lightest passing shape, and the iterations.

The test case is the one of the BODEGA model: W8X18 columns so slender that the
axial load is over their Euler load, so B1 (P-delta, AISC 360 Appendix 8) and
the ratio are infinite. The auto select must lift them to the lightest shape of
their list that passes, and solve again until nothing changes.
"""

from __future__ import annotations

import math

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import (
    ElasticBeamColumn,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    StaticCase,
    UnitSystem,
)
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.auto_select import SectionChange, apply_changes, candidates
from opensees_studio.core.design.settings import (
    AutoSelectList,
    DesignSettings,
    SteelMemberDesign,
)
from opensees_studio.services.auto_select import auto_design, propose
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.steel_design import steel_frame_check

KIP_IN = UnitSystem.US_IN_KIP
E, G = 29000.0, 11200.0
HEIGHT = 240.0  # in: W8X18's Pe1 = pi² E Ix / L² = 307 kip
AXIAL, LATERAL = 320.0, 5.0  # kip

W_LIST = ["W8X18", "W8X31", "W10X33", "W10X45", "W12X53", "W14X61", "W14X68", "W14X74", "W14X90"]
HEAVY_LIST = ["W14X90", "W14X120"]


def _columns(lists: tuple[str, ...] = ("W", "W", "W")) -> tuple[Project, DesignSettings]:
    """Cantilever columns of one W8X18 section, each under the same top loads."""
    section = shape_to_elastic_section(
        get_shape("W8X18"), elastic_modulus=E, shear_modulus=G, units=KIP_IN, ndm=2
    )
    nodes, elements, loads = [], [], []
    for k in range(len(lists)):
        base, top = 2 * k + 1, 2 * k + 2
        nodes += [
            Node(id=base, coords=(300.0 * k, 0.0, 0.0), restraint=(True,) * 6),
            Node(id=top, coords=(300.0 * k, 0.0, HEIGHT)),
        ]
        elements.append(ElasticBeamColumn(id=k + 1, nodes=(base, top), section_id=1))
        loads.append(NodalLoad(node_id=top, forces=(LATERAL, 0.0, -AXIAL, 0.0, 0.0, 0.0)))
    project = Project(
        meta=ProjectMeta(units=KIP_IN),
        ndm=2,
        ndf=3,
        nodes=nodes,
        sections=[section],
        elements=elements,
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[PlainLoadPattern(id=1, time_series_id=1, nodal_loads=loads)],
        analyses=[StaticCase(id=1, name="P", pattern_ids=[1])],
    )
    settings = DesignSettings(
        p_delta=True,
        auto_select_lists=[
            AutoSelectList(name="W", shapes=list(reversed(W_LIST))),
            AutoSelectList(name="Heavy", shapes=HEAVY_LIST),
        ],
        members=[
            SteelMemberDesign(element_id=k + 1, auto_select=name) for k, name in enumerate(lists)
        ],
    )
    return project, settings


def _solve(project: Project) -> dict[int, object]:
    return {case.id: OpenSeesRunner(project).run(case) for case in project.analyses}


def test_a_column_over_its_euler_load_takes_the_lightest_shape_that_passes() -> None:
    project, settings = _columns()
    results = _solve(project)
    assert math.isinf(steel_frame_check(project, results, settings).members[0].ratio)

    proposal = propose(project, results, settings)

    (change,) = proposal.changes
    assert change.element_ids == [1, 2, 3]
    assert change.current == "W8X18" and math.isinf(change.current_ratio)
    assert change.proposed is not None and change.changes
    assert change.proposed_ratio <= 1.0
    # Every lighter shape of the list fails with the same forces.
    names = [s.name for s in candidates(W_LIST)]
    lighter = names[: names.index(change.proposed)]
    assert lighter
    for name in lighter:
        trial = apply_changes(
            project,
            [SectionChange(1, "W", [1, 2, 3], "W8X18", math.inf, proposed=name)],
        )
        assert steel_frame_check(trial, results, settings).members[0].ratio > 1.0


def test_members_of_one_section_with_other_lists_change_apart() -> None:
    project, settings = _columns(("W", "W", "Heavy"))
    proposal = propose(project, _solve(project), settings)

    by_list = {c.list_name: c for c in proposal.changes}
    assert by_list["W"].element_ids == [1, 2]
    assert by_list["Heavy"].element_ids == [3]
    assert by_list["Heavy"].proposed == "W14X90"
    assert by_list["W"].proposed != "W14X90"


def test_auto_design_solves_again_until_no_section_changes() -> None:
    project, settings = _columns()

    run = auto_design(project, _solve, settings)

    assert run.converged and run.results is not None
    assert len(run.iterations) >= 2 and not run.iterations[-1].moving
    report = steel_frame_check(run.project, run.results, settings)
    assert {m.status for m in report.members} == {"OK"}
    chosen = {s.id: s.name for s in run.project.sections}
    assert {chosen[e.section_id] for e in run.project.elements} == {run.changes[-1].proposed}
    # The original project is untouched.
    assert [e.section_id for e in project.elements] == [1, 1, 1]


def test_a_list_with_no_passing_shape_proposes_nothing_and_says_why() -> None:
    project, settings = _columns()
    settings = settings.model_copy(
        update={"auto_select_lists": [AutoSelectList(name="W", shapes=["W8X18", "W8X31"])]}
    )
    (change,) = propose(project, _solve(project), settings).changes
    assert change.proposed is None and not change.changes
    assert any("No shape of W passes" in note for note in change.notes)


def test_the_check_reports_its_progress_and_stops_when_asked() -> None:
    from opensees_studio.services.steel_design import CheckCancelledError

    project, settings = _columns()
    results = _solve(project)
    seen: list[tuple[int, int]] = []
    steel_frame_check(project, results, settings, progress=lambda d, t: seen.append((d, t)))
    assert seen == [(0, 3), (1, 3), (2, 3)]

    def cancel(done: int, _total: int) -> None:
        if done == 1:
            raise CheckCancelledError

    with pytest.raises(CheckCancelledError):
        steel_frame_check(project, results, settings, progress=cancel)
    with pytest.raises(CheckCancelledError):
        propose(project, results, settings, progress=lambda d, t: cancel(1, t))


def test_a_member_that_passes_is_only_offered_a_lighter_shape() -> None:
    """With optimize_all a passing group never moves to a heavier shape of its list."""
    project, settings = _columns(("Heavy", "Heavy", "Heavy"))
    project = apply_changes(project, [SectionChange(1, "Heavy", [1, 2, 3], "W8X18", 0.0, "W14X90")])
    settings = settings.model_copy(
        update={"auto_select_lists": [AutoSelectList(name="Heavy", shapes=["W14X120"])]}
    )
    results = _solve(project)
    assert steel_frame_check(project, results, settings).members[0].ratio <= 1.0

    (change,) = propose(project, results, settings, optimize_all=True).changes
    assert change.current == "W14X90" and not change.changes
    assert change.notes == ["The list Heavy has no lighter shape to try."]
