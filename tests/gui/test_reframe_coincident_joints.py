"""Fitting the view to a model whose joints are all at one point.

Springs between coincident joints (the SDOF and spring-chain examples) have no
size: the camera used to fit a box of 1e-10 around them and showed nothing but
the inside of the axis triad. The view now fits one unit of length around them.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from opensees_studio.core import Node, Project
from opensees_studio.views.canvas3d.model_canvas import ModelCanvas


@pytest.mark.gui
def test_joints_at_one_point_are_framed_with_a_unit_of_room(qtbot: Any) -> None:
    canvas = ModelCanvas()
    qtbot.addWidget(canvas)
    project = Project(
        ndm=2,
        ndf=3,
        nodes=[Node(id=1, coords=(0.0, 0.0, 0.0)), Node(id=2, coords=(0.0, 0.0, 0.0))],
    )
    canvas.show_project(project)
    bounds = canvas._model_bounds()
    assert bounds is not None
    assert bounds[1] - bounds[0] == pytest.approx(2.0)
    assert bounds[5] - bounds[4] == pytest.approx(2.0)
    canvas.reframe()
    near, far = canvas.renderer.GetActiveCamera().GetClippingRange()
    assert far - near > 1.0


@pytest.mark.gui
def test_a_model_with_a_size_keeps_its_five_percent_of_room(qtbot: Any) -> None:
    canvas = ModelCanvas()
    qtbot.addWidget(canvas)
    project = Project(
        ndm=2,
        ndf=3,
        nodes=[Node(id=1, coords=(0.0, 0.0, 0.0)), Node(id=2, coords=(10.0, 0.0, 4.0))],
    )
    canvas.show_project(project)
    bounds = canvas._model_bounds()
    assert bounds is not None
    assert (bounds[0], bounds[1]) == pytest.approx((-0.5, 10.5))
    assert (bounds[4], bounds[5]) == pytest.approx((-0.5, 4.5))
