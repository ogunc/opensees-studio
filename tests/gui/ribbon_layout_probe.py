"""Print where the ribbon stands, as one JSON line (run by ``test_ribbon_layout.py``).

usage: ribbon_layout_probe.py SETTINGS_DIR WIDTH [WIDTH...]
"""

from __future__ import annotations

import json
import sys
from typing import Any

from PySide6.QtCore import QPoint, QSettings
from PySide6.QtWidgets import QApplication, QToolButton

#: "Autosave Recovery Copy" in the font the layout was drawn with (Segoe UI 9 pt).
REFERENCE_TEXT_WIDTH = 139


def _cut(button: QToolButton, box: Any) -> bool:
    """The button is narrower than its label, or leaves its group."""
    lines = button.text().replace("&&", "&").split("\n")
    widest = max(button.fontMetrics().horizontalAdvance(line) for line in lines)
    return button.width() < widest or not box.rect().contains(button.geometry())


def tabs_start(ribbon: Any) -> int:
    """Where the first tab belongs, from the ribbon's left edge: right after the quick
    access buttons, and after the arrow the Windows style puts on the left of a tab bar
    whose tabs do not fit (other styles put both arrows on the right)."""
    quick, bar = ribbon._quick, ribbon._tabbar
    start = quick.mapTo(ribbon, quick.rect().topRight()).x() if quick.isVisible() else 0
    tabs = sum(bar.tabRect(k).width() for k in range(bar.count()) if bar.isTabVisible(k))
    if tabs > bar.width():
        first = bar.tabRect(0).left()
        arrows = [b.geometry() for b in bar.findChildren(QToolButton) if b.isVisible()]
        start += sum(a.width() for a in arrows if a.right() <= first)
    return max(0, start)


def _page(ribbon: Any, tab: Any) -> dict[str, Any]:
    ribbon.setCurrentTab(tab.id)
    QApplication.processEvents()
    scroll = ribbon._pages[tab.id]
    layout = scroll.widget().layout()
    groups = []
    for index in range(layout.count()):
        box = layout.itemAt(index).widget()
        if box is None or box.layout() is None:
            continue  # the separators and the stretch
        hint = box.sizeHint()
        cut = [b.text() for b in box.findChildren(QToolButton) if _cut(b, box)]
        groups.append(
            {"rect": box.geometry().getRect(), "hint": (hint.width(), hint.height()), "cut": cut}
        )
    size = scroll.viewport().size()
    return {
        "id": tab.id,
        "groups": groups,
        "viewport": (size.width(), size.height()),
        "scroll": scroll.horizontalScrollBar().maximum(),
    }


def main() -> None:
    from opensees_studio.app import _configure_qt

    _configure_qt()
    app = QApplication(sys.argv[:1])
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, sys.argv[1])
    from opensees_studio.views.main_window import MainWindow

    window = MainWindow()
    window.show()
    app.processEvents()
    ribbon = window._ribbon
    shots: dict[str, Any] = {}
    for width in map(int, sys.argv[2:]):
        # Windows caps a resize at the screen's width (a CI runner's screen is
        # 1024 px), but honours a minimum width: without it the "1270" shot
        # measures a 1028 px window.
        window.setMinimumWidth(max(width, window.minimumSizeHint().width()))
        window.resize(width, 600)
        for _ in range(5):
            app.processEvents()
        origin = ribbon._tabbar.mapTo(window, ribbon._tabbar.tabRect(0).topLeft())
        shots[str(width)] = {
            "window": window.width(),
            "bar": window._ribbon_toolbar.geometry().getRect(),
            "first_tab": origin.x(),
            "tabs_start": ribbon.mapTo(window, QPoint(0, 0)).x() + tabs_start(ribbon),
            "view_top": window._view_toolbar.y(),
            "pages": [_page(ribbon, tab) for tab in ribbon.tabs()],
        }
    text = window.fontMetrics().horizontalAdvance("Autosave Recovery Copy")
    print(
        json.dumps(
            {
                "scale": window.devicePixelRatioF(),
                "font": text / REFERENCE_TEXT_WIDTH,
                "shots": shots,
            }
        ),
        flush=True,
    )
    window.close()


if __name__ == "__main__":
    main()
