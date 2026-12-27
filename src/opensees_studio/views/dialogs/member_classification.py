"""Design → Member Classification: physical members, their role and unbraced lengths.

Lists every physical member the steel check sees (a chain of collinear elements
of one section, :mod:`core.design.members`): its elements, its role, its length
and the unbraced lengths Lx, Ly and Lb the Steel Frame Check uses: those the
bracing points give, or the ones entered for the member (by a wizard or in the
Steel Frame Check), which are marked with an asterisk. The role can be set by
hand; the lengths are entered as overrides in the Steel Frame Check, and
**Lengths back to automatic** removes them from the selected members.

Nothing runs here and nothing changes until OK: the window stores the roles and
the lengths with one undoable command.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QLabel,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.design.members import ROLE_LABELS
from opensees_studio.core.design.settings import DesignSettings, SteelMemberDesign
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.units import labels_for
from opensees_studio.services.steel_design import MemberLengths, member_lengths
from opensees_studio.views.dialogs.design_basis import _ok_cancel
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import enable_full_copy, rounded, table_item

_COLUMNS = ["Member", "Elements", "Role", "Length", "Lx", "Ly", "Lb"]
_OVERRIDES = ("length_major", "length_minor", "length_ltb")


class MemberClassificationDialog(FittedDialog):
    """One row per physical member: role (editable) and automatic unbraced lengths."""

    def __init__(self, project: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._project = project
        self._base = project.design or DesignSettings()
        self.setWindowTitle("Member Classification")
        self.setProperty(TOPIC_PROPERTY, "design.member_classification")
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Collinear elements of one section form one member. Lx and Ly run between the "
            "joints that hold the member along each axis (a member framing in, a support, "
            "a diaphragm, a slab); Lb is the minor-axis one. A value marked * was entered "
            "for the member (by a wizard or in the Steel Frame Check) and is the one the "
            "check uses. The largest value over the member's elements is shown. Change the "
            "role where the direction misleads; enter other lengths as overrides in the "
            "Steel Frame Check."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self._entered = {m.element_id: m for m in self._base.members}
        rows: dict[int, list[MemberLengths]] = {}
        for item in member_lengths(project, self._base):
            rows.setdefault(item.member_id, []).append(item)
        self._members = rows
        unit = labels_for(project.meta.units).length
        self._table = QTableWidget(len(rows), len(_COLUMNS))
        self._table.setHorizontalHeaderLabels(
            [c if c in ("Member", "Elements", "Role") else f"{c} [{unit}]" for c in _COLUMNS]
        )
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._row_of: dict[int, int] = {}
        self._roles: dict[int, QComboBox] = {}
        for row, (member_id, items) in enumerate(rows.items()):
            self._row_of[member_id] = row
            first = items[0]
            combo = QComboBox()
            auto = next((i.role for i in items if not i.role_from_user), first.role)
            combo.addItem(f"Auto ({ROLE_LABELS.get(auto, auto).lower()})", None)
            for key, label in ROLE_LABELS.items():
                combo.addItem(tr(label), key)
            if any(i.role_from_user for i in items):
                combo.setCurrentIndex(combo.findData(first.role))
            self._roles[member_id] = combo
            values = [
                str(member_id),
                " ".join(str(e) for e in first.element_ids),
                None,
                rounded("{}", first.length),
                *(self._length_text(items, k) for k in range(3)),
            ]
            for col, text in enumerate(values):
                if text is None:
                    self._table.setCellWidget(row, col, combo)
                else:
                    self._table.setItem(row, col, table_item(text))
        self._table.resizeColumnsToContents()
        enable_full_copy(self._table)
        layout.addWidget(self._table)
        self._automatic = QPushButton("Lengths back to automatic")
        self._automatic.setToolTip(
            "Removes the Lx, Ly and Lb entered for the selected members (by a wizard or in "
            "the Steel Frame Check): the check then takes them from the bracing points."
        )
        self._automatic.setEnabled(False)
        self._automatic.clicked.connect(lambda: self.reset_lengths(self._selected_members()))
        self._table.itemSelectionChanged.connect(
            lambda: self._automatic.setEnabled(bool(self._selected_members()))
        )
        layout.addWidget(self._automatic)
        layout.addWidget(_ok_cancel(self))

    def _selected_members(self) -> list[int]:
        rows = {index.row() for index in self._table.selectionModel().selectedRows()}
        return [member_id for member_id, row in self._row_of.items() if row in rows]

    def reset_lengths(self, member_ids: list[int]) -> None:
        """Drop the lengths entered for ``member_ids``: back to the bracing points."""
        cleared = dict.fromkeys(_OVERRIDES)
        for member_id in member_ids:
            items = self._members[member_id]
            for item in items:
                entry = self._entered.get(item.element_id)
                if entry is not None:
                    self._entered[item.element_id] = entry.model_copy(update=cleared)
            row = self._row_of[member_id]
            for k in range(3):
                self._table.setItem(row, 4 + k, table_item(self._length_text(items, k)))

    def _length_text(self, items: list[MemberLengths], k: int) -> str:
        """The largest length about axis ``k`` the check uses, with ``*`` when entered."""
        name = _OVERRIDES[k]
        used = []
        entered = False
        for item in items:
            entry = self._entered.get(item.element_id)
            value = getattr(entry, name) if entry is not None else None
            entered = entered or value is not None
            used.append(value if value is not None else item.unbraced[k])
        return rounded("{}{}", max(used), " *" if entered else "")

    def member_count(self) -> int:
        return len(self._members)

    def set_role(self, member_id: int, role: str | None) -> None:
        combo = self._roles[member_id]
        combo.setCurrentIndex(combo.findData(role))

    def settings(self) -> DesignSettings:
        """The design settings with the chosen roles on every element of each member,
        and without the lengths put back to automatic."""
        by_element = dict(self._entered)
        for member_id, combo in self._roles.items():
            role = combo.currentData()
            for element_id in self._members[member_id][0].element_ids:
                current = by_element.get(element_id, SteelMemberDesign(element_id=element_id))
                by_element[element_id] = current.model_copy(update={"role": role})
        members = [
            m
            for _, m in sorted(by_element.items())
            if m != SteelMemberDesign(element_id=m.element_id)
        ]
        return self._base.model_copy(update={"members": members})
