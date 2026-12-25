"""**Customize the Ribbon…**: the user's tabs, groups and their order.

Left, every command of the ribbon (all, or those of one tab, and a search box);
right, the general tabs with their groups. A check box shows or hides a tab or
a group; the arrows move a tab, a group within its tab, or a command within a
group of the user's own. **New Tab** and **New Group** make the user's own,
which **Add** fills with the command chosen on the left; only those can be
renamed or removed (a built-in one is hidden instead). The display mode is the
combo box at the top. **Restore Defaults** puts the dialog back to the layout's
ribbon, **Import…**/**Export…** read and write the arrangement as a JSON file,
and nothing reaches the ribbon until **OK**.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.views.i18n import tr
from opensees_studio.views.ribbon import prefs as ribbon_prefs
from opensees_studio.views.ribbon.arrange import arrange, specs_of
from opensees_studio.views.ribbon.icons import icon_for
from opensees_studio.views.ribbon.model import RibbonGroup, RibbonItem, RibbonTab

#: Where a tree row keeps its place in the model: ("tab", t), ("group", t, g)
#: or ("command", t, g, c).
_PATH = int(Qt.ItemDataRole.UserRole)
_KEY = int(Qt.ItemDataRole.UserRole) + 1


@dataclass
class _Group:
    key: str
    title: str
    items: list[RibbonItem] = field(default_factory=list)
    custom: bool = False


@dataclass
class _Tab:
    id: str
    label: str
    groups: list[_Group] = field(default_factory=list)
    custom: bool = False


class CustomizeRibbonDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None,
        tabs: list[RibbonTab],
        items: dict[str, RibbonItem],
        prefs: ribbon_prefs.RibbonPrefs,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Customize the Ribbon"))
        self.setWindowIcon(icon_for("ribbon_customize"))
        self.resize(920, 600)
        self._general = [t for t in tabs if not t.workspace]
        self._items = items
        self._prefs = prefs
        self._model: list[_Tab] = []
        self._hidden: set[str] = set()
        self._filling = False
        self._build()
        self._load(prefs)

    # ── the model ─────────────────────────────────────────────────
    def _load(self, prefs: ribbon_prefs.RibbonPrefs) -> None:
        self._model = [
            _Tab(
                id=t.id,
                label=t.label,
                custom=t.custom,
                groups=[_Group(g.key, g.title, list(g.items), g.custom) for g in t.groups],
            )
            for t in arrange(self._general, prefs)
        ]
        self._hidden = set(prefs.hidden)
        self._mode.setCurrentIndex(ribbon_prefs.MODE_KEYS.index(prefs.mode))
        self._fill_tree(("tab", 0))

    def _as_tabs(self) -> list[RibbonTab]:
        return [
            RibbonTab(
                id=t.id,
                label=t.label,
                custom=t.custom,
                groups=[RibbonGroup(g.title, list(g.items), g.key, g.custom) for g in t.groups],
            )
            for t in self._model
        ]

    def result_prefs(self) -> ribbon_prefs.RibbonPrefs:
        """What **OK** gives the ribbon: the layout's order is stored as empty."""
        specs = specs_of(self._as_tabs())
        if specs == specs_of(self._general):
            specs = ()
        keys = {t.id for t in self._model} | {g.key for t in self._model for g in t.groups}
        mode = ribbon_prefs.MODE_KEYS[self._mode.currentIndex()]
        expanded = self._prefs.expanded if mode == "tabs" else mode
        return self._prefs.with_(
            mode=mode,
            expanded=expanded,
            hidden=tuple(k for k in sorted(self._hidden) if k in keys),
            tabs=specs,
        )

    def _next_id(self) -> str:
        used = [t.id for t in self._model] + [g.key for t in self._model for g in t.groups]
        numbers = [
            int(k.removeprefix(ribbon_prefs.CUSTOM))
            for k in used
            if k.startswith(ribbon_prefs.CUSTOM) and k.removeprefix(ribbon_prefs.CUSTOM).isdigit()
        ]
        return f"{ribbon_prefs.CUSTOM}{max(numbers, default=0) + 1}"

    # ── widgets ───────────────────────────────────────────────────
    def _button(self, text: str, icon: str, slot: object) -> QPushButton:
        button = QPushButton(icon_for(icon), tr(text), self)
        button.clicked.connect(slot)
        return button

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel(tr("Ribbon Display") + ":", self))
        self._mode = QComboBox(self)
        for _key, label, icon in ribbon_prefs.MODES:
            self._mode.addItem(icon_for(icon), tr(label))
        top.addWidget(self._mode)
        top.addStretch(1)
        layout.addLayout(top)

        body = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(QLabel("Choose commands from:", self))
        self._source = QComboBox(self)
        self._source.addItem(icon_for("ribbon_icons"), tr("All Commands"), "")
        for tab in self._general:
            self._source.addItem(icon_for("ribbon_tabs"), tr(tab.label), tab.id)
        self._source.currentIndexChanged.connect(self._fill_commands)
        left.addWidget(self._source)
        self._search = QLineEdit(self)
        self._search.setPlaceholderText(tr("Search"))
        self._search.textChanged.connect(self._fill_commands)
        left.addWidget(self._search)
        self._commands = QListWidget(self)
        self._commands.currentRowChanged.connect(lambda _row: self._refresh_buttons())
        self._commands.itemDoubleClicked.connect(lambda _item: self.add_command())
        left.addWidget(self._commands, 1)
        body.addLayout(left, 2)

        middle = QVBoxLayout()
        middle.addStretch(1)
        self._add = self._button("Add", "ribbon_add_command", self.add_command)
        self._remove_command = self._button("Remove", "ribbon_remove_command", self.remove)
        middle.addWidget(self._add)
        middle.addWidget(self._remove_command)
        middle.addStretch(1)
        body.addLayout(middle)

        right = QVBoxLayout()
        right.addWidget(QLabel("Tabs and groups of the ribbon (ticked ones show):", self))
        self._tree = QTreeWidget(self)
        self._tree.setHeaderHidden(True)
        self._tree.currentItemChanged.connect(lambda *_a: self._refresh_buttons())
        self._tree.itemChanged.connect(self._on_checked)
        right.addWidget(self._tree, 1)
        body.addLayout(right, 3)

        arrows = QVBoxLayout()
        arrows.addStretch(1)
        self._up = self._button("Move Up", "ribbon_move_up", lambda: self.move_selected(-1))
        self._down = self._button("Move Down", "ribbon_move_down", lambda: self.move_selected(1))
        arrows.addWidget(self._up)
        arrows.addWidget(self._down)
        arrows.addStretch(1)
        body.addLayout(arrows)
        layout.addLayout(body, 1)

        edits = QGridLayout()
        self._new_tab = self._button("New Tab", "ribbon_new_tab", self.new_tab)
        self._new_group = self._button("New Group", "ribbon_new_group", self.new_group)
        self._rename = self._button("Rename…", "ribbon_rename", self.rename)
        self._delete = self._button("Delete", "ribbon_remove", self.remove)
        for column, button in enumerate((self._new_tab, self._new_group, self._rename)):
            edits.addWidget(button, 0, column)
        edits.addWidget(self._delete, 0, 3)
        edits.setColumnStretch(4, 1)
        edits.addWidget(self._button("Restore Defaults", "ribbon_restore", self.restore), 0, 5)
        layout.addLayout(edits)

        bottom = QHBoxLayout()
        bottom.addWidget(self._button("Import…", "ribbon_import", self.import_file))
        bottom.addWidget(self._button("Export…", "ribbon_export", self.export_file))
        bottom.addStretch(1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        bottom.addWidget(buttons)
        layout.addLayout(bottom)
        self._fill_commands()

    def _fill_commands(self) -> None:
        source = self._source.currentData()
        if source:
            tab = next(t for t in self._general if t.id == source)
            keys = [i.key for g in tab.groups for i in g.items]
        else:
            keys = list(self._items)
        needle = self._search.text().strip().lower()
        self._commands.clear()
        for key in dict.fromkeys(keys):
            item = self._items[key]
            label = tr(item.label)
            if needle and needle not in label.lower():
                continue
            row = QListWidgetItem(icon_for(item.icon), label)
            row.setData(_KEY, key)
            self._commands.addItem(row)
        self._refresh_buttons()

    def _fill_tree(self, select: tuple[Any, ...] | None = None) -> None:
        self._filling = True
        self._tree.clear()
        chosen: QTreeWidgetItem | None = None
        for ti, tab in enumerate(self._model):
            tab_row = QTreeWidgetItem([tr(tab.label)])
            tab_row.setIcon(0, icon_for("ribbon_new_tab" if tab.custom else "ribbon_tabs"))
            tab_row.setData(0, _PATH, ("tab", ti))
            tab_row.setFlags(tab_row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            tab_row.setCheckState(0, self._state(tab.id))
            self._tree.addTopLevelItem(tab_row)
            for gi, group in enumerate(tab.groups):
                group_row = QTreeWidgetItem([tr(group.title)])
                group_row.setIcon(
                    0, icon_for("ribbon_new_group" if group.custom else "ribbon_compact")
                )
                group_row.setData(0, _PATH, ("group", ti, gi))
                group_row.setFlags(group_row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                group_row.setCheckState(0, self._state(group.key))
                tab_row.addChild(group_row)
                for ci, item in enumerate(group.items):
                    row = QTreeWidgetItem([tr(item.label)])
                    row.setIcon(0, icon_for(item.icon))
                    row.setData(0, _PATH, ("command", ti, gi, ci))
                    group_row.addChild(row)
                    if select == ("command", ti, gi, ci):
                        chosen = row
                if select == ("group", ti, gi):
                    chosen = group_row
                if group.custom or (select and select[1:3] == (ti, gi)):
                    group_row.setExpanded(True)
            if select == ("tab", ti):
                chosen = tab_row
            if tab.custom or (select and len(select) > 1 and select[1] == ti):
                tab_row.setExpanded(True)
        self._filling = False
        if chosen is not None:
            self._tree.setCurrentItem(chosen)
        self._refresh_buttons()

    def _state(self, key: str) -> Qt.CheckState:
        return Qt.CheckState.Unchecked if key in self._hidden else Qt.CheckState.Checked

    def _on_checked(self, row: QTreeWidgetItem, _column: int) -> None:
        if self._filling:
            return
        path = row.data(0, _PATH)
        if path[0] == "tab":
            key = self._model[path[1]].id
        elif path[0] == "group":
            key = self._model[path[1]].groups[path[2]].key
        else:
            return
        if row.checkState(0) == Qt.CheckState.Checked:
            self._hidden.discard(key)
        else:
            self._hidden.add(key)

    # ── the selection ─────────────────────────────────────────────
    def selected_path(self) -> tuple[Any, ...]:
        row = self._tree.currentItem()
        return tuple(row.data(0, _PATH)) if row is not None else ()

    def select(self, path: tuple[Any, ...]) -> None:
        """Select the row at ``path`` (``("group", 0, 2)``…)."""
        self._fill_tree(path)

    def _target_group(self) -> tuple[int, int] | None:
        """The group of the user's own that **Add** fills, from the selection."""
        path = self.selected_path()
        if len(path) >= 3:
            ti, gi = int(path[1]), int(path[2])
            if self._model[ti].groups[gi].custom:
                return ti, gi
        return None

    def _custom_selected(self) -> bool:
        path = self.selected_path()
        if not path:
            return False
        ti = int(path[1])
        if path[0] == "tab":
            return bool(self._model[ti].custom)
        return bool(self._model[ti].groups[int(path[2])].custom)

    def _refresh_buttons(self) -> None:
        path = self.selected_path()
        self._add.setEnabled(
            self._commands.currentItem() is not None and self._target_group() is not None
        )
        in_own = bool(path) and path[0] == "command" and self._target_group() is not None
        self._remove_command.setEnabled(in_own)
        self._rename.setEnabled(bool(path) and path[0] != "command" and self._custom_selected())
        self._delete.setEnabled(bool(path) and (in_own or self._custom_selected()))
        self._up.setEnabled(bool(path) and self._can_move(path, -1))
        self._down.setEnabled(bool(path) and self._can_move(path, 1))
        self._new_group.setEnabled(bool(path))

    def _siblings(self, path: tuple[Any, ...]) -> list[Any]:
        ti = int(path[1])
        if path[0] == "tab":
            return self._model
        gi = int(path[2])
        if path[0] == "group":
            return self._model[ti].groups
        if not self._model[ti].groups[gi].custom:
            return []  # a built-in group's commands follow the layout
        return self._model[ti].groups[gi].items

    def _can_move(self, path: tuple[Any, ...], step: int) -> bool:
        siblings = self._siblings(path)
        index = int(path[-1]) + step
        return bool(siblings) and 0 <= index < len(siblings)

    # ── the edits ─────────────────────────────────────────────────
    def move_selected(self, step: int) -> None:
        """Move the selected tab, group or command of an own group up (-1) or down."""
        path = self.selected_path()
        if not path or not self._can_move(path, step):
            return
        siblings = self._siblings(path)
        index = int(path[-1])
        siblings[index], siblings[index + step] = siblings[index + step], siblings[index]
        self._fill_tree((*path[:-1], index + step))

    def new_tab(self) -> None:
        """A tab of the user's own, with one empty group, after the selected tab."""
        path = self.selected_path()
        at = int(path[1]) + 1 if path else len(self._model)
        tab = _Tab(id=self._next_id(), label=tr("New Tab"), custom=True)
        self._model.insert(at, tab)
        tab.groups.append(_Group(key=self._next_id(), title=tr("New Group"), custom=True))
        self._fill_tree(("group", at, 0))

    def new_group(self) -> None:
        """An empty group of the user's own at the end of the selected tab."""
        path = self.selected_path()
        if not path:
            return
        ti = int(path[1])
        groups = self._model[ti].groups
        groups.append(_Group(key=self._next_id(), title=tr("New Group"), custom=True))
        self._fill_tree(("group", ti, len(groups) - 1))

    def add_command(self) -> None:
        """Put the command chosen on the left at the end of the selected own group."""
        target = self._target_group()
        row = self._commands.currentItem()
        if target is None or row is None:
            return
        ti, gi = target
        group = self._model[ti].groups[gi]
        key = row.data(_KEY)
        if all(i.key != key for i in group.items):
            group.items.append(self._items[key])
        index = next(i for i, item in enumerate(group.items) if item.key == key)
        self._fill_tree(("command", ti, gi, index))

    def rename(self, _checked: bool = False, *, text: str | None = None) -> None:
        """Rename the selected tab or group of the user's own."""
        path = self.selected_path()
        if not path or path[0] == "command" or not self._custom_selected():
            return
        ti = int(path[1])
        target: _Tab | _Group = (
            self._model[ti] if path[0] == "tab" else self._model[ti].groups[int(path[2])]
        )
        current = target.label if isinstance(target, _Tab) else target.title
        if text is None:
            text, ok = QInputDialog.getText(self, tr("Rename"), tr("Name:"), text=current)
            if not ok:
                return
        text = text.strip()
        if not text:
            return
        if isinstance(target, _Tab):
            target.label = text
        else:
            target.title = text
        self._fill_tree(path)

    def remove(self) -> None:
        """Remove the selected own tab or group, or a command from an own group."""
        path = self.selected_path()
        if not path:
            return
        ti = int(path[1])
        if path[0] == "command":
            if self._target_group() is None:
                return
            items = self._model[ti].groups[int(path[2])].items
            del items[int(path[3])]
            self._fill_tree(("group", ti, path[2]))
            return
        if not self._custom_selected():
            return
        if path[0] == "tab":
            removed = self._model.pop(ti)
            # A built-in group the user had moved here goes back to its own tab.
            moved = [g for g in removed.groups if not g.custom]
            for group in moved:
                home = group.key.split("/", 1)[0]
                tab = next((t for t in self._model if t.id == home), None)
                (tab or self._model[0]).groups.append(group)
            self._fill_tree(("tab", max(ti - 1, 0)) if self._model else None)
        else:
            del self._model[ti].groups[int(path[2])]
            self._fill_tree(("tab", ti))

    def restore(self) -> None:
        """**Restore Defaults**: the layout's ribbon, every tab and group shown."""
        self._load(ribbon_prefs.DEFAULT.with_(quick=self._prefs.quick))

    def import_file(self, _checked: bool = False, *, path: str | None = None) -> None:
        if path is None:
            path, _ = QFileDialog.getOpenFileName(
                self, tr("Import Ribbon"), "", tr("Ribbon files (*.json)")
            )
            if not path:
                return
        prefs = ribbon_prefs.from_export(Path(path).read_text(encoding="utf-8"))
        if prefs is None:
            QMessageBox.warning(
                self, tr("Import Ribbon"), tr("This file is not an exported ribbon.")
            )
            return
        self._prefs = self._prefs.with_(quick=prefs.quick, expanded=prefs.expanded)
        self._load(prefs)

    def export_file(self, _checked: bool = False, *, path: str | None = None) -> None:
        if path is None:
            path, _ = QFileDialog.getSaveFileName(
                self, tr("Export Ribbon"), "ribbon.json", tr("Ribbon files (*.json)")
            )
            if not path:
                return
        prefs = self.result_prefs()
        Path(path).write_text(ribbon_prefs.to_json(prefs, export=True), encoding="utf-8")
