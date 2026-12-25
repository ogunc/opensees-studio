"""Sheet S-001 (general notes) and the DXF/PDF export of the drawings."""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest

from opensees_studio.core.drawings.general_notes import general_notes, title_block
from opensees_studio.core.drawings.texts import drawing_language
from opensees_studio.core.project import ProjectMeta, Revision
from opensees_studio.services import load_project
from opensees_studio.services.drawings import sheets


@pytest.fixture(autouse=True, scope="module")
def _in_spanish():  # type: ignore[no-untyped-def]
    """These read the Spanish sheets; ``test_drawing_language.py`` the English ones."""
    with drawing_language("es"):
        yield


EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


@pytest.fixture
def warehouse():  # type: ignore[no-untyped-def]
    return load_project(EXAMPLES / "warehouse_gable.osmodel")


def text_of(notes) -> str:  # type: ignore[no-untyped-def]
    return "\n".join(line for s in notes.sections for line in (s.title, *s.lines))


def test_notes_say_what_the_project_holds_and_nothing_else(warehouse) -> None:  # type: ignore[no-untyped-def]
    notes = general_notes(warehouse)
    text = text_of(notes)
    assert "ACERO: AISC 360-22 (LRFD)" in text
    assert "AISI S100-16" in text  # cold-formed purlins
    # Steel grades of the members, with their Fy in MPa.
    assert "FY = 344.738 MPa" in text
    # What the model does not know is pending, and listed once.
    for item in ("SISMO", "VIENTO", "ELECTRODOS", "CARGA VIVA DE DISEÑO"):
        assert f"{item}: POR DEFINIR" in text
        assert item in notes.undefined
    assert len(notes.undefined) == len(set(notes.undefined))
    assert "E70XX" not in text


def test_footings_and_base_plates_fill_the_foundation_notes() -> None:
    project = load_project(EXAMPLES / "girder_bridge_2span.osmodel")
    text = text_of(general_notes(project))
    assert "AASHTO LRFD BRIDGE DESIGN SPECIFICATIONS, 9.ª ED. (2020)" in text
    assert "FUNDACIONES" not in text  # nothing designed, no concrete members


def test_design_basis_fills_the_codes_and_loads(warehouse) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core.project import DesignBasis

    warehouse.meta.design_basis = DesignBasis(
        seismic_code="RNC-07",
        wind_code="RNC-07, Título IV",
        live_load="200 kg/m²",
        seismic_parameters="zona C",
    )
    dumped = warehouse.meta.model_dump(mode="json")["design_basis"]
    assert dumped == {
        "seismic_code": "RNC-07",
        "wind_code": "RNC-07, Título IV",
        "live_load": "200 kg/m²",
        "seismic_parameters": "zona C",
    }
    notes = general_notes(warehouse)
    text = text_of(notes)
    assert "SISMO: RNC-07" in text and "VIENTO: RNC-07, Título IV" in text
    assert "CARGA VIVA DE DISEÑO: 200 kg/m²" in text  # as typed: units keep their case
    assert "PARÁMETROS SÍSMICOS: zona C" in text
    assert notes.undefined[:2] == [
        "COMBINACIONES DE CARGA (NORMA)",
        "VELOCIDAD DE VIENTO Y EXPOSICIÓN",
    ]


def test_title_block_dashes_where_empty(warehouse) -> None:  # type: ignore[no-untyped-def]
    warehouse.meta.revisions = [Revision(code=c, date="2026-12-10") for c in "ABCD"]
    warehouse.meta.client = "municipio"
    data = title_block(warehouse, "S-001", "Notas", "SIN ESCALA")
    assert data["cliente"] == "MUNICIPIO"
    assert data["ubicacion"] == "-"
    assert data["reviso"] == "-"
    assert data["revisiones"] == ["B 2026-12-10", "C 2026-12-10", "D 2026-12-10"]


def test_new_meta_fields_keep_old_files_identical() -> None:
    meta = ProjectMeta(name="x")
    dumped = meta.model_dump(mode="json")
    for name in ("client", "location", "checked_by", "design_basis"):
        assert name not in dumped
    assert ProjectMeta(name="x", client="c").model_dump(mode="json")["client"] == "c"


def _text_boxes(doc, layout: str):  # type: ignore[no-untyped-def]
    from ezdxf import bbox

    out = []
    for entity in doc.layout(layout).query("TEXT"):
        box = bbox.extents([entity])
        if box.has_data and entity.dxf.text.strip():
            out.append((entity.dxf.text, box))
    return out


@pytest.mark.parametrize("size", ["A1", "A3"])
def test_sheet_audits_clean_and_no_text_overlaps(warehouse, size: str) -> None:  # type: ignore[no-untyped-def]
    sheet = sheets.general_notes_sheet(warehouse, size)
    assert not sheet.doc.audit().has_errors
    boxes = _text_boxes(sheet.doc, "S-001")
    assert len(boxes) > 30
    for (ta, a), (tb, b) in itertools.combinations(boxes, 2):
        overlap = (
            min(a.extmax.x, b.extmax.x) - max(a.extmin.x, b.extmin.x) > 0.2
            and min(a.extmax.y, b.extmax.y) - max(a.extmin.y, b.extmin.y) > 0.2
        )
        assert not overlap, (ta, tb)
    width, height = sheets.t.FORMATOS[size]
    for text, box in boxes:
        assert box.extmin.x >= 20.0 and box.extmax.x <= width - 10.0, text
        assert box.extmin.y >= 10.0 and box.extmax.y <= height - 10.0, text


def test_unknown_size_and_sheet_are_refused(warehouse) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(sheets.DrawingError):
        sheets.general_notes_sheet(warehouse, "A4")
    with pytest.raises(sheets.DrawingError):
        sheets.build_sheets(warehouse, ["S-199"])


def test_export_writes_dxf_and_pdf(warehouse, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    import ezdxf

    result = sheets.export_drawings(warehouse, tmp_path / "planos", size="A3")
    dxf = tmp_path / "planos" / "S-001.dxf"
    assert dxf in result.files
    doc = ezdxf.readfile(dxf)
    assert doc.dxfversion == "AC1027"  # R2013
    assert "S-001" in doc.layouts.names()
    assert {"S-GRID", "S-BEAM", "S-ANNO-TTLB"} <= {layer.dxf.name for layer in doc.layers}
    assert "SISMO" in result.undefined
    if sheets.pdf_available():
        import pymupdf

        pdf = tmp_path / "planos" / "S-001.pdf"
        page = pymupdf.open(pdf)[0]
        # A3 landscape at full size: 420 x 297 mm.
        assert page.rect.width == pytest.approx(420.0 / 25.4 * 72.0, abs=1.0)
        assert page.rect.height == pytest.approx(297.0 / 25.4 * 72.0, abs=1.0)
        assert not result.pdf_skipped
