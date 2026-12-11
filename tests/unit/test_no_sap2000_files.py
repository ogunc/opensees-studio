"""No SAP2000 model or output file is ever committed.

The repository is public, and a file SAP2000 writes carries licence information.
So no tracked file may have a SAP2000 model extension, and no tracked file may
hold the table that opens such a file (written here as a pattern, so this test
does not hold one itself). A test that needs SAP2000 text builds it at run time
under ``tmp_path`` (``tests/s2k_text.py``).
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

#: SAP2000 model and text file extensions (case is ignored).
FORBIDDEN_SUFFIXES = (".s2k", ".$2k", ".sdb", ".e2k")

#: The table at the top of every file SAP2000 writes (it carries the licence).
_CONTROL_TABLE = re.compile(rb'TABLE:\s*"PROGRAM\s+CONTROL"', re.IGNORECASE)


def _tracked_files() -> list[str]:
    git = shutil.which("git")
    if git is None or not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    out = subprocess.run([git, "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [name for name in out.decode("utf-8").split("\0") if name]


def test_no_tracked_file_has_a_sap2000_extension() -> None:
    found = [name for name in _tracked_files() if name.lower().endswith(FORBIDDEN_SUFFIXES)]
    assert not found, f"SAP2000 files must never be committed: {found}"


def test_no_tracked_file_holds_a_sap2000_control_table() -> None:
    found = []
    for name in _tracked_files():
        path = ROOT / name
        if not path.is_file():
            continue
        if _CONTROL_TABLE.search(path.read_bytes()):
            found.append(name)
    assert not found, f"files holding a SAP2000 control table must never be committed: {found}"


def test_the_ignore_file_keeps_them_out() -> None:
    lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    for suffix in FORBIDDEN_SUFFIXES:
        assert f"*{suffix}" in lines
