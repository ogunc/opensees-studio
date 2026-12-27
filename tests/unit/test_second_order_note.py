"""A steel check whose demands carry no P-Δ says so (AISC 360 C1)."""

from __future__ import annotations

from opensees_studio.core import ModalCase, Project, ResponseSpectrumCase, StaticCase
from opensees_studio.core.combinations import CombinationTerm, LoadCombination
from opensees_studio.core.design.second_order import missing_second_order_note
from opensees_studio.core.design.settings import DesignLoadSet


def _project(*cases: object) -> Project:
    return Project(analyses=list(cases))  # type: ignore[arg-type]


def test_first_order_cases_get_the_note() -> None:
    project = _project(StaticCase(id=1, pattern_ids=[1]), StaticCase(id=2, pattern_ids=[2]))
    sets = [DesignLoadSet(source="case", ref_id=1), DesignLoadSet(source="case", ref_id=2)]
    note = missing_second_order_note(project, sets)
    assert note is not None and "Direct Analysis Method" in note


def test_a_p_delta_case_or_a_spectrum_on_a_p_delta_preload_is_second_order() -> None:
    gravity = StaticCase(id=1, pattern_ids=[1], p_delta=True)
    modal = ModalCase(id=2, preload_case_ids=[1])
    spectrum = ResponseSpectrumCase(id=3, modal_case_id=2, spectrum_id=1, direction=1)
    project = _project(gravity, modal, spectrum)
    project.combinations = [
        LoadCombination(id=1, name="E", terms=[CombinationTerm(ref_id=3, factor=1.0)])
    ]
    assert (
        missing_second_order_note(project, [DesignLoadSet(source="combination", ref_id=1)]) is None
    )
    assert missing_second_order_note(project, [DesignLoadSet(source="case", ref_id=1)]) is None


def test_a_case_on_a_p_delta_preload_stiffness_is_second_order() -> None:
    gravity = StaticCase(id=1, pattern_ids=[1], p_delta=True)
    wind = StaticCase(id=2, pattern_ids=[2], preload_case_ids=[1], exclude_preload=True)
    project = _project(gravity, wind)
    assert missing_second_order_note(project, [DesignLoadSet(source="case", ref_id=2)]) is None
