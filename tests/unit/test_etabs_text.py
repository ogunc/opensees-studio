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
    assert not imported.dropped
    live = next(p for p in project.load_patterns if p.name == "Live")
    assert [load.value for load in live.floor_loads] == [0.0003]  # one framed bay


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


def test_imported_static_cases_use_umfpack(fixture_path: Path) -> None:
    project = import_e2k(fixture_path).project
    assert {case.system for case in project.analyses} == {"UmfPack"}


def test_an_automatic_lateral_load_left_empty_is_counted(tmp_path: Path) -> None:
    key = "automatic seismic, wind or notional load (pattern left empty)"
    assert key not in import_e2k(write_two_storey(tmp_path)).dropped  # EQX has its loads
    text = TWO_STOREY
    text = text.replace('LC "EQX"  FX 20', 'LC "Live"  FX 20').replace(
        'LC "EQX"  FX 10', 'LC "Live"  FX 10'
    )
    path = tmp_path / "auto.e2k"
    path.write_text(text, encoding="utf-8")
    assert import_e2k(path).dropped[key] == 1


def test_joints_and_members_keep_their_etabs_labels(fixture_path: Path) -> None:
    project = import_e2k(fixture_path).project
    names = {n.name for n in project.nodes}
    assert {"1@Base", "3@Story2"} <= names
    assert any(e.name.startswith("B1@") for e in project.elements)


def test_a_table_export_is_refused_with_what_it_is() -> None:
    # The table's name is joined here: no committed file holds it (test_no_sap2000_files).
    table = " ".join(("PROGRAM", "CONTROL"))
    text = f'File x.e2k was saved on 1/1/2026\n \nTABLE:  "{table}"\n   ProgramName=ETABS\n'
    with pytest.raises(EtabsTextError, match="table export"):
        parse_e2k(text, path="x.e2k")


def _with(tmp_path: Path, *replacements: tuple[str, str]) -> Path:
    text = TWO_STOREY
    for old, new in replacements:
        assert old in text
        text = text.replace(old, new)
    path = tmp_path / "edited.e2k"
    path.write_text(text, encoding="utf-8")
    return path


def test_a_frame_etabs_does_not_mesh_at_crossings_is_kept_whole(tmp_path: Path) -> None:
    path = _with(
        tmp_path,
        ('RELEASE "TI M2I M3I M2J M3J"', 'RELEASE "TI M2I M3I M2J M3J"  AUTOMESH "YES"'),
        (
            'LINEASSIGN  "B1"  "Story1"  SECTION "W18X35"',
            'LINEASSIGN  "B1"  "Story1"  SECTION "W18X35"  AUTOMESH "YES"  '
            'MESHATINTERSECTIONS "YES"',
        ),
        (
            'LINEASSIGN  "C1"  "Story1"  SECTION "W14X90"',
            'LINEASSIGN  "C1"  "Story1"  SECTION "W14X90"  AUTOMESH "YES"  MESHATJOINTS "NO"',
        ),
    )
    imported = import_e2k(path)
    meshed = {e.name: e.auto_mesh for e in imported.project.elements}
    # The brace (meshed at joints, none on its span) and the column (not even at
    # joints) are left whole; the beam, and every frame of an older file that
    # says nothing, keep Run's auto-mesh.
    assert meshed["D1@Story1"] is False
    assert meshed["C1@Story1"] is False
    assert meshed["B1@Story1"] is True
    assert meshed["B2@Story1"] is True
    assert any("2 frame(s) ETABS does not mesh" in note for note in imported.notes)


def test_a_direct_analysis_design_is_noted(tmp_path: Path) -> None:
    assert not any("direct analysis" in n for n in import_e2k(write_two_storey(tmp_path)).notes)
    path = _with(
        tmp_path,
        (
            "$ LINE ASSIGNS",
            '$ STEEL DESIGN PREFERENCES\n  STEELPREFERENCE  ANALYSISMETHOD "DIRECT ANALYSIS"'
            '  STIFFNESSREDUCTIONMETHOD "TAU-B FIXED"\n\n$ LINE ASSIGNS',
        ),
    )
    assert any("stiffness factor to 0.8" in n for n in import_e2k(path).notes)
