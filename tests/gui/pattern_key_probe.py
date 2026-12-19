"""Print the collapsed pattern key's size as one JSON line (run by ``test_pattern_key.py``).

usage: pattern_key_probe.py SETTINGS_DIR
"""

from __future__ import annotations

import json
import sys

from PySide6.QtCore import QSettings
from PySide6.QtGui import QFontMetricsF
from PySide6.QtWidgets import QApplication


def main() -> None:
    from opensees_studio.app import _configure_qt

    _configure_qt()
    app = QApplication(sys.argv[:1])
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, sys.argv[1])
    from opensees_studio.core import LinearTimeSeries, Node, PlainLoadPattern, Project
    from opensees_studio.core.loads import NodalLoad
    from opensees_studio.views.canvas3d import ModelCanvas

    load = NodalLoad(node_id=2, forces=(0.0, 0.0, -1.0, 0.0, 0.0, 0.0))
    project = Project(
        ndm=3,
        ndf=6,
        nodes=[Node(id=1, coords=(0.0, 0.0, 0.0)), Node(id=2, coords=(1.0, 0.0, 1.0))],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(id=k, name=name, time_series_id=1, nodal_loads=[load])
            for k, name in enumerate(("DEAD", "LIVE", "WIND"), start=1)
        ],
    )
    canvas = ModelCanvas()
    canvas.resize(900, 600)
    canvas.show()
    app.processEvents()
    canvas._renderer.render(project)
    app.processEvents()
    key = canvas._pattern_key
    print(
        json.dumps(
            {
                "scale": canvas.devicePixelRatioF(),
                "visible": key.isVisible(),
                "text": key.text(),
                "height": key.height(),
                "width": key.width(),
                "line": QFontMetricsF(key.font()).height(),
                "canvas": [canvas.width(), canvas.height()],
            }
        ),
        flush=True,
    )
    canvas.close()


if __name__ == "__main__":
    main()
