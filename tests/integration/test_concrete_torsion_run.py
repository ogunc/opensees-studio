"""A T beam twisted by an eccentric load between two circular columns, designed and checked."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import (
    ElasticBeamColumn,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    StaticCase,
    UniformElementLoad,
)
from opensees_studio.core.design.rc_detail_model import RcBeamDetail, RcColumnDetail
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.drawings.texts import drawing_language
from opensees_studio.core.sections.concrete import ConcreteSectionSpec, build_concrete_section
from opensees_studio.services.concrete_design import concrete_frame_check
from opensees_studio.services.concrete_reinforcement import apply_design, design_reinforcement
from opensees_studio.services.opensees_runner import OpenSeesRunner


@pytest.fixture(autouse=True, scope="module")
def _in_spanish():  # type: ignore[no-untyped-def]
    """These read the Spanish sheets; ``test_drawing_language.py`` the English ones."""
    with drawing_language("es"):
        yield


SPAN, HEIGHT = 6.0, 3.5


@pytest.fixture(scope="module")
def frame() -> tuple[Project, dict]:  # type: ignore[type-arg]
    tee = build_concrete_section(
        ConcreteSectionSpec(
            shape="tee", h=0.6, b=0.35, bf=1.0, hf=0.12, role="beam", name="T 35x60"
        ),
        material_id=1,
        section_id=1,
        elastic=True,
    )
    circle = build_concrete_section(
        ConcreteSectionSpec(shape="circ", h=0.5, name="D50"),
        material_id=4,
        section_id=3,
        elastic=True,
    )
    held = (True,) * 6
    project = Project(
        ndm=3,
        ndf=6,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=held),
            Node(id=2, coords=(0.0, 0.0, HEIGHT)),
            Node(id=3, coords=(SPAN / 2, 0.0, HEIGHT)),
            Node(id=4, coords=(SPAN, 0.0, HEIGHT)),
            Node(id=5, coords=(SPAN, 0.0, 0.0), restraint=held),
        ],
        materials=[*tee.materials, *circle.materials],
        sections=[tee.fiber, tee.elastic, circle.fiber, circle.elastic],
        elements=[
            ElasticBeamColumn(id=1, nodes=(1, 2), section_id=4),
            ElasticBeamColumn(id=2, nodes=(5, 4), section_id=4),
            ElasticBeamColumn(id=3, nodes=(2, 3), section_id=2, local_axis_angle=90.0),
            ElasticBeamColumn(id=4, nodes=(3, 4), section_id=2, local_axis_angle=90.0),
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=3, forces=(0.0, 0.0, -60e3, 80e3, 0.0, 0.0))],
                element_loads=[UniformElementLoad(element_id=k, wy=-30e3) for k in (3, 4)],
            )
        ],
        analyses=[StaticCase(id=1, name="1.2D+1.6L", pattern_ids=[1])],
    )
    return project, {1: OpenSeesRunner(project).run(project.analyses[0])}


def test_the_designed_bars_pass_the_check(frame) -> None:  # type: ignore[no-untyped-def]
    project, results = frame
    report = design_reinforcement(project, results, DesignSettings())
    assert {r.element_id: r.status for r in report.rows} == dict.fromkeys((1, 2, 3, 4), "OK")
    details = {r.element_id: r.detail for r in report.rows}
    beam, column = details[3], details[1]
    assert isinstance(beam, RcBeamDetail) and beam.side is not None
    assert isinstance(column, RcColumnDetail) and column.n_round is not None
    designed = apply_design(DesignSettings(), report)
    solved = project.model_copy(update={"design": designed})
    check = concrete_frame_check(solved, results, designed)
    assert all(m.status == "OK" for m in check.members), [m.ratios for m in check.members]
    assert "Torsion: longitudinal steel" in next(
        m.ratios for m in check.members if m.element_id == 3
    )
    assert any("135°" in note for note in check.notes)


def test_compatibility_torsion_needs_no_more_steel(frame) -> None:  # type: ignore[no-untyped-def]
    project, results = frame

    def torsion_ratio(kind: str) -> float:
        design = DesignSettings(concrete=ConcreteDesign.model_validate({"torsion": kind}))
        check = concrete_frame_check(project, results, design)
        member = next(m for m in check.members if m.element_id == 3)
        return member.ratios["Shear and torsion: stirrups"]

    assert torsion_ratio("compatibility") <= torsion_ratio("equilibrium")


def test_the_report_and_the_sheets_show_the_new_bars(frame, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.services.drawings.sheets import available_sheets, export_drawings
    from opensees_studio.services.report import build_report
    from opensees_studio.services.report_i18n import translate_html

    project, results = frame
    designed = apply_design(DesignSettings(), design_reinforcement(project, results))
    solved = project.model_copy(update={"design": designed})
    spanish = translate_html(build_report(solved, results), "es")
    assert "Torsión: acero longitudinal" in spanish and "barras de torsión" in spanish
    assert "tomó completa, como torsión de equilibrio" in spanish
    sheets = [s for s, _ in available_sheets(solved) if s.startswith(("S-3", "S-4"))]
    made = export_drawings(solved, tmp_path, sheets=sheets, size="A1", pdf=False)
    text = "".join(p.read_text(encoding="utf-8", errors="ignore") for p in made.files)
    assert "2 x 1 φ12 LAT." in text and "AROS CIRCULARES" in text


def test_a_special_frame_leaves_the_circular_columns_out_of_chapter_18(frame) -> None:  # type: ignore[no-untyped-def]
    project, results = frame
    design = DesignSettings(concrete=ConcreteDesign(code="ACI 318-19", frame_system="special"))
    check = concrete_frame_check(project, results, design)
    assert any("circular columns" in note for note in check.notes)
