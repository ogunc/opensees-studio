"""The release scan finds a SAP2000 file or a licence number, however deep it is packed.

Every leaked text here is made up, and put together at run time: no tracked file
may hold the table that opens a SAP2000 file.
"""

from __future__ import annotations

import io
import marshal
import struct
import zipfile
import zlib
from pathlib import Path

import pytest
import yaml

from tools import scan_bundles

ROOT = Path(__file__).resolve().parents[2]
CONTROL = (
    "TABLE:  " + '"PROGRAM ' + 'CONTROL"\n   ProgramName=X   CurrUnits="KN, m, C"\n'
).encode()
NUMBER = b"License" + b"Num=" + b"0000*MADEUP0000"


def _executable(modules: dict[str, bytes]) -> bytes:
    """A program with the module archive PyInstaller appends to it."""
    body, table = b"", []
    for name, code in modules.items():
        packed = zlib.compress(code)
        table.append((name, (0, 12 + len(body), len(packed))))
        body += packed
    head = b"PYZ\0" + b"3.12" + struct.pack("!i", 12 + len(body))
    return b"MZ boot loader PYZ\0 text" + head + body + marshal.dumps(table)


def _bundle(folder: Path, files: dict[str, bytes], modules: dict[str, bytes] | None = None) -> None:
    program = _executable({"app": b"print()", **(modules or {})})
    with zipfile.ZipFile(folder / "OpenSeesStudio-0.0.0-linux.zip", "w") as bundle:
        for name, data in {"app/OpenSeesStudio": program, **files}.items():
            bundle.writestr(name, data)


def _nested(name: str, data: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as inner:
        inner.writestr(name, data)
    return buffer.getvalue()


def test_a_clean_bundle_passes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    text = b'if license_number == "": TABLE names: "PROGRAM CONTROL" serial number of a case: 12'
    _bundle(tmp_path, {"app/LICENSE.txt": b"MIT License. Copyright 2026", "app/a.py": text})
    assert scan_bundles.main([str(tmp_path)]) == 0
    assert "1 of them packed modules" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("files", "modules"),
    [
        ({"app/data/model.S2K": b"x"}, {}),
        ({"app/data/model.$2k": b"x"}, {}),
        ({"app/data/model.sdb": b"x"}, {}),
        ({"app/data/notes.txt": CONTROL}, {}),
        ({"app/data/notes.txt": NUMBER}, {}),
        ({"app/lib.zip": _nested("deep.txt", NUMBER)}, {}),
        ({"app/lib.zip": _nested("deep.e2k", b"x")}, {}),
        ({}, {"services.reader": NUMBER}),
    ],
    ids=["s2k", "$2k", "sdb", "table", "number", "zip-number", "zip-name", "module"],
)
def test_a_leak_stops_the_release(
    files: dict[str, bytes],
    modules: dict[str, bytes],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _bundle(tmp_path, files, modules)
    assert scan_bundles.main([str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "::error::" in out and "Nothing is published." in out
    assert "MADEUP" not in out  # the log of the workflow is public


def test_a_bundle_that_cannot_be_read_whole_is_no_pass(tmp_path: Path) -> None:
    assert scan_bundles.main([str(tmp_path)]) == 1  # no bundle at all
    with zipfile.ZipFile(tmp_path / "OpenSeesStudio-0.0.0-linux.zip", "w") as bundle:
        bundle.writestr("app/OpenSeesStudio", b"no module archive in here")
    assert scan_bundles.main([str(tmp_path)]) == 1


def test_a_folder_unpacked_from_an_appimage_is_read(tmp_path: Path) -> None:
    (tmp_path / "usr").mkdir()
    (tmp_path / "usr" / "OpenSeesStudio").write_bytes(_executable({"app": b"print()"}))
    assert scan_bundles.scan_folder(tmp_path).findings == []
    (tmp_path / "usr" / "model.sdb").write_bytes(b"x")
    assert scan_bundles.scan_folder(tmp_path).findings == ["usr/model.sdb: a SAP2000 file name"]


def test_the_workflow_scans_before_anything_leaves_the_runner() -> None:
    text = (ROOT / ".github/workflows/desktop.yml").read_text(encoding="utf-8")
    jobs = yaml.safe_load(text)["jobs"]
    for job, public in (("bundle", "actions/upload-artifact"), ("publish", "action-gh-release")):
        steps = jobs[job]["steps"]
        scans = [i for i, s in enumerate(steps) if "tools/scan_bundles.py" in s.get("run", "")]
        leaves = [i for i, s in enumerate(steps) if public in s.get("uses", "")]
        assert len(scans) == 1 and len(leaves) == 1 and scans[0] < leaves[0], job
        assert not {"if", "continue-on-error"} & set(steps[scans[0]]), job
