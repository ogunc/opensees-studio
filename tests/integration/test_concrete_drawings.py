"""Sheets S-3xx and S-4xx: the concrete beams and columns of a designed example."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core.design.settings import DesignLoadSet
from opensees_studio.services import load_project
from opensees_studio.services.concrete_reinforcement import apply_design, design_reinforcement
from opensees_studio.services.drawings.rc_members import concrete_drawing
from opensees_studio.services.drawings.sheets import available_sheets, build_sheet, export_drawings
from opensees_studio.services.opensees_runner import OpenSeesRunner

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
        assert "CONT." in texts and "E φ10" in texts
    # Automatic: the beam sheets do not fit on A3; the notes and the columns do.
    assert build_sheet(designed, "S-301", "auto").size in ("A2", "A1")
    assert build_sheet(designed, "S-001", "auto").size == "A3"
    result = export_drawings(designed, tmp_path, sheets=concrete, size="A1", pdf=False)
    assert sorted(p.name for p in result.files) == sorted(f"{s}.dxf" for s in concrete)
    paper = build_sheet(designed, "S-401", "A1").doc.layout("S-401")
    notes = " ".join(e.dxf.text for e in paper.query("TEXT"))
    assert "C-1" in notes and "ld INF." in notes
