"""Each window keeps its own autosave of a never-saved project (audit B9)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from opensees_studio.core import Node, Project
from opensees_studio.services import persistence
from opensees_studio.services.persistence import (
    RUN_SNAPSHOT_SUFFIX,
    adopt_untitled_snapshot,
    orphaned_untitled_snapshots,
    run_snapshot_path,
    write_run_snapshot,
)
from opensees_studio.services.process_alive import process_alive


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("OPENSEES_STUDIO_DATA_DIR", str(tmp_path))
    return tmp_path


def _dead_pid() -> int:
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    return child.pid


def _snapshot(folder: Path, stem: str, mtime: float) -> Path:
    path = folder / f"{stem}{RUN_SNAPSHOT_SUFFIX}"
    path.write_text("{}", encoding="utf-8")
    os.utime(path, (mtime, mtime))
    return path


def test_process_alive_tells_a_running_process_from_a_finished_one() -> None:
    assert process_alive(os.getpid())
    assert not process_alive(_dead_pid())
    assert not process_alive(0)


def test_two_instances_write_two_files(data_dir: Path) -> None:
    mine = write_run_snapshot(Project(), None)
    assert mine.name == f"untitled-{os.getpid()}{RUN_SNAPSHOT_SUFFIX}"
    assert run_snapshot_path(None) == mine


def test_only_the_snapshots_of_closed_windows_are_offered_newest_first(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_run_snapshot(Project(), None)  # this window's own: never offered
    alive = _snapshot(data_dir, "untitled-424242", 3000.0)
    crashed = _snapshot(data_dir, "untitled-515151", 2000.0)
    legacy = _snapshot(data_dir, "untitled", 1000.0)  # the shared name of older builds
    _snapshot(data_dir, "untitled-notapid", 4000.0)
    monkeypatch.setattr(persistence, "process_alive", lambda pid: pid == 424242)
    assert orphaned_untitled_snapshots() == [crashed, legacy]
    assert alive.is_file()


def test_a_recovered_snapshot_becomes_this_windows_own(data_dir: Path) -> None:
    project = Project(nodes=[Node(id=1, coords=(0.0, 0.0, 0.0))])
    pid = _dead_pid()
    orphan = data_dir / f"untitled-{pid}{RUN_SNAPSHOT_SUFFIX}"
    orphan.write_text(persistence._project_json(project), encoding="utf-8")
    assert orphaned_untitled_snapshots() == [orphan]

    own = adopt_untitled_snapshot(orphan)
    assert own == run_snapshot_path(None) and own.is_file()
    assert not orphan.exists()
    assert orphaned_untitled_snapshots() == []


def test_no_data_folder_means_nothing_to_recover(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("OPENSEES_STUDIO_DATA_DIR", str(tmp_path / "missing"))
    assert orphaned_untitled_snapshots() == []
