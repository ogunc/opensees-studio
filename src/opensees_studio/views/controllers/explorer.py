"""The right-click menu and the double-click of the Model Explorer.

A joint or element row (or the Nodes and Elements categories, meaning all of
them) offers what the viewport does with something drawn: Select, Deselect,
Isolate, Hide and Show. Hiding and isolating act on the focused viewport only,
like View → Hide Selected; the project keeps every object. A row that is not
drawn (a material, a section, a case) offers the dialog that edits it, open on
that row, and its category the one that defines a new one; time series and
load patterns have no editor of their own, so they offer the Add commands of
the Define menu, and a pattern also shows its loads in the viewport.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from PySide6.QtCore import QObject, QPoint
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu

from opensees_studio.views.controllers.shell import Shell
from opensees_studio.views.i18n import tr

#: The Define commands a time series or a load pattern row offers, by category.
ADD_COMMANDS = {
    "Time Series": (
        "define.linear_ts",
        "define.path_ts",
        "define.function_ts",
        "define.constant_ts",
    ),
    "Patterns": (
        "define.plain_pattern",
        "define.uniform_excitation",
        "define.multi_support",
    ),
}


class ExplorerController(QObject):
    """What a right-click or a double-click on a Model Explorer row does.

    ``edit`` maps a category (``"Materials"``, ``"Sections"``, ``"Analyses"``) to
    the hook that opens its dialog on an id (None: on nothing in particular);
    ``action`` is the window's ``action(id)``, ``apply_view`` the Visibility
    controller's ``apply`` (it keeps the View ticks truthful).
    """

    def __init__(
        self,
        shell: Shell,
        *,
        edit: dict[str, Callable[[int | None], None]],
        action: Callable[[str], QAction],
        apply_view: Callable[..., None],
    ) -> None:
        super().__init__(shell.window)
        self._shell = shell
        self._vm = shell.vm
        self._edit = edit
        self._action = action
        self._apply_view = apply_view

    # ── the menu ─────────────────────────────────────────────────────
    def open_menu(self, kind: str, ids: tuple[int, ...] | None, pos: QPoint) -> None:
        """Show the menu of ``ids`` of ``kind`` (None: the whole category) at ``pos``."""
        menu = self.menu(kind, ids)
        if not menu.isEmpty():
            menu.exec(pos)

    def menu(self, kind: str, ids: tuple[int, ...] | None) -> QMenu:
        """The menu a right-click on those rows shows (built, not shown: tests read it)."""
        menu = QMenu(self._shell.window)
        if self._vm.project is None:
            return menu
        if kind in ("Nodes", "Elements"):
            nodes, elements = self._targets(kind, ids)
            for text, slot in (
                ("Select", self.select),
                ("Deselect", self.deselect),
                ("Isolate", self.isolate),
                ("Hide", self.hide),
                ("Show", self.show),
            ):
                act = menu.addAction(tr(text))
                act.triggered.connect(lambda _=False, s=slot: s(nodes, elements))
            return menu
        if kind in self._edit:
            hook = self._edit[kind]
            if ids:
                edit = menu.addAction(tr("Edit…"))
                edit.triggered.connect(lambda _=False: hook(ids[0]))
            else:
                define = menu.addAction(tr("Define…"))
                define.triggered.connect(lambda _=False: hook(None))
            return menu
        if kind == "Patterns" and ids:
            show = menu.addAction(tr("Show Loads"))
            show.triggered.connect(lambda _=False: self.show_pattern_loads(ids[0]))
            menu.addSeparator()
        for action_id in ADD_COMMANDS.get(kind, ()):
            action = self._action(action_id)
            if action.isEnabled():
                menu.addAction(action)
        return menu

    def edit(self, kind: str, entity_id: int | None) -> None:
        """A double-click on a row that is not drawn: open what edits it."""
        hook = self._edit.get(kind)
        if hook is not None:
            hook(entity_id)
        elif kind == "Patterns" and entity_id is not None:
            self.show_pattern_loads(entity_id)

    def _targets(self, kind: str, ids: tuple[int, ...] | None) -> tuple[set[int], set[int]]:
        """``(nodes, elements)`` the rows stand for; None is every one of the category."""
        project = self._vm.project
        if project is None:
            return set(), set()
        if kind == "Nodes":
            return (set(ids) if ids is not None else {n.id for n in project.nodes}), set()
        return set(), (set(ids) if ids is not None else {e.id for e in project.elements})

    # ── what the geometric rows do ───────────────────────────────────
    def select(self, nodes: Iterable[int], elements: Iterable[int]) -> None:
        """Add them to the viewport's selection."""
        selection = self._shell.canvas().selection
        selection.set_selection(
            set(selection.nodes) | set(nodes), set(selection.elements) | set(elements)
        )

    def deselect(self, nodes: Iterable[int], elements: Iterable[int]) -> None:
        """Take them out of the viewport's selection."""
        selection = self._shell.canvas().selection
        selection.set_selection(
            set(selection.nodes) - set(nodes), set(selection.elements) - set(elements)
        )

    def isolate(self, nodes: Iterable[int], elements: Iterable[int]) -> None:
        """Show only them in this viewport (and the joints of the elements)."""
        project = self._vm.project
        if project is None:
            return
        keep_elements = set(elements)
        keep_nodes = set(nodes)
        for element in project.elements:
            if element.id in keep_elements:
                keep_nodes.update(element.nodes)
        self._shell.canvas().set_hidden(
            nodes={n.id for n in project.nodes} - keep_nodes,
            elements={e.id for e in project.elements} - keep_elements,
        )
        self._shell.refresh_actions()

    def hide(self, nodes: Iterable[int], elements: Iterable[int]) -> None:
        """Hide them in this viewport; the project keeps them."""
        hidden_nodes, hidden_elements = self._shell.canvas().hidden
        self._shell.canvas().set_hidden(
            nodes=set(hidden_nodes) | set(nodes), elements=set(hidden_elements) | set(elements)
        )
        self._shell.refresh_actions()

    def show(self, nodes: Iterable[int], elements: Iterable[int]) -> None:
        """Draw them again in this viewport, with the joints of the elements."""
        project = self._vm.project
        if project is None:
            return
        shown_nodes = set(nodes)
        shown_elements = set(elements)
        for element in project.elements:
            if element.id in shown_elements:
                shown_nodes.update(element.nodes)
        hidden_nodes, hidden_elements = self._shell.canvas().hidden
        self._shell.canvas().set_hidden(
            nodes=set(hidden_nodes) - shown_nodes, elements=set(hidden_elements) - shown_elements
        )
        self._shell.refresh_actions()

    def show_pattern_loads(self, pattern_id: int) -> None:
        """Draw the loads of one pattern only (Display → Show Load Assigns)."""
        self._apply_view(show_loads=True, load_pattern_id=pattern_id)
