"""Auto select lists: candidates, groups, and the project with the proposed sections."""

from __future__ import annotations

import pytest

from opensees_studio.core import (
    ElasticBeamColumn,
    Node,
    Project,
    ProjectMeta,
    UnitSystem,
)
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.auto_select import (
    GroupKey,
    SectionChange,
    aisc_name,
    apply_changes,
    candidates,
    floors_after,
    selection_groups,
    unknown_names,
)
from opensees_studio.core.design.settings import (
    AutoSelectList,
    DesignSettings,
    SteelMemberDesign,
)

KIP_IN = UnitSystem.US_IN_KIP


def _project(ndm: int = 2, turned: bool = False) -> Project:
    section = shape_to_elastic_section(
        get_shape("W8X18"), elastic_modulus=29000.0, shear_modulus=11200.0, units=KIP_IN, ndm=ndm
    ).model_copy(update={"material_id": None, "unit_weight": 2.8e-4})
    if turned:
        swap = {"Iz": section.Iy, "Iy": section.Iz} if ndm == 3 else {"Iz": section.Iy}
        section = section.model_copy(update=swap)
    nodes = [Node(id=k + 1, coords=(100.0 * k, 0.0, 0.0)) for k in range(4)]
    elements = [ElasticBeamColumn(id=k + 1, nodes=(k + 1, k + 2), section_id=1) for k in range(3)]
    return Project(
        meta=ProjectMeta(units=KIP_IN),
        ndm=ndm,
        ndf=6 if ndm == 3 else 3,
        nodes=nodes,
        sections=[section],
        elements=elements,
    )


def _settings(*members: SteelMemberDesign) -> DesignSettings:
    return DesignSettings(
        auto_select_lists=[
            AutoSelectList(name="W", shapes=["W14X90", "w8x31", "W10X33", "W8X31", "NOPE"]),
            AutoSelectList(name="Heavy", shapes=["W14X90"]),
        ],
        members=list(members),
    )


def test_candidates_go_from_the_lightest_up_without_repeats_or_unknown_names() -> None:
    names = ["W14X90", "w8x31", "W10X33", "W8X31", "NOPE", "hss8x8x1/2"]
    assert [s.name for s in candidates(names)] == ["W8X31", "W10X33", "HSS8X8X1_2", "W14X90"]
    assert unknown_names(names) == ["NOPE"]
    assert aisc_name(" w 14 x 90 ") == "W14X90"


def test_members_sharing_a_section_and_a_list_form_one_group() -> None:
    settings = _settings(
        SteelMemberDesign(element_id=1, auto_select="w"),
        SteelMemberDesign(element_id=2, auto_select="W"),
        SteelMemberDesign(element_id=3, auto_select="Heavy"),
    )
    assert selection_groups(_project(), settings) == {
        GroupKey(1, "W"): [1, 2],
        GroupKey(1, "Heavy"): [3],
    }


def test_a_member_with_a_design_shape_or_an_unknown_list_is_left_out() -> None:
    settings = _settings(
        SteelMemberDesign(element_id=1, auto_select="W", shape="W12X26"),
        SteelMemberDesign(element_id=2, auto_select="Gone"),
        SteelMemberDesign(element_id=3),
    )
    assert selection_groups(_project(), settings) == {}


def test_applying_a_change_adds_a_section_like_the_old_one() -> None:
    project = _project()
    change = SectionChange(1, "W", [1, 2], "W8X18", 1.5, proposed="W10X33")

    changed = apply_changes(project, [change])

    new = changed.sections[-1]
    assert (new.id, new.name) == (2, "W10X33")
    assert (new.E, new.G, new.unit_weight) == (29000.0, 11200.0, 2.8e-4)
    assert new.Iz == pytest.approx(get_shape("W10X33").ix)
    assert [e.section_id for e in changed.elements] == [2, 2, 1]
    assert [e.section_id for e in project.elements] == [1, 1, 1]
    assert len(project.sections) == 1


def test_two_groups_landing_on_the_same_shape_share_its_section() -> None:
    changes = [
        SectionChange(1, "W", [1], "W8X18", 1.5, proposed="W10X33"),
        SectionChange(1, "Heavy", [3], "W8X18", 1.5, proposed="W10X33"),
    ]
    changed = apply_changes(_project(), changes)
    assert len(changed.sections) == 2
    assert [e.section_id for e in changed.elements] == [2, 1, 2]


def test_a_change_to_the_current_shape_or_to_nothing_keeps_the_project() -> None:
    project = _project()
    changes = [
        SectionChange(1, "W", [1], "W8X18", 0.5, proposed="w8x18"),
        SectionChange(1, "Heavy", [2], "W8X18", 1.5, proposed=None),
    ]
    assert not any(c.changes for c in changes)
    assert apply_changes(project, changes) == project


@pytest.mark.parametrize("ndm", [2, 3])
def test_a_section_turned_on_its_weak_axis_stays_turned(ndm: int) -> None:
    project = _project(ndm, turned=True)
    change = SectionChange(1, "W", [1], "W8X18", 1.5, proposed="W10X33")
    new = apply_changes(project, [change]).sections[-1]
    shape = get_shape("W10X33")
    if ndm == 2:  # bent about local z: the weak axis instead of the strong one
        assert new.Iz == pytest.approx(shape.iy)
    else:  # the default puts the strong axis on local y; turned, it is on z
        assert (new.Iz, new.Iy) == (pytest.approx(shape.ix), pytest.approx(shape.iy))


def test_floors_rise_to_the_section_each_member_was_given() -> None:
    settings = _settings(SteelMemberDesign(element_id=1, auto_select="W"))
    changed = apply_changes(
        _project(), [SectionChange(1, "W", [1], "W8X18", 1.5, proposed="W10X33")]
    )
    floors = floors_after(changed, selection_groups(changed, settings), {1: 20.0})
    assert floors == {1: 33.0}
    assert floors_after(changed, selection_groups(changed, settings), {1: 40.0}) == {1: 40.0}


def test_a_project_without_auto_select_saves_as_before() -> None:
    assert "auto_select_lists" not in DesignSettings().model_dump()
    assert "auto_select" not in SteelMemberDesign(element_id=1).model_dump()
    kept = _settings(SteelMemberDesign(element_id=1, auto_select="W"))
    assert DesignSettings.model_validate(kept.model_dump()) == kept
    assert kept.auto_select_list(" heavy ") is kept.auto_select_lists[1]
    assert kept.auto_select_list("none") is None
