"""Sheets S-1xx (plans), S-2xx (elevations) and S-601 (member schedule)."""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest

from opensees_studio.core.drawings import framing
from opensees_studio.core.drawings.framing import Bar, merge_collinear
from opensees_studio.core.drawings.texts import drawing_language
from opensees_studio.services import load_project
from opensees_studio.services.drawings import sheets


@pytest.fixture(autouse=True, scope="module")
def _in_spanish():  # type: ignore[no-untyped-def]
    """These read the Spanish sheets; ``test_drawing_language.py`` the English ones."""
    with drawing_language("es"):
        yield


EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def _load(name: str):  # type: ignore[no-untyped-def]
    return load_project(EXAMPLES / f"{name}.osmodel")


def test_collinear_pieces_of_one_designation_become_one_bar() -> None:
    bars = [
        Bar((0.0, 0.0), (1000.0, 0.0), "W8x10", "beam"),
        Bar((2000.0, 0.0), (1000.0, 0.0), "W8x10", "beam"),
        Bar((2000.0, 0.0), (3000.0, 0.0), "W8x15", "beam"),
        Bar((5000.0, 0.0), (6000.0, 0.0), "W8x10", "beam"),
    ]
    merged = merge_collinear(bars)
    spans = sorted((b.label, b.start, b.end) for b in merged)
    assert spans == [
        ("W8x10", (0.0, 0.0), (2000.0, 0.0)),
        ("W8x10", (5000.0, 0.0), (6000.0, 0.0)),
        ("W8x15", (2000.0, 0.0), (3000.0, 0.0)),
    ]


def test_building_gives_a_plan_per_storey_and_an_elevation_per_grid_line() -> None:
    project = _load("building_office")
    listed = dict(framing.framing_sheets(project))
    assert [s for s in listed if s.startswith("S-1")] == ["S-101", "S-102", "S-103"]
    assert len([s for s in listed if s.startswith("S-2")]) == 8
    assert listed["S-601"] == "Cuadro de miembros"
    plan = framing.framing_view(project, "S-101")
    assert plan.title == "PLANTA DE ESTRUCTURA Storey 1 (N +3.500)"
    assert len(plan.columns) == 16
    # Beams split at the columns are drawn as whole lines: 4 along X and 4 along Y.
    assert len(plan.bars) == 8
    assert {a.label for a in plan.axes} == {"X1", "X2", "X3", "X4", "Y1", "Y2", "Y3", "Y4"}
    elevation = framing.framing_view(project, "S-201")
    assert elevation.title == "ELEVACIÓN EJE X1"
    assert [level.name for level in elevation.levels] == ["BASE", "Storey 1", "Storey 2", "Roof"]
    assert [level.elevation for level in elevation.levels] == [0.0, 3.5, 6.5, 9.5]
    assert len(elevation.supports) == 4 and all(s.fixed for s in elevation.supports)


def test_roof_plan_has_rafters_braces_and_purlins_and_no_girts() -> None:
    project = _load("warehouse_gable")
    roof = framing.framing_view(project, "S-102")
    labels = {b.label for b in roof.bars}
    assert {"W16X40", "L3X3X1_4", "C150X50X15X2.38"} <= labels
    # Purlins run along Y over the whole length; girts (on the walls) are not in a plan.
    purlins = [b for b in roof.bars if b.label.startswith("C150")]
    assert all(abs(b.start[0] - b.end[0]) < 1e-6 for b in purlins)
    assert all(0.0 < b.start[0] < 20000.0 for b in purlins)
    side = framing.framing_view(project, "S-201")
    assert sum(b.label.startswith("C150") for b in side.bars) >= 3


def test_two_dimensional_model_has_one_elevation() -> None:
    project = _load("ex1b_portal2d")
    assert [s for s, _ in framing.framing_sheets(project)] == ["S-201", "S-601"]
    view = framing.framing_view(project, "S-201")
    assert {b.kind for b in view.bars} == {"beam", "column"}
    with pytest.raises(KeyError):
        framing.framing_view(project, "S-202")


def test_schedule_weights_come_from_the_sections() -> None:
    table = framing.schedule(_load("warehouse_gable"))
    rows = {r.designation: r for r in table.rows}
    # W14x48: 71.4 kg/m (AISC Manual, 48 lb/ft).
    assert rows["W14X48"].unit_weight == pytest.approx(71.4, abs=0.1)
    assert rows["W14X48"].grade == "A572Gr50"
    assert table.total_weight == pytest.approx(sum(r.weight or 0.0 for r in table.rows))
    assert not table.undefined


def test_schedule_lists_a_member_without_material_as_pending() -> None:
    table = framing.schedule(_load("ex1b_portal2d"))
    assert {r.grade for r in table.rows} == {"POR DEFINIR"}
    assert all(r.unit_weight is None for r in table.rows)
    assert table.undefined


def _straight_text_boxes(doc, layout: str):  # type: ignore[no-untyped-def]
    from ezdxf import bbox

    out = []
    for entity in doc.layout(layout).query("TEXT"):
        if round(entity.dxf.rotation) % 90 != 0 or not entity.dxf.text.strip():
            continue
        box = bbox.extents([entity])
        if box.has_data:
            out.append((entity.dxf.text, box))
    return out


@pytest.mark.parametrize("name", ["building_office", "warehouse_gable"])
def test_every_sheet_audits_clean_and_labels_do_not_overlap(name: str) -> None:
    project = _load(name)
    for sheet_id, _title in sheets.available_sheets(project)[1:]:
        sheet = sheets.build_sheet(project, sheet_id, "A3")
        assert not sheet.doc.audit().has_errors, sheet_id
        layout = "Model" if sheet_id != "S-601" else sheet_id
        boxes = _straight_text_boxes(sheet.doc, layout)
        assert boxes, sheet_id
        for (ta, a), (tb, b) in itertools.combinations(boxes, 2):
            overlap = (
                min(a.extmax.x, b.extmax.x) - max(a.extmin.x, b.extmin.x) > 1.0
                and min(a.extmax.y, b.extmax.y) - max(a.extmin.y, b.extmin.y) > 1.0
            )
            assert not overlap, (sheet_id, ta, tb)


def test_view_fits_the_free_area_at_an_iso_scale() -> None:
    from ezdxf import bbox

    project = _load("building_office")
    sheet = sheets.build_sheet(project, "S-101", "A3")
    (viewport,) = [v for v in sheet.doc.layout("S-101").query("VIEWPORT") if v.dxf.id != 1]
    width, height = viewport.dxf.width, viewport.dxf.height
    cx, cy = viewport.dxf.center.x, viewport.dxf.center.y
    assert cx - width / 2 >= 20.0 and cx + width / 2 <= 420.0 - 10.0 - 65.0
    assert cy - height / 2 >= 10.0 and cy + height / 2 <= 297.0 - 10.0
    scale = viewport.dxf.view_height / height
    assert round(scale) in (50, 100, 200)
    box = bbox.extents(sheet.doc.modelspace())
    assert box.size.x / scale <= width + 1e-6


def test_unknown_plan_is_refused() -> None:
    with pytest.raises(sheets.DrawingError):
        sheets.build_sheet(_load("building_office"), "S-150", "A3")
