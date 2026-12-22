"""Refuse a release bundle that holds a SAP2000 file or licence data.

    python tools/scan_bundles.py dist

Opens every ``.zip`` and ``.AppImage`` in the folder and reads each file in it,
the archives inside included: the Python modules PyInstaller packs into the
executable and any nested zip. ``desktop.yml`` runs it before a bundle is
uploaded and again before the release is published; any finding, a bundle that
cannot be read whole, or a folder without bundles stops the workflow.

It looks for SAP2000 model and output file names, for the table that opens a
file SAP2000 writes, and for a licence or serial number field with a value. A
finding names the file and the rule, never the text that matched: the log of the
workflow is public.
"""

from __future__ import annotations

import io
import marshal
import re
import stat
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

#: Model, text, backup and analysis files SAP2000 writes (case is ignored).
FORBIDDEN_SUFFIXES = (
    *(".s2k", ".$2k", ".sdb", ".e2k", ".$et", ".edb", ".msh"),
    *(".k_0", ".k_i", ".k_j", ".k_m", ".y", ".y_", ".y_1", ".y$$", ".y00", ".y01"),
)
RULES = {
    "a SAP2000 control table": re.compile(rb'(?i)TABLE:\s*"PROGRAM\s+CONTROL"\s*\r?\n\s*\w+='),
    "a licence field with a value": re.compile(
        rb"(?i)\blicen[sc]e(?:num|sci|level|ht|oob|key|id)\w*\s*=\s*\"?[^\s\"'{}(),;=]{2,}"
    ),
    "a licence or serial number": re.compile(
        rb"(?i)\b(?:licen[sc]e|serial|activation)[ _](?:num(?:ber)?|no|key|code|#)"
        rb"[\s\"':=#]{1,4}(?=[0-9A-Z*-]*[0-9*])[0-9A-Z*-]{6,}"
    ),
}
PYZ_MAGIC = b"PYZ\0"
MAX_DEPTH = 3


@dataclass
class Scan:
    """What was read of one bundle, and what must not be in it."""

    files: int = 0
    modules: int = 0
    findings: list[str] = field(default_factory=list)

    def look(self, name: str, data: bytes, depth: int = 0) -> None:
        """Check one file, then what is packed inside it."""
        self.files += 1
        if name.lower().endswith(FORBIDDEN_SUFFIXES):
            self.findings.append(f"{name}: a SAP2000 file name")
        self.findings.extend(f"{name}: {rule}" for rule, text in RULES.items() if text.search(data))
        if depth >= MAX_DEPTH:
            return
        if data[:4] == b"PK\3\4":
            with zipfile.ZipFile(io.BytesIO(data)) as inner:
                for info in inner.infolist():
                    if not info.is_dir():
                        self.look(f"{name}!{info.filename}", inner.read(info), depth + 1)
        for module, code in packed_modules(data):
            self.modules += 1
            self.look(f"{name}!{module}", code, MAX_DEPTH)


def packed_modules(data: bytes) -> Iterator[tuple[str, bytes]]:
    """The Python modules of every PyInstaller ``PYZ`` archive inside ``data``.

    The archive is its magic, the interpreter's, the position of a marshalled
    table of contents, and each module's code compressed with zlib. The magic also
    occurs by itself in the boot loader; only an archive with a table is read.
    """
    start = data.find(PYZ_MAGIC)
    while start >= 0:
        table = None
        if start + 12 <= len(data):
            (offset,) = struct.unpack_from("!i", data, start + 8)
            if 0 < offset < len(data) - start:
                try:
                    table = marshal.loads(data[start + offset :])
                except (ValueError, EOFError, TypeError):
                    table = None
        if isinstance(table, list | dict):
            entries = table.items() if isinstance(table, dict) else table
            for name, (_kind, position, length) in entries:
                if length:
                    packed = data[start + position : start + position + length]
                    yield str(name), zlib.decompress(packed)
        start = data.find(PYZ_MAGIC, start + len(PYZ_MAGIC))


def scan_zip(path: Path) -> Scan:
    scan = Scan()
    with zipfile.ZipFile(path) as bundle:
        for info in bundle.infolist():
            if not info.is_dir():
                scan.look(info.filename, bundle.read(info))
    return scan


def scan_folder(folder: Path) -> Scan:
    scan = Scan()
    for path in sorted(folder.rglob("*")):
        name = path.relative_to(folder).as_posix()
        if path.is_symlink():
            if name.lower().endswith(FORBIDDEN_SUFFIXES):
                scan.findings.append(f"{name}: a SAP2000 file name")
        elif path.is_file():
            scan.look(name, path.read_bytes())
    return scan


def scan_appimage(path: Path) -> Scan:
    """Unpack the image with its own runtime (Linux) and scan what comes out."""
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    with tempfile.TemporaryDirectory(prefix="appimage_") as folder:
        subprocess.run(
            [str(path.resolve()), "--appimage-extract"],
            cwd=folder,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        return scan_folder(Path(folder) / "squashfs-root")


def scan_bundle(path: Path) -> Scan:
    scan = scan_zip(path) if path.suffix == ".zip" else scan_appimage(path)
    if not scan.modules:
        # Every bundle carries the application's modules: none found is a format this
        # tool no longer reads, not a clean bundle.
        scan.findings.append("no packed Python module was found: the bundle was not read whole")
    return scan


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    folder = Path(argv[0])
    bundles = sorted([*folder.glob("*.zip"), *folder.glob("*.AppImage")])
    if not bundles:
        print(f"::error::No bundle to scan in {folder}.")
        return 1
    found = 0
    for path in bundles:
        scan = scan_bundle(path)
        found += len(scan.findings)
        print(f"{path.name}: {scan.files} files, {scan.modules} of them packed modules")
        for finding in scan.findings:
            print(f"::error::{path.name}: {finding}")
    print("Nothing is published." if found else "No SAP2000 file and no licence data.")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
