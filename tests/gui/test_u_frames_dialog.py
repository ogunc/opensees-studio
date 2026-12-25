"""Design → U-Frames: the dialog over the pedestrian bridge example."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("openseespy.opensees")

from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.views.dialogs.u_frames import UFramesDialog

pytestmark = pytest.mark.gui

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "footbridge_72ft.osmodel"


def test_the_dialog_lists_verticals_and_end_posts(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    results = {c.id: OpenSeesRunner(project).run(c) for c in project.analyses if c.type == "Static"}
    dialog = UFramesDialog(project, results)
    qtbot.addWidget(dialog)
    assert dialog.table.rowCount() == 22
    assert dialog.posts.rowCount() == 4
    assert dialog.panels.value() == 12
    first = dialog.report()
    assert first is not None
    # A shorter effective height stiffens the U-frames: K drops.
    dialog.own_height.setChecked(True)
    dialog.height_field.setValue(first.verticals[0].height * 0.9)
    dialog.run()
    second = dialog.report()
    assert second is not None
    assert second.verticals[0].stiffness > first.verticals[0].stiffness
    assert "verticals" in dialog.summary_text()


def test_without_a_bridge_it_says_so(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core import Project

    dialog = UFramesDialog(Project(ndm=3, ndf=6), {})
    qtbot.addWidget(dialog)
    assert dialog.report() is None
    assert "Create Pedestrian Bridge" in dialog.summary.text()
