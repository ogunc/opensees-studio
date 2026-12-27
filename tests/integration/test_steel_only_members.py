"""The steel frame check designs steel members only, with their material's Fy.

A member whose section is made of concrete (or masonry) is left out even when
the section carries an AISC name; a steel material gives its Fy and Fu unless
the shape family has a grade.
"""

from __future__ import annotations

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.design.settings import DesignSettings, SteelMemberDesign
from opensees_studio.core.project import Project
from opensees_studio.services.steel_design import steel_frame_check
from tests.integration.test_steel_design_run import KIP_IN, _beam, _results


def _made_of(name: str) -> Project:
    project = _beam()
    materials = default_materials(1, KIP_IN)
    material = next(m for m in materials if m.name == name)
    sections = [s.model_copy(update={"material_id": material.id}) for s in project.sections]
    return project.model_copy(update={"materials": materials, "sections": sections})


def test_a_concrete_section_named_after_an_aisc_shape_is_not_designed() -> None:
    project = _made_of("3000Psi")
    report = steel_frame_check(project, _results(project), DesignSettings())
    assert all(m.status == "not designed" for m in report.members)
    assert report.members[0].notes == ["Not a steel member: its material 3000Psi is not steel."]
    assert any(note.startswith("4 member(s) not checked") for note in report.notes)
    # A shape named on the member does not make a concrete member steel.
    named = DesignSettings(members=[SteelMemberDesign(element_id=1, shape="W18X50")])
    again = steel_frame_check(project, _results(project), named)
    assert next(m for m in again.members if m.element_id == 1).status == "not designed"


def test_the_material_gives_fy_unless_the_family_has_a_grade() -> None:
    a36 = _made_of("A36")
    results = _results(a36)
    gr50 = steel_frame_check(_made_of("A572Gr50"), results, DesignSettings())
    report = steel_frame_check(a36, results, DesignSettings())
    middle = next(m for m in report.members if m.element_id == 2)
    assert middle.grade == "A36"
    stronger = next(m for m in gr50.members if m.element_id == 2)
    assert middle.ratios["Major flexure"] > stronger.ratios["Major flexure"]
    graded = steel_frame_check(a36, results, DesignSettings(steel_grades={"W": "A992"}))
    by_grade = next(m for m in graded.members if m.element_id == 2)
    assert by_grade.ratios["Major flexure"] == pytest.approx(stronger.ratios["Major flexure"])
