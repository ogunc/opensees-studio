"""Section Library — same shape as the Material Library."""

from __future__ import annotations

from pydantic import ValidationError
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.commands import (
    AddSectionsCommand,
    DeleteSectionsCommand,
    UpdateSectionCommand,
)
from opensees_studio.viewmodels import ProjectViewModel
from opensees_studio.views.dialogs.section_forms import (
    FORM_REGISTRY,
    SectionFormBase,
    form_for,
    make_form,
)
from opensees_studio.views.screen_fit import FittedDialog


class SectionLibraryDialog(FittedDialog):
    def __init__(self, vm: ProjectViewModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Section Library")
        self.resize(720, 480)
        self._vm = vm
        self._build_ui()
        self._refresh_list()
        self._vm.modelMutated.connect(self._refresh_list)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.addWidget(QLabel("<b>Sections</b> — every change is undoable from the main window."))

        body = QHBoxLayout()
        outer.addLayout(body, stretch=1)

        left = QVBoxLayout()
        self._list = QListWidget()
        self._list.currentRowChanged.connect(self._on_row_changed)
        self._list.itemDoubleClicked.connect(self._on_row_double_clicked)
        left.addWidget(self._list, stretch=1)

        btn_row = QHBoxLayout()
        self._add_btn = QPushButton("Add…")
        self._add_aisc_btn = QPushButton("Add from AISC…")
        self._add_cold_formed_btn = QPushButton("Add Cold-Formed (AISI)…")
        self._add_cold_formed_btn.clicked.connect(self._on_add_cold_formed)
        self._add_fiber_btn = QPushButton("New Fiber…")
        self._delete_btn = QPushButton("Delete")
        self._add_btn.clicked.connect(self._on_add)
        self._add_aisc_btn.clicked.connect(self._on_add_aisc)
        self._add_fiber_btn.clicked.connect(self._on_add_fiber)
        self._delete_btn.clicked.connect(self._on_delete)
        btn_row.addWidget(self._add_btn)
        btn_row.addWidget(self._add_aisc_btn)
        btn_row.addWidget(self._add_cold_formed_btn)
        btn_row.addWidget(self._add_fiber_btn)
        btn_row.addWidget(self._delete_btn)
        left.addLayout(btn_row)
        body.addLayout(left, stretch=1)

        right = QVBoxLayout()
        self._type_label = QLabel("(no section selected)")
        self._type_label.setStyleSheet("font-weight: bold;")
        right.addWidget(self._type_label)
        self._stack = QStackedWidget()
        right.addWidget(self._stack, stretch=1)
        self._apply_btn = QPushButton("Apply changes")
        self._apply_btn.clicked.connect(self._on_apply)
        right.addWidget(self._apply_btn, alignment=Qt.AlignmentFlag.AlignRight)
        body.addLayout(right, stretch=2)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        outer.addWidget(buttons)

    def _refresh_list(self) -> None:
        selected_id = None
        if self._list.currentItem() is not None:
            selected_id = self._list.currentItem().data(Qt.ItemDataRole.UserRole)
        self._list.clear()
        for s in self._vm.project.sections if self._vm.project else []:
            label = f"#{s.id}  {s.name or '(unnamed)'}  [{s.type}]"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, s.id)
            self._list.addItem(item)
        if selected_id is not None:
            self.select_by_id(selected_id)
        if self._list.currentRow() < 0 and self._list.count():
            self._list.setCurrentRow(0)
        if self._list.count() == 0:
            self._stack.setCurrentIndex(-1)
            self._type_label.setText("(no section selected)")

    def _selected_section(self):  # type: ignore[no-untyped-def]
        item = self._list.currentItem()
        if item is None or self._vm.project is None:
            return None
        sid = item.data(Qt.ItemDataRole.UserRole)
        return next((s for s in self._vm.project.sections if s.id == sid), None)

    def _on_row_double_clicked(self, _item) -> None:  # type: ignore[no-untyped-def]
        """Double-click a FiberSection row → open the visual editor.

        Other section types just keep the inline form on the right;
        double-click is a no-op for them.
        """
        from opensees_studio.core import FiberSection
        from opensees_studio.views.dialogs.section_editor import FiberSectionEditor

        sec = self._selected_section()
        if not isinstance(sec, FiberSection) or self._vm.project is None:
            return
        mat_ids = [m.id for m in self._vm.project.materials]
        dlg = FiberSectionEditor(mat_ids, existing=sec, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        updated = dlg.result_section().model_copy(update={"id": sec.id})
        self._vm.apply_command(UpdateSectionCommand(self._vm, updated))
        self.select_by_id(sec.id)

    def _on_row_changed(self, _row: int) -> None:
        section = self._selected_section()
        if section is None:
            return
        while self._stack.count():
            old = self._stack.widget(0)
            self._stack.removeWidget(old)
            old.deleteLater()
        form = form_for(section, self._vm.project)
        self._stack.addWidget(form)
        self._stack.setCurrentWidget(form)
        self._type_label.setText(form.type_label)

    def _on_apply(self) -> None:
        if self._stack.count() == 0 or self._vm.project is None:
            return
        form = self._stack.currentWidget()
        if not isinstance(form, SectionFormBase):
            return
        try:
            new_section = form.read()
            command = UpdateSectionCommand(self._vm, new_section)
            self._vm.apply_command(command)
        except (ValidationError, ValueError) as exc:
            QMessageBox.critical(self, "Validation error", str(exc))
            return
        report = getattr(command, "refresh_report", None)
        if report is not None and report.stale_counts:
            QMessageBox.information(
                self,
                "Subdivision count changed",
                "The section properties of the members already built from this template "
                "were refreshed, but their number of pieces was kept. The new count "
                "applies to members assigned or imported from now on.",
            )

    def _on_add(self) -> None:
        if self._vm.project is None:
            return
        # Only include types with a real editable form. Fiber /
        # Aggregator have visual editors behind dedicated buttons —
        # don't offer them in this picker.
        summary_kinds = {"FiberSection", "SectionAggregator"}
        kinds = [k for k in FORM_REGISTRY if k not in summary_kinds]
        kind, ok = QInputDialog.getItem(
            self,
            "Add section",
            "Type:",
            kinds,
            current=0,
            editable=False,
        )
        if not ok:
            return
        new_id = self._vm.project.next_section_id()
        form = make_form(FORM_REGISTRY[kind], self._vm.project)
        form._section_id = new_id
        try:
            new_section = form.read()
        except (ValidationError, ValueError) as exc:
            QMessageBox.critical(self, "Could not create section", str(exc))
            return
        self._vm.apply_command(AddSectionsCommand(self._vm, [new_section]))
        self.select_by_id(new_id)

    def _on_add_aisc(self) -> None:
        """Insert a section straight from the AISC v16 shape table."""
        if self._vm.project is None:
            return
        from opensees_studio.views.dialogs.aisc_library import AiscLibraryDialog

        units = self._vm.project.meta.units
        new_id = self._vm.project.next_section_id()
        dlg = AiscLibraryDialog(
            units=units,
            ndm=self._vm.project.ndm,
            materials=list(self._vm.project.materials),
            next_id=new_id,
            parent=self,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            section = dlg.result_section()
        except (ValueError, ValidationError) as exc:
            QMessageBox.critical(self, "Could not create section", str(exc))
            return
        self._vm.apply_command(AddSectionsCommand(self._vm, [section]))
        self.select_by_id(new_id)

    def _on_add_cold_formed(self) -> None:
        """Insert a cold-formed AISI profile (purlin, track, zee, hat, angle)."""
        if self._vm.project is None:
            return
        from opensees_studio.views.dialogs.cold_formed import ColdFormedDialog

        new_id = self._vm.project.next_section_id()
        dlg = ColdFormedDialog(self._vm.project, new_id, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            section = dlg.result_section()
        except (ValueError, ValidationError) as exc:
            QMessageBox.critical(self, "Could not create section", str(exc))
            return
        self._vm.apply_command(AddSectionsCommand(self._vm, [section]))
        self.select_by_id(new_id)

    def _on_add_fiber(self) -> None:
        """Open the visual fiber section editor."""
        if self._vm.project is None:
            return
        from opensees_studio.views.dialogs.section_editor import FiberSectionEditor

        mat_ids = [m.id for m in self._vm.project.materials]
        new_id = self._vm.project.next_section_id()
        dlg = FiberSectionEditor(mat_ids, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        sec = dlg.result_section().model_copy(update={"id": new_id})
        self._vm.apply_command(AddSectionsCommand(self._vm, [sec]))
        self.select_by_id(new_id)

    def select_by_id(self, target_id: int) -> None:
        """Show the row of ``target_id`` (the Model Explorer opens the dialog on it)."""
        for i in range(self._list.count()):
            if self._list.item(i).data(Qt.ItemDataRole.UserRole) == target_id:
                self._list.setCurrentRow(i)
                return

    def _on_delete(self) -> None:
        section = self._selected_section()
        if section is None:
            return
        reply = QMessageBox.question(
            self,
            "Delete section",
            f"Delete section #{section.id} ({section.type})?\n"
            "Frame elements that reference it will be invalid until reassigned.",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self._vm.apply_command(DeleteSectionsCommand(self._vm, {section.id}))
