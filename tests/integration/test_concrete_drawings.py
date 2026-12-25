"""Sheets S-3xx and S-4xx: the concrete beams and columns of a designed example."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core.design.settings import DesignLoadSet
from opensees_studio.core.drawings.texts import drawing_language
from opensees_studio.services import load_project
from opensees_studio.services.bar_schedule import bar_schedule
from opensees_studio.services.concrete_reinforcement import apply_design, design_reinforcement
from opensees_studio.services.drawings.rc_members import concrete_drawing
from opensees_studio.services.drawings.sheets import available_sheets, build_sheet, export_drawings
from opensees_studio.services.material_quantities import REINFORCEMENT, material_quantities
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.report import build_report
from opensees_studio.services.report_layout import ReportOptions
from opensees_studio.services.results_workbook import workbook_sheets


@pytest.fixture(autouse=True, scope="module")
def _in_spanish():  # type: ignore[no-untyped-def]
    """These read the Spanish sheets; ``test_drawing_language.py`` the English ones."""
    with drawing_language("es"):
        yield


EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


@pytest.fixture(scope="module")
def designed() -> object:
    project = load_project(EXAMPLES / "rnc07_ejemplo_iii.osmodel")
    assert project.design is not None
    results = {c.id: OpenSeesRunner(project).run(c) for c in project.analyses if c.type == "Static"}
    settings = project.design.model_copy(
        update={
            "load_sets": [
                DesignLoadSet(source="combination", ref_id=c.id)
                for c in project.combinations
                if c.combination_type != "Envelope"
            ]
        }
    )
    report = design_reinforcement(project, results, settings)
    return project.model_copy(update={"design": apply_design(settings, report)})


def test_no_concrete_sheets_without_designed_bars() -> None:
    project = load_project(EXAMPLES / "rnc07_ejemplo_iii.osmodel")
    assert concrete_drawing(project) is None
    assert not [s for s, _ in available_sheets(project) if s.startswith(("S-3", "S-4"))]


def test_beams_and_columns_are_grouped_into_types(designed) -> None:  # type: ignore[no-untyped-def]
    drawing = concrete_drawing(designed)
    assert drawing is not None and not drawing.special
    # 6 lines x 4 levels = 24 runs of two spans each, grouped by identical bars.
    assert sum(len(run.places) for run in drawing.beams) == 24
    assert all(len(run.spans) == 2 for run in drawing.beams)
    assert {run.axes[0] for run in drawing.beams} <= {"A", "1"}
    # 36 columns, each counted once at its grid intersection and level.
    pairs = {(p, lv) for c in drawing.columns for p in c.places for lv in c.levels}
    assert len(pairs) >= 9
    assert all(c.b == pytest.approx(550.0) and c.h == pytest.approx(550.0) for c in drawing.columns)
    for c in drawing.columns:
        along_z, along_y = c.legs(drawing)
        assert along_z[0] == 0 and along_z[-1] == c.detail.n_top - 1
        assert len(along_y) >= 2


def test_every_concrete_sheet_draws_and_exports(designed, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    listed = dict(available_sheets(designed))
    concrete = [s for s in listed if s.startswith(("S-3", "S-4"))]
    assert "S-301" in concrete and "S-401" in concrete
    assert listed["S-301"].startswith("Vigas de concreto V-1")
    for size in ("A1", "A2"):
        sheet = build_sheet(designed, "S-301", size)
        assert not sheet.doc.audit().has_errors
        texts = " ".join(e.dxf.text for e in sheet.doc.modelspace().query("TEXT"))
        assert "V1-1" in texts and "L=" in texts and "E φ10" in texts
    # Automatic: the beam sheets do not fit on A3; the notes and the columns do.
    assert build_sheet(designed, "S-301", "auto").size in ("A2", "A1")
    assert build_sheet(designed, "S-001", "auto").size == "A3"
    result = export_drawings(designed, tmp_path, sheets=concrete, size="A1", pdf=False)
    assert sorted(p.name for p in result.files) == sorted(f"{s}.dxf" for s in concrete)
    paper = build_sheet(designed, "S-401", "A1").doc.layout("S-401")
    notes = " ".join(e.dxf.text for e in paper.query("TEXT"))
    assert "C-1" in notes and "ld INF." in notes


def test_the_bending_schedule_is_the_same_everywhere(designed, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    schedule = bar_schedule(designed)
    marks = {row.mark for row in schedule.rows}
    assert {"V1-1", "C1-1"} <= marks and len(marks) == len(schedule.rows)
    assert all(row.cut_length <= 12000.0 + 1e-6 for row in schedule.rows)

    # The drawings: every mark once on the bending sheets, and the pieces of a beam on its own.
    listed = dict(available_sheets(designed))
    bending = [s for s in listed if s.startswith("S-6") and s >= "S-603"]
    assert listed[bending[-1]] == "Resumen de acero de refuerzo"
    shown = []
    for number in bending:
        sheet = build_sheet(designed, number, "A3")
        assert not sheet.doc.audit().has_errors
        paper = sheet.doc.layout(number)
        shown += [e.dxf.text for e in paper.query("TEXT") if e.dxf.text in marks]
    assert sorted(shown) == sorted(marks)
    beam = build_sheet(designed, "S-301", "A1")
    texts = " ".join(e.dxf.text for e in beam.doc.modelspace().query("TEXT"))
    assert all(row.mark in texts for row in schedule.rows if row.mark.startswith("V1-"))

    # Material Quantities, the workbook and the Spanish report take the same bars (footings are not in the quantities).
    total = material_quantities(designed).total_mass(REINFORCEMENT)
    frame = sum(r.mass for r in schedule.rows if not r.mark.startswith("Z"))
    assert total == pytest.approx(frame, rel=1e-6)
    names = [sheet.name for sheet in workbook_sheets(designed, {})]
    assert "Bar bending schedule" in names and "Reinforcing steel" in names
    page = build_report(designed, options=ReportOptions(language="es"))
    assert "Planilla de doblado" in page and "Varillas comerciales" in page
    assert "Bar bending" not in page and "V1-1" in page
