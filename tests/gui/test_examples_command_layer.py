"""The examples solved from published scripts can be built through the interface's commands.

Each one is rebuilt with :func:`tests.gui._command_replay.replay`: a blank
project as File → New makes it, then the commands of the dialogs and tools
(libraries, joints, restraints, masses, elements, constraints, series, patterns,
loads and cases). The project that comes out must save to the bytes of the
committed ``.osmodel``, which the analysis CLI solves in
``tests/integration/test_<name>.py`` against the original script.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("PySide6")

from opensees_studio.services import load_project, save_project
from tests.gui._command_replay import replay

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

SOLVED_FROM_SCRIPTS = [
    "elastoplastic_sdof",
    "bathe_model_problem",
    "steel_mrf_2storey",
    "curved_arch",
    "steel_mrf_leaning_column",
    "double_layer_dome",
    "rc_frame_3d",
]


@pytest.mark.gui
@pytest.mark.parametrize("name", SOLVED_FROM_SCRIPTS)
def test_the_commands_build_the_committed_example(qtbot: Any, tmp_path: Path, name: str) -> None:
    from opensees_studio.viewmodels.project_vm import ProjectViewModel

    committed = EXAMPLES / f"{name}.osmodel"
    vm = ProjectViewModel()
    project = replay(vm, load_project(committed))
    assert vm.undo_stack.count() > 0
    rebuilt = save_project(project, tmp_path / committed.name)
    assert rebuilt.read_bytes().replace(b"\r\n", b"\n") == committed.read_bytes().replace(
        b"\r\n", b"\n"
    )
    # Undoing every command leaves the blank project.
    while vm.undo_stack.canUndo():
        vm.undo_stack.undo()
    assert not vm.project.nodes and not vm.project.analyses
