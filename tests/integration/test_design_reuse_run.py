"""What the design commands share: the diagrams of a case, and the last steel frame checks."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy")

from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.services import design_cache
from opensees_studio.services.element_forces import (
    ForceComponent,
    extract_diagram_data,
    extract_diagram_set,
)
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.persistence import load_project
from opensees_studio.services.results import StaticResults
from opensees_studio.services.steel_design import steel_frame_check

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "steel_frame_design.osmodel"


@pytest.fixture(scope="module")
def solved():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    return project, {case.id: OpenSeesRunner(project).run(case) for case in project.analyses}


def test_the_diagrams_of_a_set_are_the_diagrams_one_by_one(solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    components = tuple(ForceComponent)
    loaded = 0
    for found in results.values():
        if not isinstance(found, StaticResults):
            continue
        together = extract_diagram_set(project, found, components, stations=True)
        for component in components:
            alone = extract_diagram_data(project, found, component, stations=True)
            both = together[component]
            assert np.array_equal(both.element_ids, alone.element_ids)
            assert np.array_equal(both.values_i, alone.values_i)
            assert np.array_equal(both.values_j, alone.values_j)
            assert both.abs_max == alone.abs_max
            assert both.ends.keys() == alone.ends.keys()
            assert both.stations.keys() == alone.stations.keys()
            for eid, (s, v) in alone.stations.items():
                assert np.array_equal(both.stations[eid][0], s)
                assert np.array_equal(both.stations[eid][1], v)
            loaded += len(alone.stations)
    assert loaded, "the example has span loads, so some member has stations"


def test_a_kept_check_is_reused_until_something_changes(solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    settings = project.design or DesignSettings()
    design_cache.forget()
    first = design_cache.steel_frame_report(project, results, settings)
    assert repr(first) == repr(steel_frame_check(project, results, settings))
    assert design_cache.steel_frame_report(project, results, settings) is first
    # Other settings, other results objects or another model: a new check.
    asd = settings.model_copy(update={"method": "ASD" if settings.method == "LRFD" else "LRFD"})
    assert design_cache.steel_frame_report(project, results, asd) is not first
    assert design_cache.steel_frame_report(project, dict(results), settings) is first
    rerun = {cid: OpenSeesRunner(project).run(case) for cid, case in
             ((c.id, c) for c in project.analyses)}  # fmt: skip
    assert design_cache.steel_frame_report(project, rerun, settings) is not first
    changed = project.model_copy(deep=True)
    changed.meta.name = changed.meta.name + " (copy)"
    assert design_cache.steel_frame_report(changed, results, settings) is not first
    design_cache.forget()
    assert design_cache.steel_frame_report(project, results, settings) is not first


def test_the_screened_check_is_the_station_by_station_check(solved, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.services import steel_design

    project, results = solved
    settings = project.design or DesignSettings()
    for variant in ({}, {"p_delta": True, "method": "ASD"}):
        chosen = settings.model_copy(update=variant)
        screened = steel_frame_check(project, results, chosen)
        with monkeypatch.context() as patch:
            patch.setattr(steel_design, "screen", lambda setup, plan: None)
            plain = steel_frame_check(project, results, chosen)
        assert repr(screened) == repr(plain)


def test_the_report_reads_the_concrete_check_already_made(monkeypatch: pytest.MonkeyPatch) -> None:
    from opensees_studio.services import concrete_design
    from opensees_studio.services.report import build_report
    from opensees_studio.services.verification.design_concrete import aci_beam_project

    project = aci_beam_project()
    project.design = DesignSettings()
    results = {1: OpenSeesRunner(project).run(project.analyses[0])}
    made = []
    check = concrete_design.concrete_frame_check
    monkeypatch.setattr(
        design_cache, "concrete_frame_check", lambda *a: made.append(1) or check(*a)
    )
    design_cache.forget()
    first = design_cache.concrete_frame_report(project, results, project.design)
    assert repr(first) == repr(check(project, results, project.design))
    assert "Concrete frame members" in build_report(project, results)
    assert made == [1]
    other = project.design.model_copy(update={"ratio_limit": 0.5})
    assert design_cache.concrete_frame_report(project, results, other) is not first
    design_cache.forget()
    assert design_cache.concrete_frame_report(project, results, project.design) is not first
