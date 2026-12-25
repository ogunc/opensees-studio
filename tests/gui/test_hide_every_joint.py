"""A viewport with every joint hidden draws, and shows the model again."""

from __future__ import annotations

import pytest

from opensees_studio.services.persistence import load_project
from opensees_studio.views.canvas3d.model_canvas import ModelCanvas
from tests.gui.interface_probe import EXAMPLES

pytestmark = pytest.mark.gui


@pytest.mark.parametrize("elements_too", [True, False], ids=["all", "joints only"])
def test_hiding_every_joint_draws_and_comes_back(qtbot, elements_too: bool) -> None:  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "building_office.osmodel")
    canvas = ModelCanvas()
    qtbot.addWidget(canvas)
    canvas._renderer.render(project)
    renderer = canvas._renderer
    nodes = {n.id for n in project.nodes}

    elements = {e.id for e in project.elements} if elements_too else set()
    canvas.set_hidden(nodes=nodes, elements=elements)
    assert renderer._node_actor is None
    canvas.selection.set_selection({project.nodes[0].id}, set())  # a hidden joint
    renderer.refresh_screen_sizes()
    renderer.render(project)  # any later change of the model redraws

    canvas.set_hidden(nodes=set(), elements=set())
    assert renderer._node_actor is not None
    assert renderer._node_pd.n_points == len(nodes)
