"""File → Export → Drawings in two languages: English unless Spanish is asked for."""

from __future__ import annotations

import itertools
import string
from pathlib import Path
from typing import Any

import pytest

from opensees_studio.core.design.base_plate import BasePlateDesign
from opensees_studio.core.design.footing import FootingDesign
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.drawings.texts import TEXT, current_drawing_language, drawing_language
from opensees_studio.core.i18n import resource
from opensees_studio.services import load_project
from opensees_studio.services.drawings import sheets
from tests.english import foreign_words

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def _fields(text: str) -> set[str]:
    return {name for _t, name, _s, _c in string.Formatter().parse(text) if name is not None}


def test_both_languages_have_the_same_texts() -> None:
    english, spanish = resource("en_drawings"), resource("es_drawings")
    assert list(english) == list(spanish)
    for key, text in spanish.items():
        assert type(english[key]) is type(text), key
        if isinstance(text, list):
            assert len(english[key]) == len(text), key
        else:
            assert _fields(english[key]) == _fields(text), key
            # A text joined to others keeps its spaces.
            assert english[key][:1].isspace() == text[:1].isspace(), key
            assert english[key][-1:].isspace() == text[-1:].isspace(), key


def test_the_english_texts_are_english() -> None:
    texts = itertools.chain.from_iterable(
        text if isinstance(text, list) else [text] for text in resource("en_drawings").values()
    )
    assert [t for t in texts if foreign_words(t)] == []


def test_the_language_holds_inside_its_block_only() -> None:
    assert current_drawing_language() == "en"
    with drawing_language("es"):
        assert TEXT["pending"] == "POR DEFINIR"
    assert TEXT["pending"] == "TO BE DEFINED"
    with pytest.raises(ValueError, match="No drawing texts"), drawing_language("fr"):
        pass


@pytest.fixture(scope="module")
def warehouse() -> Any:
    """The gable warehouse with a footing and a base plate under each column."""
    project = load_project(EXAMPLES / "warehouse_gable.osmodel")
    project.design = project.design or DesignSettings()
    base = [n.id for n in project.nodes if any(n.restraint)]
    project.design.base_plates = [
        BasePlateDesign(
            node_id=k, n_length=0.45, b_width=0.35, tp=0.025, fc=21e6, rod_diameter=0.019,
            rod_offset=0.15, rod_spacing=0.2, edge_distance=0.075, embedment=0.3,
        )
        for k in base
    ]  # fmt: skip
    project.design.footings = [
        FootingDesign(
            node_id=k, length_x=2.0, width_y=2.0, thickness=0.5, column_x=0.5, column_y=0.5,
            pedestal_height=0.8, soil_cover=0.5, fc=21e6, fy=420e6, cover=0.075,
            bar_x_diameter=0.016, bar_x_spacing=0.2, bar_y_diameter=0.016, bar_y_spacing=0.2,
            concrete_weight=23.6e3, soil_weight=18e3, bearing_allowable=150e3,
        )
        for k in base
    ]  # fmt: skip
    return project


def _sheet_ids() -> list[str]:
    return ["S-001", "S-100", "S-101", "S-201", "S-501", "S-502", "S-601", "S-602"]


def test_every_kind_of_sheet_is_there(warehouse: Any) -> None:
    listed = dict(sheets.available_sheets(warehouse))
    assert set(_sheet_ids()) <= set(listed)
    assert listed["S-001"] == "General notes and symbols"
    assert dict(sheets.available_sheets(warehouse, "es"))["S-001"] == (
        "Notas generales y simbología"
    )


@pytest.mark.parametrize("sheet_id", _sheet_ids())
def test_an_english_sheet_has_no_spanish_and_no_text_over_another(
    warehouse: Any, sheet_id: str
) -> None:
    from ezdxf import bbox

    sheet = sheets.build_sheet(warehouse, sheet_id, "auto")
    assert not sheet.doc.audit().has_errors
    words = [
        e.dxf.text
        for name in sheet.doc.layout_names()
        for e in sheet.doc.layout(name).query("TEXT")
    ]
    assert len(words) > 10
    assert [t for t in [*words, *sheet.undefined, *sheet.notes] if foreign_words(t)] == []
    on_paper = [e for e in sheet.doc.layout(sheet_id).query("TEXT") if e.dxf.text.strip()]
    boxes = [(e.dxf.text, bbox.extents([e])) for e in on_paper]
    for (ta, a), (tb, b) in itertools.combinations(boxes, 2):
        overlap = (
            min(a.extmax.x, b.extmax.x) - max(a.extmin.x, b.extmin.x) > 1.0
            and min(a.extmax.y, b.extmax.y) - max(a.extmin.y, b.extmin.y) > 1.0
        )
        assert not overlap, (ta, tb)


def test_the_export_takes_the_language(warehouse: Any, tmp_path: Path) -> None:
    for language, text in (("en", "GENERAL NOTES"), ("es", "NOTAS GENERALES")):
        folder = tmp_path / language
        sheets.export_drawings(warehouse, folder, size="auto", pdf=False, language=language)
        assert text in (folder / "S-001.dxf").read_text(encoding="utf-8", errors="ignore")
