"""File → Project Information: the cover of the calculation report and the title block of
the drawings."""

from __future__ import annotations

import datetime as _dt

from PySide6.QtWidgets import (
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.project import DesignBasis, ProjectMeta, Revision
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import table_item


class ProjectInfoDialog(FittedDialog):
    """Edits the project, author, company, date and revision table."""

    def __init__(self, meta: ProjectMeta, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._meta = meta
        self.setWindowTitle("Project Information")
        self.setProperty(TOPIC_PROPERTY, "file.project_info")
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "These values are the cover of the calculation report and the title "
                "block of the drawings: project, author, company, date and the revision "
                "history."
            )
        )
        form = QFormLayout()
        self._name = QLineEdit(meta.name)
        form.addRow("Project:", self._name)
        self._author = QLineEdit(meta.author)
        form.addRow("Author:", self._author)
        self._company = QLineEdit(meta.company)
        form.addRow("Company:", self._company)
        self._client = QLineEdit(meta.client)
        form.addRow("Client:", self._client)
        self._location = QLineEdit(meta.location)
        form.addRow("Location:", self._location)
        self._checked_by = QLineEdit(meta.checked_by)
        form.addRow("Checked by:", self._checked_by)
        self._shown_date = meta.date or _dt.date.today().isoformat()
        self._date = QLineEdit(self._shown_date)
        self._date.setPlaceholderText("YYYY-MM-DD")
        form.addRow("Date:", self._date)
        self._description = QPlainTextEdit(meta.description)
        self._description.setFixedHeight(60)
        form.addRow("Description:", self._description)
        layout.addLayout(form)

        layout.addWidget(QLabel("Design basis (general notes of the drawings):"))
        basis = meta.design_basis
        basis_form = QFormLayout()
        self._basis: dict[str, QLineEdit] = {}
        for key, label in (
            ("seismic_code", "Seismic code:"),
            ("seismic_parameters", "Seismic parameters:"),
            ("wind_code", "Wind code:"),
            ("wind_parameters", "Wind speed and exposure:"),
            ("combinations", "Load combinations code:"),
            ("live_load", "Design live load:"),
        ):
            field = QLineEdit(getattr(basis, key))
            field.setPlaceholderText("TO BE DEFINED")
            basis_form.addRow(label, field)
            self._basis[key] = field
        layout.addLayout(basis_form)

        layout.addWidget(QLabel("Revisions:"))
        self._revisions = QTableWidget(0, 4)
        self._revisions.setHorizontalHeaderLabels(["Rev", "Date", "By", "Description"])
        self._revisions.horizontalHeader().setStretchLastSection(True)
        self._revisions.setMinimumHeight(110)
        layout.addWidget(self._revisions)
        row = QHBoxLayout()
        add = QPushButton("Add revision")
        add.clicked.connect(self._add_revision)
        remove = QPushButton("Remove selected")
        remove.clicked.connect(self._remove_revision)
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch(1)
        layout.addLayout(row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        for revision in meta.revisions:
            self._append(revision)

    def _append(self, revision: Revision | None = None) -> None:
        row = self._revisions.rowCount()
        self._revisions.insertRow(row)
        values = (
            revision.code if revision else "",
            revision.date if revision else "",
            revision.by if revision else "",
            revision.description if revision else "",
        )
        for column, value in enumerate(values):
            self._revisions.setItem(row, column, table_item(value))

    def _add_revision(self) -> None:
        self._append()

    def _remove_revision(self) -> None:
        row = self._revisions.currentRow()
        if row >= 0:
            self._revisions.removeRow(row)

    def _cell(self, row: int, column: int) -> str:
        item = self._revisions.item(row, column)
        return item.text().strip() if item is not None else ""

    def meta(self) -> ProjectMeta:
        """The metadata as the dialog shows it, with the units and the workspace untouched."""
        revisions = []
        for row in range(self._revisions.rowCount()):
            code = self._cell(row, 0)
            if not code:
                continue
            revisions.append(
                Revision(
                    code=code,
                    date=self._cell(row, 1),
                    by=self._cell(row, 2),
                    description=self._cell(row, 3),
                )
            )
        date = self._date.text().strip()
        if not self._meta.date and date == self._shown_date:
            date = ""  # today's date was only offered: the report still dates itself
        # A copy of the project's own metadata: what the dialog does not edit (the
        # units, the display units, the workspace) stays as it is.
        return self._meta.model_copy(
            update={
                "name": self._name.text().strip() or "Untitled",
                "description": self._description.toPlainText().strip(),
                "author": self._author.text().strip(),
                "company": self._company.text().strip(),
                "client": self._client.text().strip(),
                "location": self._location.text().strip(),
                "checked_by": self._checked_by.text().strip(),
                "date": date,
                "revisions": revisions,
                "design_basis": DesignBasis(
                    **{key: field.text().strip() for key, field in self._basis.items()}
                ),
            }
        )
