"""Retake the README screenshot of the main window (``docs/screenshots/main_window.png``).

The model is ``examples/rc_space_frame_3storey.osmodel`` (a copy, solved with
Analyze > Run All Cases), with the M3 force diagram of ``1.2D + 1.6L + EQX`` on
screen, in a 1920 x 1080 window at a device pixel ratio of 1. Settings go to a
temporary folder, so the user's own layout and recent files are not touched.

Usage (from the repository root, with the ``gui`` and ``opensees`` extras, on a
desktop: the 3D view needs OpenGL)::

    python tools/main_window_screenshot.py [OUT.png]
    python tools/main_window_screenshot.py OUT.png --model M.osmodel --case Push \
        --component M2 --step 6

The options shoot another project's diagram the same way: ``--case`` is the start
of the case's name in the Case list, ``--component`` the force component and
``--step`` the row of the case to show (counted from 0; the last one by default),
reached with the step arrows of the View toolbar.

The window is driven through a real event loop (:func:`settle`), never through
``processEvents`` alone: Qt removes a dock tab bar it no longer needs with
``deleteLater``, which only an event loop carries out, so a script that only
pumps events kept drawing a stale "Properties | Project" tab bar over the Console.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
NAME = "rc_space_frame_3storey"
CASE = "1.2D + 1.6L + EQX"
SIZE = (1920, 1080)


def settle(seconds: float = 0.05) -> None:
    """Run the event loop for ``seconds``: deferred deletes happen, as in the application."""
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    QTimer.singleShot(max(round(seconds * 1000), 1), loop.quit)
    loop.exec()


def _copy_model(folder: Path, model: Path | None = None) -> Path:
    if model is not None:
        folder.mkdir(parents=True)
        shutil.copy(model, folder)
        # A record-backed series reads its file beside the project: without it the case
        # that uses it is refused and the run fails.
        for source in _record_paths(model):
            target = folder / source
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(model.parent / source, target)
        return folder / model.name
    (folder / "data").mkdir(parents=True)
    shutil.copy(REPO / "examples" / f"{NAME}.osmodel", folder)
    motion = "RC_space_frame_3storey_motion.txt"
    shutil.copy(REPO / "examples" / "data" / motion, folder / "data" / motion)
    return folder / f"{NAME}.osmodel"


def _record_paths(model: Path) -> list[str]:
    """The ground-motion record files ``model`` refers to, relative to its folder."""
    import json

    payload = json.loads(model.read_text(encoding="utf-8"))
    return [str(gm["source_path"]) for gm in payload.get("ground_motions", [])]


def _solve(window: Any, timeout: float = 600.0) -> None:
    """Run every case; stop at once when the run fails instead of waiting for a finish."""
    done: list[bool] = []
    failures: list[str] = []
    window._runner.finished.connect(lambda *_args: done.append(True))
    window._runner.failed.connect(failures.append)
    window.analysis.run_all()
    start = time.monotonic()
    while not done:
        if failures:
            raise RuntimeError(f"the analysis failed:\n{failures[-1]}")
        if time.monotonic() - start > timeout:
            raise TimeoutError("the analysis did not finish")
        settle(0.1)
    settle(1.0)


def _show_moment_diagram(
    window: Any, case: str = CASE, component: str = "M3", step: int | None = None
) -> None:
    from opensees_studio.services.element_forces import ForceComponent

    combo = window.results_view.case_combo
    index = next(i for i in range(combo.count()) if combo.itemText(i).startswith(case))
    combo.setCurrentIndex(index)
    settle(0.5)
    window.display.show_force_diagram()
    view = window.display.dock.widget()
    view._component.setCurrentIndex(view._component.findData(ForceComponent[component]))
    settle(1.0)
    if step is not None:
        window.results_view.shift_step(step - window.results_view.step())
    settle(0.5)
    # The diagram's settings at their full height, as after dragging the splitter
    # between the Project panel and the Force Diagram.
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDockWidget

    project = window.findChild(QDockWidget, "projectDock")
    dock = window.display.dock
    column = project.height() + dock.height()
    wanted = dock.widget().sizeHint().height() + 40
    window.resizeDocks([project, dock], [column - wanted, wanted], Qt.Orientation.Vertical)
    settle(0.5)
    _console_without_paths(window)


#: Console lines that name this machine's folders (the interpreter, the scratch copy).
_PATH_LINES = ("Starting analysis process", "Results recorded")


def _console_without_paths(window: Any) -> None:
    """The run log of the Console, without the lines that name this machine's folders."""
    console = window._console
    lines = console.toPlainText().split("\n")
    console.setPlainText("\n".join(line for line in lines if not line.startswith(_PATH_LINES)))
    bar = console.verticalScrollBar()
    bar.setValue(bar.maximum())
    settle(0.2)


def main(argv: list[str]) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", nargs="?", type=Path)
    parser.add_argument("--model", type=Path, help="the project to shoot (a copy is solved)")
    parser.add_argument("--case", default=CASE, help="the start of the case's name")
    parser.add_argument("--component", default="M3", choices=["N", "V2", "V3", "T", "M2", "M3"])
    parser.add_argument("--step", type=int, help="the row of the case (0 first; last by default)")
    args = parser.parse_args(argv)
    out = args.out or REPO / "docs" / "screenshots" / "main_window.png"
    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"  # one device pixel per pixel
    os.environ["QT_FONT_DPI"] = "96"  # the interface font of a 100 % display
    os.environ.pop("QT_SCALE_FACTOR", None)

    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from opensees_studio.app import _configure_qt

    _configure_qt()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("OpenSees Studio")
    app.setOrganizationName("OpenSees Studio")
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        QSettings.setPath(
            QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(root / "settings")
        )
        from opensees_studio.views.main_window import MainWindow

        window = MainWindow()
        window.show()
        window.setFixedSize(*SIZE)  # a screen narrower than the shot still gets it
        settle(0.5)
        if not window.files.open_project(_copy_model(root / "model", args.model)):
            return 1
        settle(0.5)
        _solve(window)
        _show_moment_diagram(window, args.case, args.component, args.step)
        window.grab().save(str(out))
        window.close()
        settle(0.5)
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    from opensees_studio.console import use_utf8_streams

    use_utf8_streams()
    raise SystemExit(main(sys.argv[1:]))
