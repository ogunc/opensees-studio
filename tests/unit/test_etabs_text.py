"""ETABS text (.e2k) read into a project through the SAP2000 tables.

The model is hand-written (no file ETABS saved enters the repository; it is
written at run time by ``tests/e2k_text.py``): two
storeys of four W14X90 columns, W18X35 beams, one HSS brace, a rigid
diaphragm on Story1, and point, frame and area loads.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from opensees_studio.services.etabs_text import (
    EtabsTextError,
    import_e2k,
    parse_e2k,
)
from tests.e2k_text import TWO_STOREY, write_two_storey


@pytest.fixture
def fixture_path(tmp_path: Path) -> Path:
    return write_two_storey(tmp_path)


def test_a_line_record_keeps_its_points_and_type() -> None:
    e2k = parse_e2k('$ LINE CONNECTIVITIES\n  LINE "C1" COLUMN "1" "2" 1\n')
    (record,) = e2k.records("LINE CONNECTIVITIES", "LINE")
    assert record.names == ["C1", "1", "2"]
    assert record.kind == "COLUMN" and record.numbers == ["1"]


def test_key_value_pairs_take_quoted_values() -> None:
    e2k = parse_e2k('$ POINT ASSIGNS\n  POINTASSIGN "1" "Base" RESTRAINT "UX UY UZ"\n')
    (record,) = e2k.records("POINT ASSIGNS")
    assert record.names == ["1", "Base"] and record.values == {"RESTRAINT": "UX UY UZ"}


def test_the_fixture_becomes_a_storeyed_frame(fixture_path: Path) -> None:
    imported = import_e2k(fixture_path)
    project = imported.project
    assert [(s.name, s.elevation) for s in project.storeys] == [
        ("Story1", 168.0),
        ("Story2", 312.0),
    ]
    assert len(project.nodes) == 12  # four points on the base and on each storey
    assert len(project.elements) == 17  # 8 columns, 8 beams, 1 brace
    assert {node.coords[2] for node in project.nodes} == {0.0, 168.0, 312.0}
    assert len(project.diaphragms) == 1
    assert "kip" in imported.source_units.lower()
    assert imported.dropped["area object (floor or wall)"] == 1
    assert imported.dropped["area load"] == 1
    assert "Not imported: 1 area load, 1 area object" in imported.summary()


def test_cases_patterns_and_combinations_come_across(fixture_path: Path) -> None:
    project = import_e2k(fixture_path).project
    assert {case.name for case in project.analyses} == {"Dead", "Live", "EQX"}
    assert {pattern.name for pattern in project.load_patterns} >= {
        "Dead",
        "Live",
        "EQX",
    }
    (combo,) = project.combinations
    assert combo.name == "1.2D+1.6L"


def test_a_file_without_sections_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "empty.e2k"
    path.write_text("just text\n", encoding="utf-8")
    with pytest.raises(EtabsTextError, match="no ETABS section"):
        import_e2k(path)


def test_an_assignment_to_an_undefined_line_is_refused(tmp_path: Path) -> None:
    text = TWO_STOREY.replace('LINEASSIGN  "D1"', 'LINEASSIGN  "D9"')
    path = tmp_path / "bad.e2k"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(EtabsTextError, match="'D9' is not defined"):
        import_e2k(path)
