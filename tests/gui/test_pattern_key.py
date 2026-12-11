"""The load pattern key in the top-left corner: a small dropdown that shows or hides patterns."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication

from opensees_studio.core import LinearTimeSeries, Node, PlainLoadPattern, Project
from opensees_studio.core.load_display import PATTERN_PALETTE
from opensees_studio.core.loads import NodalLoad
from opensees_studio.views.canvas3d.corner_overlay import MARGIN, PADDING_Y, remember_case_label
from opensees_studio.views.canvas3d.pattern_key import hidden_patterns
from opensees_studio.views.canvas3d.style import RenderStyle

pytestmark = pytest.mark.gui

PROBE = Path(__file__).with_name("pattern_key_probe.py")
NAMES = ("DEAD", "LIVE", "WIND")


def _project() -> Project:
    """Three patterns, each loading its own joint."""
    return Project(
        ndm=3,
        ndf=6,
        nodes=[Node(id=k, coords=(float(k), 0.0, float(k))) for k in range(1, 5)],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=k,
                name=name,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=k + 1, forces=(0.0, 0.0, -1.0, 0.0, 0.0, 0.0))],
            )
            for k, name in enumerate(NAMES, start=1)
        ],
    )


@pytest.fixture
def canvas(qtbot, no_old_windows):  # type: ignore[no-untyped-def]
    from opensees_studio.views.canvas3d import ModelCanvas

    remember_case_label(True)
    widget = ModelCanvas()
    widget.project_key = lambda: "project-a"
    qtbot.addWidget(widget)
    widget.resize(900, 600)
    with qtbot.waitExposed(widget):
        widget.show()
    widget._renderer.render(_project())
    yield widget
    widget.close()


def _arrow_colors(canvas) -> set[str]:  # type: ignore[no-untyped-def]
    """The colours of the joint load arrows on the canvas, as ``#rrggbb``."""
    actor = canvas.actors.get("loads_nodal")
    if actor is None:
        return set()
    rgb = np.asarray(actor.mapper.dataset.point_data["rgb"])
    return {"#{:02x}{:02x}{:02x}".format(*row) for row in np.unique(rgb, axis=0)}


def _open(key) -> None:  # type: ignore[no-untyped-def]
    key._menu.popup(key.mapToGlobal(QPoint(0, key.height())))
    QApplication.processEvents()


@pytest.mark.parametrize("scale", [1.0, 1.25], ids=["100", "125"])
def test_collapsed_it_is_one_short_line(tmp_path, scale) -> None:  # type: ignore[no-untyped-def]
    env = dict(os.environ)
    for name in ("QT_SCREEN_SCALE_FACTORS", "QT_DEVICE_PIXEL_RATIO"):
        env.pop(name, None)
    env.update(QT_ENABLE_HIGHDPI_SCALING="0", QT_SCALE_FACTOR=str(scale), QT_FONT_DPI="96")
    run = subprocess.run(
        [sys.executable, str(PROBE), str(tmp_path)],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
        check=False,
    )
    lines = [line for line in run.stdout.splitlines() if line.startswith("{")]
    assert len(lines) == 1, run.stdout + run.stderr
    probe = json.loads(lines[0])
    assert probe["scale"] == pytest.approx(scale)
    assert probe["visible"]
    assert probe["text"].startswith("Patterns (3)")
    # One line of the interface font plus the backing's padding, a pixel of slack.
    assert probe["height"] <= probe["line"] + 2 * PADDING_Y + 2
    assert probe["height"] < 2 * probe["line"]
    assert probe["width"] < probe["canvas"][0] / 4


def test_it_lists_every_pattern_in_the_colour_of_its_arrows(canvas) -> None:  # type: ignore[no-untyped-def]
    key = canvas._pattern_key
    assert key.isVisible() and key.text().startswith("Patterns (3)")
    assert [e.name for e in key.entries] == list(NAMES)
    assert [e.color for e in key.entries] == list(PATTERN_PALETTE[:3])
    assert _arrow_colors(canvas) == {e.color for e in key.entries}


def test_a_box_hides_and_shows_that_patterns_loads(canvas) -> None:  # type: ignore[no-untyped-def]
    key = canvas._pattern_key
    live = key.boxes[2]
    live.setChecked(False)
    assert _arrow_colors(canvas) == {PATTERN_PALETTE[0], PATTERN_PALETTE[2]}
    assert key.text().startswith("Patterns (2/3)")
    assert hidden_patterns("project-a") == {2}
    # The others keep their colours, and the hidden one stays in the list.
    assert [e.name for e in key.entries] == list(NAMES)
    live.setChecked(True)
    assert _arrow_colors(canvas) == set(PATTERN_PALETTE[:3])
    assert hidden_patterns("project-a") == frozenset()


def test_all_and_none(canvas) -> None:  # type: ignore[no-untyped-def]
    key = canvas._pattern_key
    key.show_none()
    assert _arrow_colors(canvas) == set()
    assert not any(box.isChecked() for box in key.boxes.values())
    assert key.isVisible() and key.text().startswith("Patterns (0/3)")
    key.show_all()
    assert _arrow_colors(canvas) == set(PATTERN_PALETTE[:3])
    assert all(box.isChecked() for box in key.boxes.values())


def test_two_hidden_patterns_are_remembered_for_the_project(canvas) -> None:  # type: ignore[no-untyped-def]
    key = canvas._pattern_key
    key.boxes[1].setChecked(False)
    key.boxes[3].setChecked(False)
    canvas._renderer.render(_project())  # the project drawn again, as after an edit
    assert _arrow_colors(canvas) == {PATTERN_PALETTE[1]}
    assert [box.isChecked() for box in canvas._pattern_key.boxes.values()] == [False, True, False]
    canvas.project_key = lambda: "project-b"  # another project shows everything
    canvas._renderer.render(_project())
    assert _arrow_colors(canvas) == set(PATTERN_PALETTE[:3])
    canvas.project_key = lambda: "project-a"
    canvas._renderer.render(_project())
    assert _arrow_colors(canvas) == {PATTERN_PALETTE[1]}


def test_escape_and_a_click_outside_close_the_list(qtbot, canvas) -> None:  # type: ignore[no-untyped-def]
    key = canvas._pattern_key
    menu = key._menu
    _open(key)
    assert menu.isVisible()
    qtbot.keyClick(menu, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: not menu.isVisible(), timeout=2000)
    _open(key)
    assert menu.isVisible()
    qtbot.mouseClick(menu, Qt.MouseButton.LeftButton, pos=QPoint(-200, -200))
    qtbot.waitUntil(lambda: not menu.isVisible(), timeout=2000)


def test_a_tick_keeps_the_list_open(canvas) -> None:  # type: ignore[no-untyped-def]
    key = canvas._pattern_key
    _open(key)
    key.boxes[2].click()
    assert key._menu.isVisible()
    assert key.hidden == {2}
    key._menu.hide()


def test_it_takes_only_its_own_corner(canvas) -> None:  # type: ignore[no-untyped-def]
    key = canvas._pattern_key
    rect = key.geometry()
    assert rect.width() < canvas.width() / 4 and rect.height() < canvas.height() / 10
    for point in (QPoint(450, 300), QPoint(rect.right() + 5, rect.center().y())):
        assert canvas.childAt(point) is None  # wheel and drags there reach the canvas


def test_loads_drawn_under_a_case_name_keep_their_key_below_it(canvas) -> None:  # type: ignore[no-untyped-def]
    """Results in memory name their case; the loads still drawn keep the key, under the name."""
    key = canvas._pattern_key
    alone = key.geometry()
    canvas.set_result_label("Case: DEAD")
    assert key.isVisible() and canvas._case_label.shown == ["Case: DEAD"]
    label_bottom = canvas._case_label.size[1] / canvas.devicePixelRatioF() + MARGIN
    assert key.geometry().top() >= label_bottom  # no overlap with the name
    assert key.geometry().left() == alone.left()
    canvas.set_result_label(None)
    assert key.isVisible() and key.geometry() == alone


def test_the_case_label_toggle_hides_the_key(canvas) -> None:  # type: ignore[no-untyped-def]
    key = canvas._pattern_key
    canvas.set_case_label_visible(False)
    assert not key.isVisible() and not canvas._case_label.visible
    canvas.set_case_label_visible(True)
    assert key.isVisible()


def test_a_dark_canvas_takes_the_dark_backing(canvas) -> None:  # type: ignore[no-untyped-def]
    dark = RenderStyle(background_top="#1b2027", background_bottom="#0f1216")
    canvas.apply_style(dark)
    assert dark.label_paper in canvas._pattern_key.styleSheet()
