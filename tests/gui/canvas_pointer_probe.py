"""Print where pick, snap and Zoom Window land as one JSON line (run by ``test_canvas_pointer_scale.py``).

The test runs this once per display scale: the device pixel ratio is fixed for a
whole process, so the scale is set from outside with ``QT_SCALE_FACTOR``. Every
pointer position here is a real ``QMouseEvent`` in Qt's logical pixels; every
offset printed is in logical pixels too.

usage: canvas_pointer_probe.py
"""

from __future__ import annotations

import json
import sys

import numpy as np
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

# Joint 2 ends both members; member 7 runs along X, member 8 along Y.
JOINT_2 = (10.0, 0.0, 0.0)
MIDDLE_OF_7 = (5.0, 0.0, 0.0)
MIDDLE_OF_8 = (10.0, 3.0, 0.0)
EMPTY = (3.0, 4.5, 0.0)  # nothing drawn here: the click meets the working plane


def _project():  # type: ignore[no-untyped-def]
    from opensees_studio.core import ElasticBeamColumn, ElasticSection, Node, Project

    section = ElasticSection(id=1, E=200e9, A=0.01, Iz=1e-5, Iy=1e-5, G=80e9, J=2e-5)
    return Project(
        ndm=3,
        ndf=6,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0)),
            Node(id=2, coords=JOINT_2),
            Node(id=3, coords=(10.0, 6.0, 0.0)),
        ],
        sections=[section],
        elements=[
            ElasticBeamColumn(id=7, nodes=(1, 2), section_id=1),
            ElasticBeamColumn(id=8, nodes=(2, 3), section_id=1),
        ],
    )


def main() -> None:
    from opensees_studio.app import _configure_qt

    _configure_qt()
    app = QApplication(sys.argv[:1])
    from opensees_studio.views.canvas3d import ModelCanvas, SnapMode

    canvas = ModelCanvas()
    # Odd, so the device size is fractional at 1.25 and 1.5 (451.25, 541.5 rows),
    # and small: a CI runner's 1024 x 768 screen at 150 percent is 683 x 512
    # logical pixels, and a larger window is cut to fit.
    canvas.resize(601, 361)
    canvas.show()
    QTest.qWaitForWindowExposed(canvas)
    canvas.show_project(_project())
    canvas.camera.position = (6.0, 2.0, 30.0)
    canvas.camera.focal_point = (6.0, 2.0, 0.0)
    canvas.camera.up = (0.0, 1.0, 0.0)
    canvas.render()
    app.processEvents()

    def logical(world: tuple[float, float, float]) -> tuple[float, float]:
        screen = canvas.to_logical_pixels(np.asarray([world], dtype=float))
        assert screen is not None
        return float(screen[0][0]), float(screen[0][1])

    def pointer_at(world: tuple[float, float, float], dx: int = 0, dy: int = 0) -> QPoint:
        x, y = logical(world)
        return QPoint(round(x) + dx, round(y) + dy)

    def move(point: QPoint) -> tuple | None:
        """What the canvas reports for this one move (not for a real mouse's)."""
        seen: list = []
        canvas.cursorMoved.connect(seen.append)
        event = QMouseEvent(
            QEvent.Type.MouseMove,
            QPointF(point),
            QPointF(canvas.mapToGlobal(point)),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(canvas, event)
        canvas.cursorMoved.disconnect(seen.append)
        return seen[-1] if seen else None

    def click(point: QPoint) -> None:
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
        app.processEvents()

    def offset(world: tuple[float, float, float], point: QPoint) -> float:
        x, y = logical(world)
        return float(np.hypot(x - point.x(), y - point.y()))

    out: dict = {
        "scale": canvas.devicePixelRatioF(),
        "logical": [canvas.width(), canvas.height()],
        "device": list(canvas.renderer.GetSize()),
    }

    # Pick: the select tool, a click on the joint, then one on a member.
    nodes: list[int] = []
    elements: list[int] = []
    canvas.nodePicked.connect(nodes.append)
    canvas.elementPicked.connect(elements.append)
    click(pointer_at(JOINT_2))
    out["pick_joint"] = nodes[:]
    click(pointer_at(MIDDLE_OF_7, dy=3))  # 3 px beside the member, inside its tolerance
    out["pick_member"] = elements[:]

    # Snap: a draw tool is armed; the marker goes where the click would land.
    canvas.set_default_selection_enabled(False)
    canvas.set_snap_preview_enabled(True)
    canvas.set_node_snap_preview_enabled(True)
    canvas.set_snap_modes({SnapMode.MIDPOINT})
    snaps = {}
    for name, world, dx, dy in (
        ("joint", JOINT_2, 5, -4),
        ("midpoint", MIDDLE_OF_8, -4, 3),
        ("plane", EMPTY, 0, 0),
    ):
        point = pointer_at(world, dx, dy)
        payload = move(point)
        snaps[name] = (
            None
            if payload is None
            else {
                "kind": payload[3],
                "point": [float(v) for v in payload[:3]],
                "marker_to_pointer_px": offset(tuple(payload[:3]), point),
            }
        )
    out["snap"] = snaps

    # The click lands where the marker was.
    landed: list = []
    canvas.emptyClicked.connect(lambda *args: landed.append(args))
    click(pointer_at(MIDDLE_OF_8, -4, 3))
    out["click_midpoint"] = [float(v) for v in landed[-1][:3]] if landed else None

    # Working plane: the centre of the viewport is the focal point.
    width, height = canvas.renderer.GetSize()
    centre = canvas.world_on_working_plane(width / 2.0, height / 2.0)
    out["plane_centre"] = None if centre is None else [float(v) for v in centre]

    # Zoom Window around joint 2: the joint ends in the centre of the view.
    x, y = logical(JOINT_2)
    canvas.zoom_to_rect(QRectF(x - 40.0, y - 30.0, 80.0, 60.0))
    app.processEvents()
    x, y = logical(JOINT_2)
    scale = canvas.devicePixelRatioF()
    out["zoom_window_centre_px"] = float(  # the device centre: a whole number of rows
        np.hypot(x - width / 2.0 / scale, y - height / 2.0 / scale)
    )

    print(json.dumps(out), flush=True)
    canvas.close()


if __name__ == "__main__":
    main()
