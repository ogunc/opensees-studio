"""Base plate (PB-k) and shear tab (PC-k) detail sheets."""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest

from opensees_studio.core.design.base_plate import BasePlateDesign
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.shear_tab_model import ShearTabDesign
from opensees_studio.core.drawings.texts import drawing_language
from opensees_studio.services import load_project
from opensees_studio.services.drawings import connections, sheets


@pytest.fixture(autouse=True, scope="module")
def _in_spanish():  # type: ignore[no-untyped-def]
    """These read the Spanish sheets; ``test_drawing_language.py`` the English ones."""
    with drawing_language("es"):
        yield


EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def _plate(node_id: int, **kw: float) -> BasePlateDesign:
    data = dict(
        n_length=0.45, b_width=0.35, tp=0.025, fc=21e6, rod_diameter=0.019,
        rod_offset=0.15, rod_spacing=0.2, edge_distance=0.075, embedment=0.3,
    )  # fmt: skip
    data.update(kw)
    return BasePlateDesign(node_id=node_id, **data)  # type: ignore[arg-type]


@pytest.fixture
def warehouse():  # type: ignore[no-untyped-def]
    """The gable warehouse (W14X48 columns) with two plate designs and one shear tab."""
    project = load_project(EXAMPLES / "warehouse_gable.osmodel")
    if project.design is None:
        project.design = DesignSettings()
    base = sorted((n for n in project.nodes if any(n.restraint)), key=lambda n: n.id)
    project.design.base_plates = [_plate(n.id) for n in base[:4]]
    project.design.base_plates.append(
        _plate(base[5].id, rods_total=6, rods_tension=3, rod_offset=0.19, rod_spacing=0.12)
    )
    sections = {s.id: s.name for s in project.sections}
    beam = next(
        e for e in project.elements if sections.get(getattr(e, "section_id", 0)) == "W16X40"
    )
    project.design.shear_tabs = [
        ShearTabDesign(
            element_id=beam.id, end="i", bolts=3, bolt_diameter=0.01905, spacing=0.0762,
            edge_vertical=0.0381, edge_horizontal=0.0381, weld_to_bolts=0.0762, tp=0.00953,
            weld_leg=0.00635, fexx=482.6e6,
        )
    ]  # fmt: skip
    return project


def test_equal_plates_share_a_mark_and_know_their_column(warehouse) -> None:  # type: ignore[no-untyped-def]
    types = connections.plate_types(warehouse)
    assert [t.mark for t in types] == ["PB-1", "PB-2"]
    assert len(types[0].nodes) == 4 and len(types[1].nodes) == 1
    assert types[0].column == "W14X48"
    assert types[0].shape is not None and types[0].shape.d == pytest.approx(350.5, abs=0.5)


def test_rods_follow_the_rows_of_the_check() -> None:
    plate = _plate(1, rods_total=6, rods_tension=2, rod_offset=0.15, rod_spacing=0.2)
    rods = connections.rod_positions(plate, 1000.0)
    # Two at +f, two at -f, the other two on the centre line, 200 apart.
    assert sorted(rods) == [
        (-150.0, -100.0), (-150.0, 100.0), (0.0, -100.0), (0.0, 100.0),
        (150.0, -100.0), (150.0, 100.0),
    ]  # fmt: skip


def test_bolt_grades_read_in_spanish() -> None:
    assert connections.bolt_grade_text("A325-N") == (
        "ASTM F3125 A325 (ROSCA INCLUIDA EN EL PLANO DE CORTE)"
    )
    assert connections.bolt_grade_text("A490-X").endswith("(ROSCA EXCLUIDA EN EL PLANO DE CORTE)")


def test_sheets_follow_the_footing_details(warehouse) -> None:  # type: ignore[no-untyped-def]
    listed = dict(sheets.available_sheets(warehouse))
    assert listed["S-501"] == "Detalles de placas base PB-1, PB-2"
    assert listed["S-502"] == "Detalles de conexiones de corte PC-1"


@pytest.mark.parametrize("sheet_id", ["S-501", "S-502"])
def test_detail_sheets_audit_clean_and_list_what_is_pending(warehouse, sheet_id: str) -> None:  # type: ignore[no-untyped-def]
    from ezdxf import bbox

    sheet = sheets.build_sheet(warehouse, sheet_id, "A3")
    assert not sheet.doc.audit().has_errors
    texts = [e for e in sheet.doc.layout(sheet_id).query("TEXT") if e.dxf.text.strip()]
    boxes = [(e.dxf.text, bbox.extents([e])) for e in texts]
    for (ta, a), (tb, b) in itertools.combinations(boxes, 2):
        overlap = (
            min(a.extmax.x, b.extmax.x) - max(a.extmin.x, b.extmin.x) > 1.0
            and min(a.extmax.y, b.extmax.y) - max(a.extmin.y, b.extmin.y) > 1.0
        )
        assert not overlap, (ta, tb)
    content = {e.dxf.text for e in texts}
    if sheet_id == "S-501":
        assert "PL 25x350x450 A36" in content
        assert "4 ANCLAS Ø19 ASTM F1554 Gr. 36, EMB. 300" in content
        assert sheet.undefined[0].startswith("Soldadura, mortero")
    else:
        assert "PL 10x114x229 A36" in content
        assert sheet.undefined == ["Tipo de junta de los pernos (PC-1)"]
        model = {e.dxf.text for e in sheet.doc.modelspace().query("TEXT")}
        # AWS A2.4 fillet both sides, 6 mm, electrode in the tail.
        assert {"6", "E70XX"} <= model
