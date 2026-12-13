"""Spreadsheets: XLSX and ODS written by hand, every digit kept, one sheet per table."""

from __future__ import annotations

import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from opensees_studio.services.result_tables import ResultTable
from opensees_studio.services.results_workbook import stack
from opensees_studio.services.workbook import Sheet, sheet_names, write_workbook

THIRD = 1.0 / 3.0
MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
TABLE = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
OFFICE = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"


def _sheets() -> list[Sheet]:
    table = ResultTable("Reactions", ["Node", "Fz [kN]"], [[1, THIRD], [2, -2.5e-7]])
    table.notes.append("A note <with> & characters")
    return [Sheet("Reactions", table), Sheet("Reactions", ResultTable("Empty", ["A"]))]


def test_sheet_names_are_valid_and_unique() -> None:
    assert sheet_names(["a/b", "A/B", "x" * 40, "[?]"]) == ["a-b", "A-B (2)", "x" * 31, "---"]


def test_xlsx_keeps_every_digit_and_names_each_sheet(tmp_path: Path) -> None:
    path = write_workbook(_sheets(), tmp_path / "r.xlsx")
    with zipfile.ZipFile(path) as package:
        workbook = ET.fromstring(package.read("xl/workbook.xml"))
        names = [s.get("name") for s in workbook.iter(f"{MAIN}sheet")]
        sheet = ET.fromstring(package.read("xl/worksheets/sheet1.xml"))
        assert package.testzip() is None
    assert names == ["Reactions", "Reactions (2)"]
    values = [v.text for v in sheet.iter(f"{MAIN}v")]
    assert repr(THIRD) in values and repr(-2.5e-7) in values
    texts = [t.text for t in sheet.iter(f"{MAIN}t")]
    assert "A note <with> & characters" in texts
    assert float(values[values.index(repr(THIRD))]) == THIRD


def test_ods_keeps_every_digit_and_starts_with_its_mimetype(tmp_path: Path) -> None:
    path = write_workbook(_sheets(), tmp_path / "r.ods")
    with zipfile.ZipFile(path) as package:
        first = package.infolist()[0]
        assert first.filename == "mimetype"
        assert first.compress_type == zipfile.ZIP_STORED
        content = ET.fromstring(package.read("content.xml"))
    tables = list(content.iter(f"{TABLE}table"))
    assert [t.get(f"{TABLE}name") for t in tables] == ["Reactions", "Reactions (2)"]
    floats = [
        c.get(f"{OFFICE}value")
        for c in tables[0].iter(f"{TABLE}table-cell")
        if c.get(f"{OFFICE}value-type") == "float"
    ]
    assert float(floats[floats.index(repr(THIRD))]) == THIRD


def test_another_extension_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=r"\.xlsx or \.ods"):
        write_workbook(_sheets(), tmp_path / "r.xls")


def test_stacking_leads_each_row_with_its_case_and_merges_the_columns() -> None:
    case = ResultTable("", ["Node", "U1 [m]"], [[1, 0.5]])
    envelope = ResultTable("", ["Node", "Bound", "U1 [m]"], [[1, "Max", 0.7], [1, "Min", 0.1]])
    table = stack("Displacements", [("DEAD", case), ("ENV", envelope)])
    assert table.columns == ["Case or combination", "Node", "Bound", "U1 [m]"]
    assert table.rows == [["DEAD", 1, "", 0.5], ["ENV", 1, "Max", 0.7], ["ENV", 1, "Min", 0.1]]
