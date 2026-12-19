"""A screenshot shows one tab bar per tab group of docks, as the application does.

Qt 6.12 makes a spare copy of a dock tab bar when a second tab group is built
and two more on every ``restoreState``, and removes them with ``deleteLater``.
Only an event loop carries that out: a script that pumped ``processEvents`` kept
painting a "Properties | Project" strip over the Console (the README image had
to hide it by hand). ``tools.main_window_screenshot.settle`` runs a real loop.
"""

from __future__ import annotations

from collections import Counter

import pytest
from PySide6.QtWidgets import QTabBar
from tools.main_window_screenshot import settle

from opensees_studio.views.main_window import MainWindow

pytestmark = pytest.mark.gui


def _groups(window: MainWindow) -> Counter[tuple[str, ...]]:
    return Counter(
        tuple(bar.tabText(i) for i in range(bar.count()))
        for bar in window.findChildren(QTabBar)
        if bar.parent() is window and bar.isVisible()
    )


def test_settle_leaves_one_tab_bar_per_dock_group() -> None:
    # No qtbot: its waits run an event loop themselves, which would hide the bug.
    window = MainWindow()
    try:
        window.resize(1250, 760)
        window.show()
        settle()
        groups = _groups(window)
        assert groups[("Properties", "Project")] == 1, groups
        assert groups[("Console", "Results", "Reactions")] == 1, groups

        window.restoreState(window.saveState(window.LAYOUT_VERSION), window.LAYOUT_VERSION)
        settle()
        assert set(_groups(window).values()) == {1}, _groups(window)
    finally:
        window.close()
        window.deleteLater()
        settle()
