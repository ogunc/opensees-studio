"""Print how far a point under the pointer moves on one wheel step, as one JSON line.

Run by ``test_canvas_wheel_zoom.py`` once per display scale (the device pixel
ratio is fixed for a process). For each projection and each target (a joint, and
empty ground where the pointer meets the working plane) the pointer is put on
the target, one notch in and one notch out are sent as real ``QWheelEvent``s,
and the target's distance from the pointer is measured in device pixels after
each. ``vtk`` holds the same numbers for VTK's own wheel handling (pyvistaqt's
``wheelEvent``), which zooms towards the centre of the view.

usage: canvas_wheel_probe.py
"""

from __future__ import annotations

import json
import sys

import numpy as np
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

JOINT = (10.0, 6.0, 0.0)  # a corner joint, well away from the centre of the view
EMPTY = (3.0, 4.5, 0.0)  # nothing drawn here: the working plane (Z = 0)


def _project():  # type: ignore[no-untyped-def]
    from opensees_studio.core import ElasticBeamColumn, ElasticSection, Node, Project

    section = ElasticSection(id=1, E=200e9, A=0.01, Iz=1e-5, Iy=1e-5, G=80e9, J=2e-5)
    return Project(
        ndm=3,
        ndf=6,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0)),
            Node(id=2, coords=(10.0, 0.0, 0.0)),
            Node(id=3, coords=JOINT),
            Node(id=4, coords=(0.0, 0.0, 4.0)),
        ],
        sections=[section],
        elements=[
            ElasticBeamColumn(id=7, nodes=(1, 2), section_id=1),
            ElasticBeamColumn(id=8, nodes=(2, 3), section_id=1),
            ElasticBeamColumn(id=9, nodes=(1, 4), section_id=1),
        ],
    )


def main() -> None:
    from opensees_studio.app import _configure_qt

    _configure_qt()
    app = QApplication(sys.argv[:1])
    from pyvistaqt import QtInteractor

    from opensees_studio.views.canvas3d import ModelCanvas

    canvas = ModelCanvas()
    canvas.resize(601, 361)  # odd: fractional device sizes at 1.25 and 1.5
    canvas.show()
    QTest.qWaitForWindowExposed(canvas)
    canvas.show_project(_project())
    dpr = canvas.devicePixelRatioF()

    def reset(parallel: bool) -> None:
        camera = canvas.camera
        camera.SetParallelProjection(parallel)
        camera.position = (4.0, -14.0, 22.0)  # oblique: depth varies across the view
        camera.focal_point = (5.0, 3.0, 0.0)
        camera.up = (0.0, 0.0, 1.0)
        camera.SetParallelScale(9.0)
        canvas.renderer.ResetCameraClippingRange()
        canvas.render()
        app.processEvents()

    def logical(world: tuple[float, float, float]) -> np.ndarray:
        screen = canvas.to_logical_pixels(np.asarray([world], dtype=float))
        assert screen is not None
        return np.asarray(screen[0], dtype=float)

    def wheel(point: QPoint, notches: int, handler) -> None:  # type: ignore[no-untyped-def]
        event = QWheelEvent(
            QPointF(point),
            QPointF(canvas.mapToGlobal(point)),
            QPoint(0, 0),
            QPoint(0, 120 * notches),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        handler(canvas, event)
        app.processEvents()

    def measure(handler) -> dict:  # type: ignore[no-untyped-def]
        out: dict = {}
        for projection, parallel in (("perspective", False), ("parallel", True)):
            for target_name, target in (("joint", JOINT), ("plane", EMPTY)):
                reset(parallel)
                x, y = logical(target)
                pointer = QPoint(round(x), round(y))
                start = float(np.hypot(*(logical(target) - (pointer.x(), pointer.y())))) * dpr
                steps = {}
                for step, notches in (("in", 1), ("out", -1)):
                    before = logical(target)
                    wheel(pointer, notches, handler)
                    moved = float(np.linalg.norm(logical(target) - before)) * dpr
                    steps[step] = moved
                distance = canvas.camera.GetDistance()
                out[f"{projection}/{target_name}"] = {
                    "start_px": start,
                    "moved_px": steps,
                    "distance": distance,
                }
        return out

    out = {
        "scale": dpr,
        "logical": [canvas.width(), canvas.height()],
        "pointer": measure(ModelCanvas.wheelEvent),
        "vtk": measure(QtInteractor.wheelEvent),
    }
    # The step is VTK's own: one notch in and one out leave the camera where it was.
    reset(False)
    distance = canvas.camera.GetDistance()
    centre = QPoint(canvas.width() // 2, canvas.height() // 2)
    wheel(centre, 1, ModelCanvas.wheelEvent)
    out["step_factor"] = distance / canvas.camera.GetDistance()
    print(json.dumps(out), flush=True)
    canvas.close()


if __name__ == "__main__":
    main()
