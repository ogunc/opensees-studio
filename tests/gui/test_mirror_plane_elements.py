"""A mirrored quad, triangle or brick keeps its joints counter-clockwise (slice I6).

A mirror turns the image round the other way; OpenSees would then give it a negative
stiffness and answer with every displacement of the wrong sign.
"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from opensees_studio.commands.transforms import MirrorCommand
from opensees_studio.core.model_check import review_model
from opensees_studio.viewmodels import ProjectViewModel
from tests.integration.test_every_command_form import _MODELS

pytestmark = pytest.mark.gui


@pytest.mark.parametrize("plane", ["XY", "YZ", "XZ"])
@pytest.mark.parametrize(
    "name", ["QuadElement-quad-PlaneStrain2D", "Tri31-PlaneStrain2D", "Brick-stdBrick"]
)
def test_the_mirror_image_runs_the_right_way_round(qtbot, name: str, plane: str) -> None:  # type: ignore[no-untyped-def]
    vm = ProjectViewModel()
    project = _MODELS[name]()
    vm.adopt(project)
    before = len(project.elements)
    vm.undo_stack.push(
        MirrorCommand(vm, {n.id for n in project.nodes}, {e.id for e in project.elements}, plane)
    )
    assert len(vm.project.elements) == 2 * before
    assert not [f for f in review_model(vm.project).findings if f.code == "joint_order"]
