"""A file that cannot be opened leaves the open model as it was.

File → Open on an empty, cut short, non-JSON or newer file shows the loader's
message and changes nothing: the same project object, its bytes, its path, its
undo history and whether it has unsaved changes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtWidgets import QMessageBox

from opensees_studio.commands import AddNodesCommand
from opensees_studio.core import Node
from opensees_studio.services.persistence import SCHEMA_VERSION, _project_json

pytestmark = pytest.mark.gui

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

DAMAGED = {
    "empty.osmodel": b"",
    "cut_short.osmodel": (EXAMPLES / "portal_frame.osmodel").read_bytes()[:2000],
    "not_json.osmodel": b"<project/>",
    "newer.osmodel": json.dumps({"schema_version": SCHEMA_VERSION + 1, "ndm": 2}).encode(),
}


def test_a_file_that_cannot_be_opened_leaves_the_open_model(  # type: ignore[no-untyped-def]
    qtbot, monkeypatch, tmp_path
) -> None:
    from opensees_studio.views.main_window import MainWindow

    shown: list[str] = []
    monkeypatch.setattr(
        QMessageBox, "critical", lambda _parent, title, text, *a, **k: shown.append(text)
    )
    window = MainWindow()
    qtbot.addWidget(window)
    try:
        vm = window._vm
        assert window.files.open_project(EXAMPLES / "portal_frame.osmodel")
        vm.apply_command(AddNodesCommand(vm, [Node(id=900, coords=(9.0, 0.0, 9.0))]))
        project, before = vm.project, _project_json(vm.project)
        for name, content in DAMAGED.items():
            path = tmp_path / name
            path.write_bytes(content)
            assert not window.files.open_project(path)
            assert shown and name in shown[-1], (name, shown[-1:])
            assert vm.project is project and _project_json(project) == before
            assert vm.path == EXAMPLES / "portal_frame.osmodel"
            assert vm.is_dirty and vm.undo_stack.count() == 1
        assert len(shown) == len(DAMAGED)
    finally:
        vm.undo_stack.clear()
        window.close()
