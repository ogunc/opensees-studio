"""Files other programs wrote: each import succeeds with a summary that names what it
left out, or stops with a message naming the file and the construct (slice 26 audit).

What was read during the audit (``tests/fixtures/outside/README.md``): the 158 Tcl
scripts of the OpenSees repository's ``EXAMPLES`` (145 import, 13 stop: 9 one-
dimensional models and 4 scripts with no ``model`` command) and the 30 IFC files of
buildingSMART's Sample-Test-Files (each stops: none holds an analytical model or a
member with an axis or an extrusion). Kept here: the buildingSMART structural file
(CC BY 4.0) and small scripts of our own for each construct that broke. Every importer
is also fed damaged copies of a file of its own kind: empty, truncated, in cp1254 and
in UTF-16 with a byte order mark, with CRLF and old Mac line ends, decimal commas, tabs,
very long lines. Nothing is downloaded.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytest.importorskip("ifcopenshell")

from opensees_studio.services import load_project
from opensees_studio.services.etabs_text import EtabsTextError, import_e2k
from opensees_studio.services.ifc_export import export_ifc
from opensees_studio.services.ifc_import import IfcImportError, import_ifc
from opensees_studio.services.sap2000_text import Sap2000TextError, import_s2k, project_to_s2k
from opensees_studio.services.tcl_import import TclImportError, import_tcl
from tests.e2k_text import TWO_STOREY

ROOT = Path(__file__).resolve().parents[2]
OUTSIDE = ROOT / "tests" / "fixtures" / "outside"
EXAMPLE = ROOT / "examples" / "building_office.osmodel"
ERRORS = (TclImportError, Sap2000TextError, IfcImportError, EtabsTextError)

TCL = """# Portal frame - Çerçeve
model basic -ndm 2 -ndf 3
node 1 0.0 0.0
node 2 0.0 3.0
node 3 4.0 3.0
node 4 4.0 0.0
fix 1 1 1 1
fix 4 1 1 1
geomTransf Linear 1
element elasticBeamColumn 1 1 2 0.01 2.0e11 1.0e-4 1
element elasticBeamColumn 2 2 3 0.01 2.0e11 1.0e-4 1
element elasticBeamColumn 3 3 4 0.01 2.0e11 1.0e-4 1
timeSeries Linear 1
pattern Plain 1 1 {
    load 2 1000.0 0.0 0.0
}
"""


def _import(path: Path):  # type: ignore[no-untyped-def]
    reader = {
        ".tcl": import_tcl,
        ".s2k": import_s2k,
        ".ifc": import_ifc,
        ".e2k": import_e2k,
    }[path.suffix]
    return reader(path)


def _counts(project) -> tuple[int, int]:  # type: ignore[no-untyped-def]
    return len(project.nodes), len(project.elements)


def test_a_model_command_without_ndf_takes_opensees_default() -> None:
    imported = import_tcl(OUTSIDE / "model_default_ndf.tcl")
    assert (imported.project.ndm, imported.project.ndf) == (2, 3)
    assert _counts(imported.project) == (2, 1)
    assert imported.project.nodes[0].restraint[:3] == (True, False, True)


def test_lists_and_fix_lines_build_the_model_the_script_describes() -> None:
    text = (OUTSIDE / "lists_and_fix_lines.tcl").read_text(encoding="utf-8")
    imported = import_tcl(OUTSIDE / "lists_and_fix_lines.tcl")
    project = imported.project
    # Counted from the script: 3 columns of joints on 4 levels, 3 members.
    assert _counts(project) == (12, 3)
    assert "element elasticBeamColumn" in text
    levels = sorted({round(n.coords[2], 9) for n in project.nodes})
    assert levels == [0.0, 3.0, 6.5, 9.5]
    held = sorted(n.id for n in project.nodes if any(n.restraint))
    assert held == [1, 2, 3], "fixY 0.0 holds the joints at the base"
    load = project.load_patterns[0].nodal_loads[0]
    assert load.node_id == 10 and load.forces[0] == pytest.approx(80.0)
    assert not imported.ignored.get("lindex") and not imported.ignored.get("fixY")


def test_a_stop_names_the_file_the_line_and_the_command() -> None:
    with pytest.raises(TclImportError, match=r"stops_at_a_line\.tcl, line 3, node: "):
        import_tcl(OUTSIDE / "stops_at_a_line.tcl")


def test_a_structural_ifc_with_only_meshes_stops_naming_what_it_holds() -> None:
    path = OUTSIDE / "Building-Structural-IFC4.ifc"
    with pytest.raises(IfcImportError) as stop:
        import_ifc(path)
    text = str(stop.value)
    assert text.startswith("Building-Structural-IFC4.ifc: no member or plate geometry")
    assert "6 Beam without an extruded body or axis" in text
    assert re.search(r"#\d+ IfcBeam \(shape IfcTriangulatedFaceSet\)", text)


def _variants(text: str, ext: str) -> dict[str, bytes]:
    non_ascii = (
        "$ Çerçeve şğı\n"
        if ext in (".s2k", ".e2k")
        else ("# Çerçeve şğı\n" if ext == ".tcl" else "")
    )
    if ext == ".ifc":
        cp = text.replace("FILE_NAME('", "FILE_NAME('Çerçeve ", 1)
    else:
        cp = non_ascii + text
    return {
        "empty": b"",
        "truncated": text[: len(text) // 2].encode(),
        "cp1254": cp.encode("cp1254"),
        "utf16bom": b"\xff\xfe" + cp.encode("utf-16-le"),
        "crlf": text.replace("\n", "\r\n").encode(),
        "cr": text.replace("\n", "\r").encode(),
        "decimal_comma": text.replace("0.0", "0,0").replace("3.0", "3,0").encode(),
        "tabs": text.replace(" ", "\t").encode(),
        "long_lines": text.replace("\n", " " * 5000 + "\n", 3).encode(),
    }


@pytest.fixture(scope="module")
def originals(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    project = load_project(EXAMPLE)
    folder = tmp_path_factory.mktemp("originals")
    export_ifc(project, folder / "model.ifc")
    return {
        ".tcl": TCL,
        ".s2k": project_to_s2k(project)[0],
        ".e2k": TWO_STOREY,
        ".ifc": (folder / "model.ifc").read_text(encoding="utf-8"),
    }


@pytest.mark.parametrize("ext", [".tcl", ".s2k", ".ifc", ".e2k"])
def test_damaged_files_import_or_stop_with_a_message(
    originals: dict[str, str], ext: str, tmp_path: Path
) -> None:
    reference = tmp_path / f"reference{ext}"
    reference.write_text(originals[ext], encoding="utf-8")
    full = _counts(_import(reference).project)
    for name, data in _variants(originals[ext], ext).items():
        path = tmp_path / f"{name}{ext}"
        path.write_bytes(data)
        try:
            imported = _import(path)
        except ERRORS as exc:  # a stop names the file
            assert path.name in str(exc) or name == "decimal_comma", (name, str(exc))
            assert (
                name not in ("crlf", "cr", "long_lines", "cp1254", "utf16bom") or ext == ".ifc"
            ), (
                name,
                str(exc),
            )
            continue
        counts = _counts(imported.project)
        if name in ("crlf", "cr", "cp1254", "long_lines") or (name == "utf16bom" and ext != ".ifc"):
            assert counts == full, (name, counts, full)  # nothing lost
        elif name == "empty":
            pytest.fail(f"an empty {ext} file imported: {counts}")
        else:
            # Whatever is missing is named in the summary.
            assert counts == full or imported.summary(), (name, counts)


def test_an_etabs_value_that_is_no_number_stops_naming_the_file(tmp_path: Path) -> None:
    path = tmp_path / "words.e2k"
    path.write_text(TWO_STOREY.replace("HEIGHT 144", "HEIGHT tall"), encoding="utf-8")
    with pytest.raises(EtabsTextError, match=r"words\.e2k: .*tall"):
        import_e2k(path)
    path.write_text(TWO_STOREY.replace("HEIGHT 144", "HEIGHT 144,5"), encoding="utf-8")
    with pytest.raises(EtabsTextError, match=r"words\.e2k, line \d+: 144,5 .*decimal comma"):
        import_e2k(path)
