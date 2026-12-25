"""The footings of the RNC-07 Example III building under the NSCM: sized from the results.

Assumed soil (the example gives none): qa = 2 kg/cm², Df = 1.5 m. The NSCM
model is a special moment frame, so the designed column bars go into the
footing hooked in tension (ACI 318-19 18.13.2.2).
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.design.settings import DesignLoadSet
from opensees_studio.core.drawings import foundations
from opensees_studio.core.drawings.general_notes import general_notes
from opensees_studio.core.drawings.texts import drawing_language
from opensees_studio.services import load_project
from opensees_studio.services.concrete_reinforcement import apply_design, design_reinforcement
from opensees_studio.services.drawings.sheets import available_sheets, build_sheet
from opensees_studio.services.footings import check_footings, column_bars, size_design
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
KGF_CM2 = 98_066.5


@pytest.fixture(autouse=True, scope="module")
def _in_spanish():  # type: ignore[no-untyped-def]
    with drawing_language("es"):
        yield


@pytest.fixture(scope="module")
def solved():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "nscm_ejemplo_iii.osmodel")
    results = {c.id: OpenSeesRunner(project).run(c) for c in project.analyses if c.type == "Static"}
    assert project.design is not None
    ultimate = [
        DesignLoadSet(source="combination", ref_id=c.id)
        for c in project.combinations
        if c.combination_type != "Envelope" and not c.name.startswith("ASD")
    ]
    settings = project.design.model_copy(update={"load_sets": ultimate})
    designed = apply_design(settings, design_reinforcement(project, results, settings))
    return project.model_copy(update={"design": designed}), results


def test_the_model_carries_starting_footings_on_the_assumed_soil(solved) -> None:  # type: ignore[no-untyped-def]
    project, _results = solved
    footings = project.design.footings
    assert len(footings) == 9
    assert all(f.bearing_allowable == pytest.approx(2.0 * KGF_CM2) for f in footings)
    assert {f.depth for f in footings} == {1.5}
    service = {s.ref_id for s in project.design.footing_service_sets}
    names = {c.id: c.name for c in project.combinations}
    assert service and all(names[i].startswith("ASD") for i in service)
    assert not any(names[s.ref_id].startswith("ASD") for s in project.design.footing_strength_sets)


def test_corner_edge_and_interior_footings_size_and_pass(solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    by_name = {n.name: n.id for n in project.nodes}
    wanted = {by_name[name] for name in ("A1-0", "B1-0", "B2-0")}
    settings = project.design
    bar, tension = column_bars(project, settings, by_name["A1-0"])
    assert tension and bar == pytest.approx(0.020)  # 10 φ20 columns of the special frame
    sized = [
        size_design(project, results, settings, f) for f in settings.footings if f.node_id in wanted
    ]
    assert all(s is not None for s in sized)
    settings = settings.model_copy(update={"footings": sized})
    for design in sized:
        assert design.pedestal_height + design.thickness == pytest.approx(1.5)  # Df kept
        assert 2.0 < design.length_x < 3.5
    reports = check_footings(project, results, settings)
    assert [r.status for r in reports] == ["OK"] * 3
    for report in reports:
        hooked = next(c for c in report.checks if c.name == "Column bars into the footing")
        assert "18.13.2.2" in hooked.reference and hooked.ratio <= 1.0
    # The drawings now have the foundation plan, the details and the schedule.
    with_footings = project.model_copy(update={"design": settings})
    listed = [s for s, _ in available_sheets(with_footings)]
    assert {"S-100", "S-501", "S-602"} <= set(listed)
    assert foundations.footing_types(with_footings)[0].bottom_level == pytest.approx(-1.5)
    assert not build_sheet(with_footings, "S-501", "auto").doc.audit().has_errors
    notes = general_notes(with_footings)
    text = "\n".join(line for section in notes.sections for line in section.lines)
    assert "PROFUNDIDAD DE DESPLANTE Df: 1500 mm BAJO LA BASE DE LAS COLUMNAS" in text
    assert notes.undefined == []  # the design basis and Df fill every note
