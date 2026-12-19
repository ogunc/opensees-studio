"""The ribbon: every menu command placed once, in workflow order, with its own icon."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMenu, QProxyStyle, QStyle, QToolBar, QToolButton

from opensees_studio.views.main_window import MainWindow
from opensees_studio.views.ribbon import RIBBON_LAYOUT, RibbonBar, build_ribbon_tabs, keep_on_top
from opensees_studio.views.ribbon import prefs as ribbon_prefs
from opensees_studio.views.ribbon.icons import (
    ICON_DIR,
    INTERFACE_ICONS,
    command_icon_name,
    has_icon,
    icon_names,
    menu_icon_name,
)
from opensees_studio.views.ribbon.widget import OTHER


@pytest.fixture
def window(qtbot):  # type: ignore[no-untyped-def]
    ribbon_prefs.save(ribbon_prefs.DEFAULT)  # QSettings outlive a test
    win = MainWindow()
    qtbot.addWidget(win)
    yield win
    ribbon_prefs.save(ribbon_prefs.DEFAULT)


def _menu_actions(window: MainWindow) -> list[QAction]:
    out: list[QAction] = []

    def walk(menu) -> None:  # type: ignore[no-untyped-def]
        for action in menu.actions():
            sub = action.menu()
            if sub is not None:
                walk(sub)
                continue
            if action.isSeparator() or not action.text():
                continue
            out.append(action)

    for menu_action in window.menuBar().actions():
        menu = menu_action.menu()
        if menu is not None:
            walk(menu)
    return out


def _entries() -> list[str]:
    return [
        entry.lstrip("*")
        for _, _, groups in RIBBON_LAYOUT
        for _, entries in groups
        for entry in entries
    ]


def test_the_ribbon_exposes_every_menu_action(window: MainWindow) -> None:
    menu = {id(a) for a in _menu_actions(window)}
    ribbon = {id(a) for a in window._ribbon.actions()}

    assert len(menu) > 200
    assert ribbon == menu


def test_every_menu_command_has_a_place_in_the_layout(window: MainWindow) -> None:
    tabs = build_ribbon_tabs(window)
    other = [g for t in tabs for g in t.groups if g.title == OTHER]
    leftovers = [item.label for g in other for item in g.items]
    assert not leftovers, f"add these to RIBBON_LAYOUT: {leftovers}"


def test_the_layout_places_each_command_once(window: MainWindow) -> None:
    entries = _entries()
    assert len(entries) == len(set(entries)), "a command appears twice in RIBBON_LAYOUT"
    for entry in entries:
        if not entry.startswith("menu:"):
            assert isinstance(getattr(window, entry), QAction), entry


def test_the_tabs_follow_the_modelling_flow(window: MainWindow) -> None:
    # The contextual tabs of a workspace (test_workspace.py) are not part of the flow.
    labels = [tab.label for tab in build_ribbon_tabs(window) if not tab.workspace]
    assert labels == [
        "Home",
        "Define",
        "Draw",
        "Select",
        "Assign",
        "Loads",
        "Analyze",
        "Results",
        "Design",
        "Report",
        "View",
        "Masonry",
        "Help",
    ]


def test_every_button_has_its_own_svg_icon(window: MainWindow) -> None:
    for tab in build_ribbon_tabs(window):
        for group in tab.groups:
            for item in group.items:
                assert has_icon(item.icon), f"{item.label!r} needs {item.icon}.svg"


def test_every_command_action_has_its_icon_in_the_menus_too(window: MainWindow) -> None:
    missing = [
        name
        for name, value in vars(window).items()
        if name.startswith("_act_")
        and isinstance(value, QAction)
        and value.text()
        and not has_icon(command_icon_name(name))
    ]
    assert not missing, f"no SVG for {missing}"
    assert not window._act_run.icon().isNull()


def test_no_two_commands_share_a_picture() -> None:
    seen: dict[str, str] = {}
    for name in icon_names():
        body = (ICON_DIR / f"{name}.svg").read_text(encoding="utf-8")
        assert body.startswith("<svg"), name
        assert body not in seen, f"{name}.svg and {seen.get(body)}.svg are the same picture"
        seen[body] = name


def test_no_icon_is_left_over(window: MainWindow) -> None:
    used = {"more", "menus"} | INTERFACE_ICONS
    used |= {command_icon_name(name) for name in vars(window) if name.startswith("_act_")}
    used |= {
        menu_icon_name(entry.rsplit("/", 1)[1]) for entry in _entries() if entry.startswith("menu:")
    }
    unused = set(icon_names()) - used
    assert not unused, f"icons no command uses: {sorted(unused)}"


def test_primary_commands_get_large_buttons(window: MainWindow) -> None:
    window._ribbon.setCurrentTab("analyze")
    buttons = {
        b.defaultAction(): b for b in window._ribbon.findChildren(QToolButton) if b.defaultAction()
    }
    run = buttons[window._act_run]
    assert run.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextUnderIcon
    assert run.iconSize().width() == 32
    run_all = buttons[window._act_run_all]
    assert run_all.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon


def test_a_submenu_is_one_drop_down_button(window: MainWindow) -> None:
    drop_downs = [b for b in window._ribbon.findChildren(QToolButton) if b.menu() is not None]
    titles = {b.menu().title().replace("&", "") for b in drop_downs}
    assert {"Import", "Export", "Open Recent", "Language"} <= titles


def test_the_ribbon_is_the_default_and_the_menus_stay_available(window: MainWindow) -> None:
    assert window._act_use_ribbon.isChecked()
    assert not window._menus_visible
    assert not window._ribbon_toolbar.isHidden()

    window._act_use_ribbon.setChecked(False)

    assert window._menus_visible
    assert window._ribbon_toolbar.isHidden()

    window._act_use_ribbon.setChecked(True)
    assert not window._menus_visible
    assert not window._ribbon_toolbar.isHidden()


def test_the_menus_button_toggles_the_menu_bar(window: MainWindow) -> None:
    assert not window._menus_visible
    button = window._ribbon._menus_button
    assert button is not None and not button.isChecked()

    window._ribbon.menusRequested.emit()

    assert window._menus_visible
    assert button.isChecked()

    window._ribbon.menusRequested.emit()

    assert not window._menus_visible
    assert not button.isChecked()


# ── the user's arrangement ────────────────────────────────────────
ROOT = Path(__file__).resolve().parents[2]


def _texts_without_icon(menu: QMenu, seen: set[int]) -> list[str]:
    if id(menu) in seen:
        return []
    seen.add(id(menu))
    menu.aboutToShow.emit()  # the lists filled on opening (recent files, By Section…)
    missing: list[str] = []
    for action in menu.actions():
        if action.isSeparator() or not action.text():
            continue
        if action.icon().isNull():
            missing.append(action.text())
        if action.menu() is not None:
            missing += _texts_without_icon(action.menu(), seen)
    return missing


def test_every_text_of_the_ribbon_has_an_icon(window: MainWindow) -> None:
    project = ROOT / "examples" / "building_3storey_diaphragm.osmodel"
    window.files.open_project(str(project))
    window.files.recent.add(project)
    ribbon = window._ribbon
    missing: list[str] = []
    seen: set[int] = set()
    for button in ribbon.findChildren(QToolButton):
        if button.text() and button.icon().isNull():
            missing.append(button.text())
        if button.menu() is not None:
            missing += _texts_without_icon(button.menu(), seen)
    for key in ("_act_save", ""):
        menu = QMenu()
        ribbon._fill_menu(menu, key, "assign/Joint")
        missing += _texts_without_icon(menu, seen)
    assert not missing, f"texts without an icon: {missing}"


def test_the_ribbon_has_a_row_of_its_own(window: MainWindow) -> None:
    view = window.findChild(QToolBar, "viewToolbar")
    assert window.toolBarArea(window._ribbon_toolbar) == Qt.ToolBarArea.TopToolBarArea
    assert window.toolBarBreak(view)


def test_a_layout_saved_with_one_top_row_gets_the_ribbon_its_own(window: MainWindow) -> None:
    view = window.findChild(QToolBar, "viewToolbar")
    window.removeToolBarBreak(view)
    assert not window.toolBarBreak(view)
    keep_on_top(window, window._ribbon_toolbar)
    assert window.toolBarBreak(view)
    assert not window._ribbon_toolbar.isHidden()


def test_the_display_modes_take_less_room(window: MainWindow, qtbot) -> None:  # type: ignore[no-untyped-def]
    window.show()
    ribbon = window._ribbon
    heights = {}
    for mode in ribbon_prefs.MODE_KEYS:
        ribbon.set_mode(mode)
        qtbot.wait(10)
        heights[mode] = ribbon.sizeHint().height()
    assert heights["full"] > heights["icons"] >= heights["compact"] > heights["tabs"]
    ribbon.set_mode("icons")
    buttons = [b for b in ribbon._stack.findChildren(QToolButton) if b.defaultAction()]
    assert buttons
    assert all(b.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly for b in buttons)


def test_tabs_only_shows_the_groups_in_a_pop_up(window: MainWindow, qtbot) -> None:  # type: ignore[no-untyped-def]
    window.show()
    ribbon = window._ribbon
    ribbon.set_mode("tabs")
    assert ribbon._stack.parentWidget() is ribbon._popup
    ribbon.setCurrentTab("analyze")
    ribbon.show_popup()
    assert ribbon.popup_visible()
    ribbon._close_popup()
    ribbon.toggle_collapsed()  # a double click on a tab
    assert ribbon.mode() == "full"
    assert ribbon._stack.parentWidget() is ribbon


def test_the_quick_access_bar_and_hidden_groups_are_remembered(window: MainWindow) -> None:
    ribbon = window._ribbon
    assert [b.defaultAction() for b in ribbon.quick_buttons()] == [
        window._act_save,
        window._act_undo,
        window._act_redo,
        window._act_run,
    ]
    ribbon.remove_from_quick("_act_run")
    ribbon.add_to_quick("menu:File/Import")
    ribbon.hide_group("assign/Joint")
    ribbon.set_mode("compact")

    # A child of the window, as the real ribbon is. A ribbon with no parent is
    # owned by Python, and deleting it took the window's Undo and Redo actions
    # (its Quick Access buttons show them) along: on macOS the window then
    # crashed the next test.
    again = RibbonBar(build_ribbon_tabs(window), window)
    assert again.prefs() == ribbon.prefs()
    assert again.mode() == "compact"
    assert len(again.quick_buttons()) == 4
    assert again.quick_buttons()[-1].menu() is not None
    shown = {b.defaultAction() for b in again._pages["assign"].findChildren(QToolButton)}
    assert window._act_assign_masses not in shown  # in the hidden Joint group
    assert window._act_assign_diaphragm in shown
    # Hiding a group never takes a command away: the menus keep it.
    assert window._act_assign_masses in again.actions()
    again.hide()

    ribbon.restore_defaults()
    assert ribbon.prefs() == ribbon_prefs.DEFAULT
    assert ribbon_prefs.load() == ribbon_prefs.DEFAULT


def test_an_unreadable_stored_ribbon_is_the_default() -> None:
    assert ribbon_prefs.from_json("not json") == ribbon_prefs.DEFAULT
    assert ribbon_prefs.from_json('{"mode": "huge"}').mode == "full"
    prefs = ribbon_prefs.DEFAULT.with_(mode="tabs", expanded="icons", hidden=("home/Edit",))
    assert ribbon_prefs.from_json(ribbon_prefs.to_json(prefs)) == prefs


def test_a_right_click_names_the_button_and_its_group(window: MainWindow) -> None:
    ribbon = window._ribbon
    ribbon.setCurrentTab("assign")
    button = next(
        b
        for b in ribbon._pages["assign"].findChildren(QToolButton)
        if b.defaultAction() is window._act_assign_masses
    )
    menu = ribbon.context_menu_at(button, QPoint(0, 0))
    texts = [a.text() for a in menu.actions()]
    menu.close()
    assert "Add to Quick Access Toolbar" in texts
    assert "Hide the Group Joint" in texts

    menu = ribbon.context_menu_at(ribbon._tabbar, QPoint(0, 0))
    texts = [a.text() for a in menu.actions()]
    menu.close()
    assert "Add to Quick Access Toolbar" not in texts
    assert "Restore Default Ribbon" in texts


class _CentredTabs(QProxyStyle):
    """The application's style, with tab bars centred as the macOS style has them."""

    def styleHint(self, hint, option=None, widget=None, returnData=None):  # type: ignore[no-untyped-def]  # noqa: N803
        if hint == QStyle.StyleHint.SH_TabBar_Alignment:
            return int(Qt.AlignmentFlag.AlignHCenter)
        return super().styleHint(hint, option, widget, returnData)


def test_the_tabs_start_at_the_left_where_the_style_centres_tab_bars(
    window: MainWindow, qtbot
) -> None:  # type: ignore[no-untyped-def]
    # QTabBar has no alignment of its own: it places its tabs by the style's
    # SH_TabBar_Alignment, which macOS sets to centre. So the bar must be no
    # wider than its tabs, whatever the style says.
    ribbon = window._ribbon
    tabbar = ribbon._tabbar
    style = _CentredTabs()
    tabbar.setStyle(style)
    try:
        assert tabbar.style().styleHint(QStyle.StyleHint.SH_TabBar_Alignment) == int(
            Qt.AlignmentFlag.AlignHCenter
        )
        window.resize(1270, 600)
        window.show()
        qtbot.waitExposed(window)
        for width in (1270, 900):
            window.resize(width, 600)
            QApplication.processEvents()
            first = tabbar.mapTo(ribbon, tabbar.tabRect(0).topLeft())
            quick = ribbon._quick
            start = quick.mapTo(ribbon, quick.rect().topRight()).x() if quick.isVisible() else 0
            assert first.x() <= max(0, start) + 10, width  # after the quick access buttons
            menus = ribbon._menus_button
            assert menus is not None
            assert menus.geometry().right() >= ribbon.width() - 12, width  # still at the right
    finally:
        tabbar.setStyle(QApplication.style())
