"""Masonry comes right before Help, and Help is the last top-level entry.

Both lists of top-level entries end with Masonry, Help: the menu bar and the
ribbon's tabs (the layout table and the tab bar the window shows).
"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from opensees_studio.views.main_window import MainWindow
from opensees_studio.views.ribbon import RIBBON_LAYOUT

pytestmark = pytest.mark.gui


@pytest.fixture
def window(qtbot):  # type: ignore[no-untyped-def]
    win = MainWindow()
    qtbot.addWidget(win)
    return win


def test_the_menu_bar_ends_with_masonry_then_help(window: MainWindow) -> None:
    titles = [
        action.text().replace("&", "")
        for action in window.menuBar().actions()
        if action.menu() is not None
    ]
    assert titles[-2:] == ["Masonry", "Help"]
    assert titles.count("Help") == 1


def test_the_ribbon_tabs_end_with_masonry_then_help(window: MainWindow) -> None:
    assert [label for _id, label, _groups in RIBBON_LAYOUT][-2:] == ["Masonry", "Help"]
    bar = window._ribbon._tabbar
    shown = [bar.tabText(i) for i in range(bar.count())]
    assert shown[-2:] == ["Masonry", "Help"]
