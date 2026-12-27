"""Ribbon: the menu commands laid out in the order a model is built.

The ribbon owns no check or dialog. Every button wraps an existing ``QAction``
of the menu bar, so the shortcut, the enabled state, the help topic and the slot
are the menu's own. Where each command goes is :data:`layout.RIBBON_LAYOUT`
(tab → group → command); its icon is the command's SVG (:mod:`.icons`).

A group shows its large buttons (icon above the label) and then its other
commands in columns of three small rows (icon beside the label), as Office and
SAP2000 do; a whole submenu becomes one drop-down button. The menus stay
available: *Options → Use Ribbon* toggles the ribbon, and its **Menus** button
shows the menu bar without leaving it.

The user arranges it (:mod:`.prefs`): four display modes (full, compact, icons
only, tabs only), a Quick Access bar left of the tabs, groups they hide, and
**Restore Default Ribbon**. A right click on a button, a group or the tab strip,
or the options button beside **Menus**, offers those choices.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QActionGroup, QContextMenuEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTabBar,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from opensees_studio.views.i18n import tr
from opensees_studio.views.ribbon import prefs as ribbon_prefs
from opensees_studio.views.ribbon.arrange import arrange, items_by_key
from opensees_studio.views.ribbon.icons import command_icon_name, icon_for, menu_icon_name
from opensees_studio.views.ribbon.layout import CONTEXTUAL_TABS, RIBBON_LAYOUT
from opensees_studio.views.ribbon.model import RibbonGroup, RibbonItem, RibbonTab
from opensees_studio.views.ribbon.model import clean_label as _clean

#: Icon sizes of the large and the small buttons, in pixels.
LARGE_ICON = 32
SMALL_ICON = 16

#: Small buttons stacked per column.
ROWS = 3

#: Icon size of the **Icons Only** mode, between the small and the large one.
ICONS_ONLY = 20

#: The properties that tell the right-click menu which command and group a
#: button or group box is.
KEY_PROPERTY = "_ribbon_key"
GROUP_PROPERTY = "_ribbon_group"

#: Title of the group that collects menu commands the layout forgot.
OTHER = "Unplaced"


def _two_lines(text: str) -> str:
    """``"Coordinate System/Grids"`` → two lines split at the middle space."""
    words = text.replace("/", "/ ").split()
    if len(words) < 2:
        return text
    cut = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(text) / 2))
    lines = " ".join(words[:cut]) + "\n" + " ".join(words[cut:])
    return lines.replace("/ ", "/")


def _label_sync(button: QToolButton, action: Any, large: bool) -> Any:
    """A slot that puts the action's menu label on ``button``."""

    def sync() -> None:
        if not (isValid(button) and isValid(action)):
            return  # the window is being torn down
        label = _clean(action.text())
        text = _two_lines(label) if large else label
        button.setText(text.replace("&", "&&"))  # a literal "&", not a mnemonic
        if large:
            metrics = button.fontMetrics()
            widest = max(metrics.horizontalAdvance(line) for line in text.split("\n"))
            button.setFixedWidth(max(LARGE_ICON, widest) + 28)

    return sync


def _menu_at(menu_bar: Any, path: str) -> Any:
    """The submenu at ``"File/Import"`` (menu titles, accelerators ignored)."""
    actions = menu_bar.actions()
    menu = None
    for part in path.split("/"):
        menu = next(
            (a.menu() for a in actions if a.menu() is not None and _clean(a.text()) == part),
            None,
        )
        if menu is None:
            raise KeyError(f"no menu {path!r}")
        actions = menu.actions()
    return menu


def _leaf_actions(menu: Any) -> list[Any]:
    out: list[Any] = []
    for action in menu.actions():
        sub = action.menu()
        if sub is not None:
            out.extend(_leaf_actions(sub))
        elif not action.isSeparator() and action.text():
            out.append(action)
    return out


def build_ribbon_tabs(window: Any) -> list[RibbonTab]:
    """The tabs of :data:`RIBBON_LAYOUT`, resolved against ``window``.

    A menu command the layout does not place lands in an **Other** group of the
    Home tab, so it is never lost; the coverage test keeps that group empty.
    """
    menu_bar = window.menuBar()
    attribute_of = {id(v): k for k, v in vars(window).items() if k.startswith("_act_")}
    placed: set[int] = set()

    def build(tab: RibbonTab, groups: tuple[tuple[str, tuple[str, ...]], ...]) -> RibbonTab:
        for title, entries in groups:
            group = RibbonGroup(title=title, key=ribbon_prefs.group_key(tab.id, title))
            for entry in entries:
                name = entry.lstrip("*")
                if name.startswith("menu:"):
                    menu = _menu_at(menu_bar, name.removeprefix("menu:"))
                    placed.update(id(a) for a in _leaf_actions(menu))
                    item = RibbonItem(menu=menu, icon=menu_icon_name(menu.title()))
                else:
                    action = getattr(window, name)
                    placed.add(id(action))
                    item = RibbonItem(action=action, icon=command_icon_name(name))
                item.primary = entry.startswith("*")
                item.key = name
                group.items.append(item)
            tab.groups.append(group)
        return tab

    tabs = [build(RibbonTab(id=i, label=label), groups) for i, label, groups in RIBBON_LAYOUT]
    # The contextual tabs go right after Home, hidden until their workspace is on.
    tabs[1:1] = [
        build(RibbonTab(id=i, label=label, workspace=key), groups)
        for key, i, label, groups in CONTEXTUAL_TABS
    ]

    other = RibbonGroup(title=OTHER, key=ribbon_prefs.group_key(tabs[0].id, OTHER))
    for menu_action in menu_bar.actions():
        if menu_action.menu() is None:
            continue
        for action in _leaf_actions(menu_action.menu()):
            if id(action) not in placed:
                placed.add(id(action))
                name = attribute_of.get(id(action), "")
                other.items.append(
                    RibbonItem(action=action, icon=command_icon_name(name), key=name)
                )
    if other.items:
        tabs[0].groups.append(other)
    return tabs


# ── the widget ───────────────────────────────────────────────────
def keep_on_top(window: QMainWindow, bar: QToolBar) -> None:
    """Put the ribbon toolbar on a row of its own above the **View** toolbar.

    Called when the ribbon is built and again after a stored window layout is
    restored, since a layout saved by an older version has both on one row,
    which squeezes the ribbon into what the View toolbar leaves.
    """
    if window.toolBarArea(bar) != Qt.ToolBarArea.TopToolBarArea:
        window.addToolBar(Qt.ToolBarArea.TopToolBarArea, bar)
    below = window.findChild(QToolBar, "viewToolbar")
    if (
        below is None
        or below.isFloating()
        or window.toolBarArea(below) != Qt.ToolBarArea.TopToolBarArea
    ):
        return
    hidden = bar.isHidden()
    window.removeToolBar(bar)
    window.insertToolBar(below, bar)
    if not window.toolBarBreak(below):
        window.insertToolBarBreak(below)
    bar.setHidden(hidden)


class _Popup(QFrame):
    """The pop-up of **Tabs Only**; a right click in it reaches the ribbon."""

    def __init__(self, ribbon: RibbonBar) -> None:
        super().__init__(ribbon, Qt.WindowType.Popup)
        self._ribbon = ribbon

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self._ribbon.context_menu_at(self.childAt(event.pos()), event.globalPos())


class RibbonBar(QWidget):
    """The Quick Access bar and the tab strip, plus the groups of the selected tab."""

    tabChanged = Signal(str)
    """The id of the tab the user selected (``home``, ``design``, …)."""

    menusRequested = Signal()
    """The **Menus** button: show the classic menu bar."""

    prefsChanged = Signal()
    """The display mode, the Quick Access bar or the hidden groups changed."""

    def __init__(
        self,
        tabs: list[RibbonTab],
        parent: QWidget | None = None,
        prefs: ribbon_prefs.RibbonPrefs | None = None,
    ) -> None:
        super().__init__(parent)
        self._all_tabs = tabs
        self._prefs = ribbon_prefs.load() if prefs is None else prefs
        self._items = items_by_key(tabs)
        self._tabs = arrange(tabs, self._prefs)
        self._group_labels: list[tuple[QLabel, str]] = []
        self._menu_buttons: list[tuple[QToolButton, RibbonItem]] = []
        self._syncs: list[tuple[Any, Any]] = []
        self._closing_menus: set[int] = set()
        self._menus_button: QToolButton | None = None
        self._workspace = ""
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._build()
        self.setCurrentTab(self._first_visible())

    def tabs(self) -> list[RibbonTab]:
        """The tabs in the user's order, their own included."""
        return self._tabs

    def layout_tabs(self) -> list[RibbonTab]:
        """The tabs as the layout builds them, before the user's arrangement."""
        return self._all_tabs

    def items(self) -> dict[str, RibbonItem]:
        """Every button the layout places, by its entry (``"_act_run"``)."""
        return self._items

    def actions(self) -> list[Any]:
        """Every QAction the ribbon reaches, drop-down submenus included.

        The coverage test compares this list with the menu bar: no command is
        reachable from one and not the other.
        """
        out: list[Any] = []
        seen: set[int] = set()
        for tab in self._all_tabs:
            for group in tab.groups:
                for item in group.items:
                    reached = [item.action] if item.menu is None else _leaf_actions(item.menu)
                    for action in reached:
                        if id(action) not in seen:
                            seen.add(id(action))
                            out.append(action)
        return out

    # ── the user's arrangement ────────────────────────────────────
    def prefs(self) -> ribbon_prefs.RibbonPrefs:
        return self._prefs

    def mode(self) -> str:
        return self._prefs.mode

    def set_prefs(self, prefs: ribbon_prefs.RibbonPrefs) -> None:
        """Show ``prefs`` and remember them for the next session."""
        if prefs == self._prefs:
            return
        current = self.currentTab()
        self._prefs = prefs
        ribbon_prefs.save(prefs)
        self._close_popup()
        self._tabs = arrange(self._all_tabs, prefs)
        self._fill_tabbar()
        self._build_quick()
        self._build_pages()
        self._place_pages()
        visible = self.visible_tabs()
        self.setCurrentTab(current if current in visible else self._first_visible())
        self.prefsChanged.emit()

    def customize(self) -> None:
        """**Customize the Ribbon…**: the dialog, applied on OK."""
        from opensees_studio.views.ribbon.customize import CustomizeRibbonDialog

        dialog = CustomizeRibbonDialog(self, self._all_tabs, self._items, self._prefs)
        if dialog.exec():
            self.set_prefs(dialog.result_prefs())

    def set_mode(self, mode: str) -> None:
        """One of :data:`prefs.MODE_KEYS`; ``tabs`` keeps the mode to come back to."""
        if mode not in ribbon_prefs.MODE_KEYS:
            raise ValueError(f"unknown ribbon mode {mode!r}")
        expanded = self._prefs.expanded if mode == "tabs" else mode
        self.set_prefs(self._prefs.with_(mode=mode, expanded=expanded))

    def toggle_collapsed(self) -> None:
        """A double click on a tab: tabs only, or back to the mode before."""
        self.set_mode(self._prefs.expanded if self._prefs.mode == "tabs" else "tabs")

    def add_to_quick(self, key: str) -> None:
        if key in self._items and key not in self._prefs.quick:
            self.set_prefs(self._prefs.with_(quick=(*self._prefs.quick, key)))

    def remove_from_quick(self, key: str) -> None:
        quick = tuple(k for k in self._prefs.quick if k != key)
        self.set_prefs(self._prefs.with_(quick=quick))

    def hide_group(self, key: str) -> None:
        if key not in self._prefs.hidden:
            self.set_prefs(self._prefs.with_(hidden=(*self._prefs.hidden, key)))

    def show_hidden_groups(self) -> None:
        self.set_prefs(self._prefs.with_(hidden=()))

    def restore_defaults(self) -> None:
        """**Restore Default Ribbon**: full mode, the default Quick Access bar and the
        layout's own tabs and groups, every one shown."""
        self.set_prefs(ribbon_prefs.DEFAULT)

    def quick_buttons(self) -> list[QToolButton]:
        """The buttons of the Quick Access bar, left to right."""
        return [
            w
            for w in self._quick.findChildren(QToolButton)
            if w.parent() is self._quick and not w.isHidden()
        ]

    # ── building ──────────────────────────────────────────────────
    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._layout = layout

        row = QHBoxLayout()
        row.setContentsMargins(6, 2, 6, 0)
        row.setSpacing(6)
        self._quick = QWidget(self)
        self._quick_layout = QHBoxLayout(self._quick)
        self._quick_layout.setContentsMargins(0, 0, 0, 0)
        self._quick_layout.setSpacing(0)
        row.addWidget(self._quick)
        self._tabbar = QTabBar(self)
        self._tabbar.setExpanding(False)
        self._tabbar.setDrawBase(False)
        self._fill_tabbar()
        self._tabbar.currentChanged.connect(self._on_tab_changed)
        self._tabbar.tabBarClicked.connect(self._on_tab_clicked)
        self._tabbar.tabBarDoubleClicked.connect(lambda _index: self.toggle_collapsed())
        # The bar is as wide as its tabs and the stretch takes the rest: a QTabBar
        # places its tabs by the style's SH_TabBar_Alignment, which the macOS
        # style sets to centre, so any width beyond the tabs would centre them.
        row.addWidget(self._tabbar)
        row.addStretch(1)

        options = QToolButton(self)
        options.setToolTip(tr("Ribbon Display Options"))
        options.setAutoRaise(True)
        options.setIcon(icon_for("ribbon_options"))
        options.setIconSize(QSize(SMALL_ICON, SMALL_ICON))
        options.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        options.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        options_menu = QMenu(options)
        options_menu.aboutToShow.connect(lambda: self._fill_menu(options_menu, "", ""))
        options.setMenu(options_menu)
        row.addWidget(options)
        self._options_button = options
        menus = QToolButton(self)
        menus.setText(tr("Menus"))
        menus.setToolTip(tr("Menus"))
        menus.setAutoRaise(True)
        menus.setCheckable(True)
        menus.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        menus.setIcon(icon_for("menus"))
        menus.setIconSize(QSize(SMALL_ICON, SMALL_ICON))
        menus.clicked.connect(self.menusRequested)
        row.addWidget(menus)
        self._menus_button = menus
        layout.addLayout(row)

        self._stack = QStackedWidget(self)
        self._pages: dict[str, QWidget] = {}
        # Tabs Only shows the groups of a tab in a pop-up over the view, made
        # only when that mode is chosen: a hidden top-level window per ribbon
        # is not free for the window system.
        self._popup: QFrame | None = None
        self._build_quick()
        self._build_pages()
        self._place_pages()

    def _tab_visible(self, tab: RibbonTab) -> bool:
        if tab.id in self._prefs.hidden:
            return False
        return not tab.workspace or tab.workspace == self._workspace

    def _first_visible(self) -> str:
        return next((t.id for t in self._tabs if self._tab_visible(t)), "")

    def _fill_tabbar(self) -> None:
        """One tab per arranged tab; the hidden and other workspaces' ones hidden."""
        self._tabbar.blockSignals(True)
        while self._tabbar.count():
            self._tabbar.removeTab(0)
        for index, tab in enumerate(self._tabs):
            self._tabbar.addTab(tr(tab.label))
            self._tabbar.setTabVisible(index, self._tab_visible(tab))
        self._tabbar.blockSignals(False)

    def _build_quick(self) -> None:
        """The Quick Access bar: the user's commands, icons only, in every mode."""
        box = self._quick_layout
        while box.count():
            taken = box.takeAt(0)
            widget = taken.widget() if taken is not None else None
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        keys = [k for k in self._prefs.quick if k in self._items]
        for key in keys:
            item = self._items[key]
            button = QToolButton(self._quick)
            button.setAutoRaise(True)
            if item.menu is not None:
                button.setIcon(icon_for(item.icon))
                button.setMenu(item.menu)
                button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
                button.setToolTip(tr(item.label))
            else:
                if item.action.icon().isNull():
                    item.action.setIcon(icon_for(item.icon))
                button.setDefaultAction(item.action)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            button.setIconSize(QSize(SMALL_ICON, SMALL_ICON))
            button.setAccessibleName(item.label)
            button.setProperty(KEY_PROPERTY, key)
            box.addWidget(button)
        if keys:
            line = QFrame(self._quick)
            line.setFrameShape(QFrame.Shape.VLine)
            line.setFrameShadow(QFrame.Shadow.Sunken)
            box.addWidget(line)
        self._quick.setVisible(bool(keys))

    def _build_pages(self) -> None:
        """One page per tab in the current mode, without the hidden groups."""
        for action, sync in self._syncs:
            if isValid(action):
                action.changed.disconnect(sync)
        self._syncs.clear()
        self._group_labels.clear()
        self._menu_buttons.clear()
        for page in self._pages.values():
            self._stack.removeWidget(page)
            page.setParent(None)
            page.deleteLater()
        self._pages = {}
        for tab in self._tabs:
            self._pages[tab.id] = self._build_page(tab)
            self._stack.addWidget(self._pages[tab.id])

    def _place_pages(self) -> None:
        """The groups under the tabs, or in the pop-up of **Tabs Only**."""
        in_popup = self._popup is not None and self._stack.parentWidget() is self._popup
        if self._prefs.mode == "tabs" and not in_popup:
            self._ensure_popup()[1].addWidget(self._stack)
        elif self._prefs.mode != "tabs" and (in_popup or self._layout.indexOf(self._stack) < 0):
            self._layout.addWidget(self._stack, 1)
        self._stack.show()
        self.updateGeometry()

    def _build_page(self, tab: RibbonTab) -> QWidget:
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget(scroll)
        row = QHBoxLayout(holder)
        row.setContentsMargins(4, 2, 4, 0)
        row.setSpacing(0)
        shown = [g for g in tab.groups if g.key not in self._prefs.hidden]
        for index, group in enumerate(shown):
            if index:
                line = QWidget(holder)
                line.setFixedWidth(1)
                line.setStyleSheet("background: palette(mid);")
                row.addWidget(line)
            row.addWidget(self._build_group(group, holder))
        row.addStretch(1)
        scroll.setWidget(holder)
        # Room for the groups and, on a narrow window, the scroll bar under them.
        bar = scroll.horizontalScrollBar().sizeHint().height()
        scroll.setFixedHeight(holder.sizeHint().height() + bar)
        return scroll

    def _build_group(self, group: RibbonGroup, parent: QWidget) -> QWidget:
        box = QWidget(parent)
        box.setProperty(GROUP_PROPERTY, group.key)
        outer = QVBoxLayout(box)
        outer.setContentsMargins(4, 0, 4, 0)
        outer.setSpacing(0)

        body = QHBoxLayout()
        body.setSpacing(2)
        if self._prefs.mode != "full":
            # Compact and Icons Only: one row of small buttons, no group title.
            outer.setContentsMargins(2, 0, 2, 0)
            body.setSpacing(1)
            for item in group.items:
                body.addWidget(self._button(item, group, large=False))
            outer.addLayout(body)
            return box
        small: list[RibbonItem] = []
        for item in group.items:
            if item.primary:
                body.addWidget(self._button(item, group, large=True))
            else:
                small.append(item)
        if small:
            grid = QGridLayout()
            grid.setHorizontalSpacing(2)
            grid.setVerticalSpacing(0)
            for index, item in enumerate(small):
                grid.addWidget(
                    self._button(item, group, large=False),
                    index % ROWS,
                    index // ROWS,
                    Qt.AlignmentFlag.AlignLeft,
                )
            body.addLayout(grid)
        body.addStretch(1)
        outer.addLayout(body, 1)

        title = QLabel(tr(group.title), box)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font = title.font()
        font.setPointSizeF(max(font.pointSizeF() - 1.5, 7.5))
        title.setFont(font)
        title.setEnabled(False)  # the palette's muted text colour
        outer.addWidget(title)
        self._group_labels.append((title, group.title))
        return box

    def _button(self, item: RibbonItem, group: RibbonGroup, *, large: bool) -> QToolButton:
        button = QToolButton(self)
        button.setAutoRaise(True)
        icons_only = self._prefs.mode == "icons"
        tabs_only = self._prefs.mode == "tabs"
        size = LARGE_ICON if large else ICONS_ONLY if icons_only else SMALL_ICON
        icon = icon_for(item.icon)
        if item.menu is not None:
            button.setText(tr(item.label))
            button.setIcon(icon)
            button.setMenu(item.menu)
            button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            button.setToolTip(tr(item.label))
            self._menu_buttons.append((button, item))
            if tabs_only and id(item.menu) not in self._closing_menus:
                self._closing_menus.add(id(item.menu))
                item.menu.triggered.connect(self._close_popup)
        else:
            if item.action.icon().isNull():
                item.action.setIcon(icon)
            button.setDefaultAction(item.action)
            # The full menu label, not a toolbar's short icon text; a large
            # button breaks it over two lines instead of eliding it.
            sync = _label_sync(button, item.action, large)
            item.action.changed.connect(sync)
            self._syncs.append((item.action, sync))
            sync()
            if tabs_only:  # a connection per button only where it is needed
                button.clicked.connect(self._close_popup)
        button.setAccessibleName(item.label)
        button.setIconSize(QSize(size, size))
        button.setProperty(KEY_PROPERTY, item.key)
        button.setProperty(GROUP_PROPERTY, group.key)
        if large:
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        elif icons_only:
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            button.setFixedSize(size + 8, size + 8)
        else:
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setFixedHeight(SMALL_ICON + 8)
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        return button

    # ── the right-click menu ──────────────────────────────────────
    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        # A button, a group or the tab strip ignores the event, so it lands here.
        self.context_menu_at(self.childAt(event.pos()), event.globalPos())

    def context_menu_at(self, widget: QWidget | None, at: QPoint) -> QMenu:
        """The right-click menu for ``widget``: its command and group, if any.

        One handler for the whole ribbon rather than a connection per button,
        which a window with hundreds of buttons pays for when it is destroyed.
        """
        key = group = ""
        while widget is not None and widget is not self and widget is not self._popup:
            key = key or str(widget.property(KEY_PROPERTY) or "")
            group = group or str(widget.property(GROUP_PROPERTY) or "")
            widget = widget.parentWidget()
        return self._popup_menu(at, key, group)

    def _popup_menu(self, at: QPoint, key: str = "", group: str = "") -> QMenu:
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._fill_menu(menu, key, group)
        menu.popup(at)
        return menu

    def _fill_menu(self, menu: QMenu, key: str, group: str) -> None:
        """The command's, the group's and the ribbon's choices.

        A choice rebuilds the ribbon, so it runs once the menu has closed: the
        button that opened it must not be deleted under its own signal.
        """

        def later(slot: Any) -> Any:
            return lambda _checked=False: QTimer.singleShot(0, slot)

        menu.clear()
        if key in self._prefs.quick:
            menu.addAction(
                icon_for("quick_access_remove"), tr("Remove from Quick Access Toolbar")
            ).triggered.connect(later(lambda: self.remove_from_quick(key)))
        elif key:
            menu.addAction(
                icon_for("quick_access_add"), tr("Add to Quick Access Toolbar")
            ).triggered.connect(later(lambda: self.add_to_quick(key)))
        if group:
            title = tr(group.split("/", 1)[1])
            menu.addAction(
                icon_for("hide_group"), tr("Hide the Group {name}").format(name=title)
            ).triggered.connect(later(lambda: self.hide_group(group)))
        if key or group:
            menu.addSeparator()
        display = menu.addMenu(icon_for("ribbon_options"), tr("Ribbon Display"))
        choices = QActionGroup(display)
        for mode, label, icon in ribbon_prefs.MODES:
            action = display.addAction(icon_for(icon), tr(label))
            action.setCheckable(True)
            action.setChecked(mode == self._prefs.mode)
            choices.addAction(action)
            action.triggered.connect(later(lambda m=mode: self.set_mode(m)))
        show = menu.addAction(icon_for("show_groups"), tr("Show Hidden Groups"))
        show.setEnabled(bool(self._prefs.hidden))
        show.triggered.connect(later(self.show_hidden_groups))
        menu.addSeparator()
        menu.addAction(icon_for("ribbon_customize"), tr("Customize the Ribbon…")).triggered.connect(
            later(self.customize)
        )
        menu.addAction(icon_for("ribbon_restore"), tr("Restore Default Ribbon")).triggered.connect(
            later(self.restore_defaults)
        )

    # ── Tabs Only ─────────────────────────────────────────────────
    def _on_tab_clicked(self, index: int) -> None:
        if self._prefs.mode == "tabs" and index >= 0:
            # After ``currentChanged``, so the pop-up shows the clicked tab.
            QTimer.singleShot(0, self.show_popup)

    def show_popup(self) -> None:
        """Tabs Only: the groups of the current tab over the view, under the strip."""
        if self._prefs.mode != "tabs":
            return
        page = self._stack.currentWidget()
        height = page.minimumHeight() if page is not None else 0
        popup = self._ensure_popup()[0]
        popup.setFixedSize(self.width(), height + 2)
        popup.move(self.mapToGlobal(QPoint(0, self.height())))
        popup.show()

    def popup_visible(self) -> bool:
        return self._popup is not None and self._popup.isVisible()

    def _close_popup(self, *_args: Any) -> None:
        if self._popup is not None and isValid(self._popup):
            self._popup.hide()

    def _ensure_popup(self) -> tuple[QFrame, QVBoxLayout]:
        if self._popup is None:
            self._popup = _Popup(self)
            self._popup.setFrameShape(QFrame.Shape.StyledPanel)
            self._popup_layout = QVBoxLayout(self._popup)
            self._popup_layout.setContentsMargins(1, 1, 1, 1)
        return self._popup, self._popup_layout

    # ── navigation ────────────────────────────────────────────────
    def _on_tab_changed(self, index: int) -> None:
        if not 0 <= index < len(self._tabs):
            return
        tab = self._tabs[index]
        self._stack.setCurrentWidget(self._pages[tab.id])
        self.tabChanged.emit(tab.id)

    def retranslate(self) -> None:
        """Re-label tabs, groups and drop-downs after a language change.

        The command buttons follow their action, which the menus retranslate.
        """
        for index, tab in enumerate(self._tabs):
            self._tabbar.setTabText(index, tr(tab.label))
        for title_label, title_text in self._group_labels:
            title_label.setText(tr(title_text))
        for button, item in self._menu_buttons:
            button.setText(tr(item.label))
            button.setToolTip(tr(item.label))
        self._options_button.setToolTip(tr("Ribbon Display Options"))
        if self._menus_button is not None:
            self._menus_button.setText(tr("Menus"))
            self._menus_button.setToolTip(tr("Menus"))
        self._build_quick()

    def set_menus_visible(self, visible: bool) -> None:
        """Reflect the menu bar state on the **Menus** button."""
        if self._menus_button is not None:
            self._menus_button.setChecked(visible)

    def set_workspace(self, key: str) -> None:
        """Show the contextual tabs of workspace ``key`` and hide the others.

        A hidden tab that was selected gives way to the first general tab; a
        newly shown one is selected, so the user sees what the workspace adds.
        Setting the workspace the strip already shows changes nothing.
        """
        if key == self._workspace:
            return
        self._workspace = key
        current = self.currentTab()
        shown = ""
        for index, tab in enumerate(self._tabs):
            if not tab.workspace:
                continue
            visible = self._tab_visible(tab)
            self._tabbar.setTabVisible(index, visible)
            if visible:
                shown = shown or tab.id
        if shown and shown != current:
            self.setCurrentTab(shown)
        elif not shown and any(t.id == current and t.workspace for t in self._tabs):
            self.setCurrentTab(self._first_visible())

    def visible_tabs(self) -> list[str]:
        """The ids of the tabs the strip shows now."""
        return [t.id for i, t in enumerate(self._tabs) if self._tabbar.isTabVisible(i)]

    def setCurrentTab(self, tab_id: str) -> None:
        for index, tab in enumerate(self._tabs):
            if tab.id == tab_id:
                self._tabbar.setCurrentIndex(index)
                self._stack.setCurrentWidget(self._pages[tab.id])
                return

    def currentTab(self) -> str:
        index = self._tabbar.currentIndex()
        return self._tabs[index].id if 0 <= index < len(self._tabs) else ""
