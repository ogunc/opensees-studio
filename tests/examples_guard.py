"""What a test must leave alone: the bundled ``examples/`` folder.

Tests work on copies under ``tmp_path``. ``tests/conftest.py`` takes a
snapshot of ``examples/`` before every test and fails the test that added,
changed or removed a file there. Standard library only, so it runs in the
headless job too.
"""

from __future__ import annotations

import os
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"

# Bytecode caches are written by the interpreter when an example script is
# imported, not by the test: they are not part of the examples.
_SKIPPED_DIRS = {"__pycache__"}

Snapshot = dict[str, tuple[int, int]]


def snapshot(root: Path = EXAMPLES) -> Snapshot:
    """Every file under ``root`` (ignored ones too) with its size and mtime in ns."""
    files: Snapshot = {}
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _SKIPPED_DIRS]
        for name in names:
            path = Path(folder) / name
            stat = path.stat()
            files[path.relative_to(root).as_posix()] = (stat.st_size, stat.st_mtime_ns)
    return files


def changes(before: Snapshot, after: Snapshot) -> list[str]:
    """One line per file added, changed or removed between two snapshots."""
    lines = [f"added {name}" for name in sorted(after.keys() - before.keys())]
    lines += [f"removed {name}" for name in sorted(before.keys() - after.keys())]
    lines += [
        f"changed {name}"
        for name in sorted(before.keys() & after.keys())
        if before[name] != after[name]
    ]
    return lines
