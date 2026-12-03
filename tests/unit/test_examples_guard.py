"""The guard that keeps tests out of ``examples/`` sees every kind of change."""

from __future__ import annotations

import os
from pathlib import Path

from tests.examples_guard import changes, snapshot


def test_guard_reports_added_changed_and_removed_files(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    (tmp_path / "kept.osmodel").write_text("{}")
    (tmp_path / "edited.osmodel").write_text("{}")
    (tmp_path / "gone.osmodel").write_text("{}")
    (tmp_path / "data" / "motion.txt").write_text("0.0")
    before = snapshot(tmp_path)

    (tmp_path / "edited.osmodel").write_text('{"a": 1}')
    (tmp_path / "gone.osmodel").unlink()
    (tmp_path / "data" / "cantilever_results.sqlite").write_bytes(b"x")

    assert changes(before, snapshot(tmp_path)) == [
        "added data/cantilever_results.sqlite",
        "removed gone.osmodel",
        "changed edited.osmodel",
    ]


def test_guard_sees_a_rewrite_with_the_same_size(tmp_path: Path) -> None:
    path = tmp_path / "model.osmodel"
    path.write_text("{}")
    os.utime(path, ns=(1_000_000_000, 1_000_000_000))
    before = snapshot(tmp_path)
    path.write_text("{}")
    assert changes(before, snapshot(tmp_path)) == ["changed model.osmodel"]


def test_guard_ignores_bytecode_caches(tmp_path: Path) -> None:
    before = snapshot(tmp_path)
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "example.cpython-312.pyc").write_bytes(b"\0")
    assert changes(before, snapshot(tmp_path)) == []
