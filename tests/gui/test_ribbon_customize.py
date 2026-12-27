"""Customize the Ribbon: the user's own tabs and groups, the order, import and export."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialogButtonBox,
    QPushButton,
    QTreeWidgetItemIterator,
)

from opensees_studio.views.main_window import MainWindow
from opensees_studio.views.ribbon import prefs as ribbon_prefs
from opensees_studio.views.ribbon.arrange import arrange, specs_of
from opensees_studio.views.ribbon.customize import _KEY, CustomizeRibbonDialog
from opensees_studio.views.ribbon.prefs import GroupSpec, TabSpec


@pytest.fixture
def window(qtbot):  # type: ignore[no-untyped-def]
    ribbon_prefs.save(ribbon_prefs.DEFAULT)
    win = MainWindow()
    qtbot.addWidget(win)
    yield win
    ribbon_prefs.save(ribbon_prefs.DEFAULT)


def _dialog(window: MainWindow) -> CustomizeRibbonDialog:
    ribbon = window._ribbon
    return CustomizeRibbonDialog(window, ribbon.layout_tabs(), ribbon.items(), ribbon.prefs())


def _choose(dialog: CustomizeRibbonDialog, key: str) -> None:
    for row in range(dialog._commands.count()):
        if dialog._commands.item(row).data(_KEY) == key:
            dialog._commands.setCurrentRow(row)
            return
    raise AssertionError(f"{key} is not in the list")


def test_the_layout_order_is_stored_as_empty(window: MainWindow) -> None:
    dialog = _dialog(window)
    assert dialog.result_prefs() == ribbon_prefs.DEFAULT


def test_a_tab_of_your_own_with_your_commands(window: MainWindow) -> None:
    dialog = _dialog(window)
    dialog.select(("tab", 0))
    dialog.new_tab()  # selects its first group
    dialog.rename(text="Lo que más uso")
    for key in ("_act_run", "_act_section_library"):
        _choose(dialog, key)
        dialog.select(("group", 1, 0))
        dialog.add_command()
    dialog.select(("tab", 1))
    dialog.rename(text="Mis comandos")
    prefs = dialog.result_prefs()

    window._ribbon.set_prefs(prefs)
    tab = next(t for t in window._ribbon.tabs() if t.custom)
    assert (tab.label, tab.custom) == ("Mis comandos", True)
    group = tab.groups[0]
    assert group.title == "Lo que más uso"
    assert [i.key for i in group.items] == ["_act_run", "_act_section_library"]
    assert all(i.primary for i in group.items)  # a short group shows large buttons
    assert "home" in window._ribbon.visible_tabs()
    # Remembered for the next session.
    assert ribbon_prefs.load() == prefs


def test_moving_and_hiding_tabs_and_groups(window: MainWindow) -> None:
    dialog = _dialog(window)
    dialog.select(("tab", 2))  # Draw
    dialog.move_selected(-1)
    dialog.select(("group", 0, 1))  # Home / New
    dialog.move_selected(-1)
    dialog.select(("tab", 3))
    dialog._tree.currentItem().setCheckState(0, Qt.CheckState.Unchecked)
    prefs = dialog.result_prefs()

    ids = [t.id for t in prefs.tabs]
    assert ids[:3] == ["home", "draw", "define"]
    assert [g.key for g in prefs.tabs[0].groups][:2] == ["home/New", "home/File"]
    assert prefs.hidden == (ids[3],)

    window._ribbon.set_prefs(prefs)
    assert ids[3] not in window._ribbon.visible_tabs()
    assert window._ribbon.visible_tabs()[:3] == ["home", "draw", "define"]


def test_a_built_in_group_cannot_be_renamed_or_deleted(window: MainWindow) -> None:
    dialog = _dialog(window)
    dialog.select(("group", 0, 0))
    assert not dialog._rename.isEnabled()
    assert not dialog._delete.isEnabled()
    assert not dialog._add.isEnabled()  # only a group of your own takes commands
    before = dialog.result_prefs()
    dialog.remove()
    assert dialog.result_prefs() == before


def test_restore_defaults_and_cancel(window: MainWindow) -> None:
    dialog = _dialog(window)
    dialog.new_tab()
    dialog._mode.setCurrentIndex(1)
    dialog.restore()
    assert dialog.result_prefs() == ribbon_prefs.DEFAULT
    dialog.reject()
    assert window._ribbon.prefs() == ribbon_prefs.DEFAULT


def test_export_and_import(window: MainWindow, tmp_path: Path) -> None:
    dialog = _dialog(window)
    dialog.new_tab()
    dialog._mode.setCurrentIndex(2)
    target = tmp_path / "ribbon.json"
    dialog.export_file(path=str(target))
    exported = dialog.result_prefs()

    other = _dialog(window)
    other.import_file(path=str(target))
    assert other.result_prefs() == exported
    assert other.result_prefs().mode == "icons"


def test_a_newer_layout_shows_what_the_stored_order_lacks(window: MainWindow) -> None:
    tabs = window._ribbon.layout_tabs()
    general = [t for t in tabs if not t.workspace]
    # An order stored before "home/Session" and the "help" tab existed, with
    # a tab the layout no longer has.
    kept = (
        TabSpec(
            id=t.id,
            groups=tuple(GroupSpec(key=g.key) for g in t.groups if g.key != "home/Session"),
        )
        for t in general
        if t.id != "help"
    )
    stored = (*kept, TabSpec(id="gone", groups=(GroupSpec(key="gone/x"),)))
    shown = arrange(tabs, ribbon_prefs.DEFAULT.with_(tabs=stored))
    shown_general = [t for t in shown if not t.workspace]
    assert specs_of(shown_general) != stored
    assert shown_general[0].groups[-1].key == "home/Session"
    assert shown_general[-1].id == "help"
    assert all(t.id != "gone" for t in shown)


def test_every_control_of_the_dialog_has_an_icon(window: MainWindow) -> None:
    dialog = _dialog(window)
    dialog.new_tab()
    # OK and Cancel are the platform's own, as in every dialog.
    missing = [
        b.text()
        for b in dialog.findChildren(QPushButton)
        if b.icon().isNull() and not isinstance(b.parent(), QDialogButtonBox)
    ]
    for combo in dialog.findChildren(QComboBox):
        missing += [combo.itemText(i) for i in range(combo.count()) if combo.itemIcon(i).isNull()]
    missing += [
        dialog._commands.item(i).text()
        for i in range(dialog._commands.count())
        if dialog._commands.item(i).icon().isNull()
    ]
    rows = QTreeWidgetItemIterator(dialog._tree)
    while rows.value():
        if rows.value().icon(0).isNull():
            missing.append(rows.value().text(0))
        rows += 1
    assert not missing, f"without an icon: {missing}"
