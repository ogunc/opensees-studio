"""The Model Explorer: what the project holds, by category, and a way to select it.

A tree with one branch per kind of object (nodes, elements, materials,
sections, time series, patterns, analyses), each with its count and one row
per object. Joints and elements are listed by their label (``core.labels``:
``N1``, ``B12``, ``S40``, or the name the user gave them). Picking node and
element rows selects them in the viewport: Ctrl+click and Shift+click build a
multi-row selection, so a command that needs several joints (Zero-Length
Section needs exactly two) can be driven from the tree alone.

A right-click asks for the row's menu (:attr:`menu_requested`) and a
double-click for its editor (:attr:`edit_requested`); what they offer is
``views.controllers.explorer.ExplorerController``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QStyle, QTreeWidget, QTreeWidgetItem, QWidget

from opensees_studio.core import Project
from opensees_studio.core.labels import element_label, node_label
from opensees_studio.views.i18n import tr

#: The branches, in order. The English name is the key the selection
#: dispatches on; only the text on screen is translated.
CATEGORIES = (
    "Nodes",
    "Elements",
    "Materials",
    "Sections",
    "Time Series",
    "Patterns",
    "Analyses",
)


#: The categories whose rows are drawn in the viewport (select, hide, isolate).
GEOMETRIC = ("Nodes", "Elements")


def _typed_label(item: Any) -> str:
    return f"#{item.id}  [{item.type}]  {item.name or ''}".strip()


def _id_suffix(item: Any) -> str:
    """``  #7`` after a label the user named, so the id stays in sight."""
    return f"  #{item.id}" if str(item.name or "").strip() else ""


def _node_label(node: Any) -> str:
    return f"{node_label(node)}{_id_suffix(node)}"


def _element_label(element: Any) -> str:
    return f"{element_label(element)}  [{element.type}]{_id_suffix(element)}"


class ModelExplorer(QTreeWidget):
    """The project as a tree; :attr:`picked` carries the node and element ids selected in it."""

    #: ``(node_ids, element_ids)``, two sets, when the picked rows hold at least one of them.
    picked = Signal(object, object)
    #: ``(category, ids, global position)`` on a right-click: ``ids`` is a tuple of
    #: the picked rows of that category, or None on the category itself (all of it).
    menu_requested = Signal(str, object, QPoint)
    #: ``(category, id)`` on a double-click: open what edits it (id None: define one).
    edit_requested = Signal(str, object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setHeaderLabel("Model")
        self.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        self.itemSelectionChanged.connect(self._on_selection_changed)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_context_menu)
        self.itemDoubleClicked.connect(self._on_double_clicked)
        #: The top-level item of each category, filled by :meth:`refresh`.
        self.categories: dict[str, QTreeWidgetItem] = {}
        #: What each solved case warns about, by case id (:meth:`set_case_notes`).
        self._case_notes: dict[int, list[str]] = {}
        for label in CATEGORIES:
            category = QTreeWidgetItem([label])
            category.setData(0, Qt.ItemDataRole.UserRole, (label, None))
            self.categories[label] = category
            self.addTopLevelItem(category)

    def refresh(self, project: Project | None) -> None:
        """Repopulate every category with its count and its objects."""
        self.setHeaderLabel(tr("Model"))
        if project is None:
            for kind, category in self.categories.items():
                category.takeChildren()
                category.setText(0, f"{tr(kind)} (0)")
            return
        self._fill("Nodes", project.nodes, _node_label)
        self._fill("Elements", project.elements, _element_label)
        self._fill("Materials", project.materials, _typed_label)
        self._fill("Sections", project.sections, _typed_label)
        self._fill("Time Series", project.time_series, _typed_label)
        self._fill("Patterns", project.load_patterns, _typed_label)
        self._fill("Analyses", project.analyses, _typed_label)

    def _fill(self, kind: str, items: Sequence[Any], label: Callable[[Any], str]) -> None:
        """Refill one category in place."""
        category = self.categories[kind]
        category.takeChildren()
        category.setText(0, f"{tr(kind)} ({len(items)})")
        for item in items:
            child = QTreeWidgetItem([label(item)])
            # Tagged with kind and id, which is what a picked row is read by.
            child.setData(0, Qt.ItemDataRole.UserRole, (kind, item.id))
            category.addChild(child)
        if kind == "Analyses":
            self._mark_cases()

    def set_case_notes(self, notes: dict[int, list[str]]) -> None:
        """Mark the analysis cases whose results warn (a step accepted out of balance,
        reactions damped on the committed stiffness): an icon and the text as tool tip."""
        self._case_notes = {cid: list(texts) for cid, texts in notes.items() if texts}
        self._mark_cases()

    def _mark_cases(self) -> None:
        category = self.categories["Analyses"]
        icon = self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxWarning)
        for i in range(category.childCount()):
            child = category.child(i)
            if child is None:
                continue
            _kind, case_id = child.data(0, Qt.ItemDataRole.UserRole)
            texts = self._case_notes.get(case_id)
            child.setIcon(0, icon if texts else QIcon())
            child.setToolTip(0, "\n\n".join(f"Warning: {text}" for text in texts or ()))

    def _on_selection_changed(self) -> None:
        """Tell the viewport about every picked node and element row, in one go."""
        node_ids: set[int] = set()
        element_ids: set[int] = set()
        for item in self.selectedItems():
            data = item.data(0, Qt.ItemDataRole.UserRole)
            if data is None:
                continue
            kind, entity_id = data
            if entity_id is None:
                continue
            if kind == "Nodes":
                node_ids.add(entity_id)
            elif kind == "Elements":
                element_ids.add(entity_id)
        if node_ids or element_ids:
            self.picked.emit(node_ids, element_ids)

    def target(self, item: QTreeWidgetItem) -> tuple[str, tuple[int, ...] | None] | None:
        """What a right-click on ``item`` acts on: its category and ids (None: the category).

        A row inside the selection takes every selected row of its category with it,
        so a Ctrl+click selection is hidden or isolated in one go.
        """
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data is None:
            return None
        kind, entity_id = data
        if entity_id is None:
            return kind, None
        if not item.isSelected():
            return kind, (entity_id,)
        ids = []
        for selected in self.selectedItems():
            row = selected.data(0, Qt.ItemDataRole.UserRole)
            if row is not None and row[0] == kind and row[1] is not None:
                ids.append(row[1])
        return kind, tuple(ids) or (entity_id,)

    def _on_context_menu(self, pos: QPoint) -> None:
        item = self.itemAt(pos)
        if item is None:
            return
        target = self.target(item)
        if target is not None:
            self.menu_requested.emit(target[0], target[1], self.viewport().mapToGlobal(pos))

    def _on_double_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data is None or data[0] in GEOMETRIC:
            return
        self.edit_requested.emit(data[0], data[1])
