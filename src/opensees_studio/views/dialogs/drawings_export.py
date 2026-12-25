"""File → Export → Drawings: which sheets, their language and size, PDF and the folder."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.services.drawings.sheets import AUTO, SIZES, pdf_available
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.screen_fit import FittedDialog


class DrawingsExportDialog(FittedDialog):
    """Chooses the sheets (NCS numbers), their language, the ISO size, PDF and the folder.

    ``sheets`` gives, for a language, the (number, title) pairs of the model
    (:func:`services.drawings.sheets.available_sheets`). The dialog opens in the
    language of the interface.
    """

    def __init__(
        self,
        sheets: Callable[[str], list[tuple[str, str]]],
        folder: Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Export Drawings"))
        self.setProperty(TOPIC_PROPERTY, "file.export_drawings")
        layout = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Each sheet is written as <sheet>.dxf (AutoCAD 2013) and <sheet>.pdf, with "
                "the title block filled from File → Project Information. What the model "
                "does not give reads TO BE DEFINED and is listed at the end."
            )
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self._titles = sheets
        self._language = QComboBox()
        self._language.addItem("English", "en")
        self._language.addItem("Español", "es")
        self._language.setCurrentIndex(1 if current_language() == "es" else 0)
        self._sheets = QListWidget()
        for sheet, title in sheets(self.language()):
            item = QListWidgetItem(f"{sheet}  {title}")
            item.setData(Qt.ItemDataRole.UserRole, sheet)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self._sheets.addItem(item)
        self._sheets.setMinimumHeight(120)
        layout.addWidget(self._sheets)
        form = QFormLayout()
        form.addRow(tr("Language:"), self._language)
        self._language.currentIndexChanged.connect(self._retitle)
        self._size = QComboBox()
        # Automatic: each sheet on the smallest of A3, A2 and A1 it fits on.
        self._size.addItem(tr("Automatic"), AUTO)
        for size in SIZES:
            self._size.addItem(size, size)
        form.addRow(tr("Sheet size:"), self._size)
        self._pdf = QCheckBox(tr("Also PDF"))
        available = pdf_available()
        self._pdf.setChecked(available)
        self._pdf.setEnabled(available)
        if not available:
            self._pdf.setToolTip(tr("PDF not written: PyMuPDF is not installed."))
        form.addRow("", self._pdf)
        row = QHBoxLayout()
        self._folder = QLineEdit(str(folder) if folder is not None else "")
        browse = QPushButton(tr("Browse…"))
        browse.clicked.connect(self._browse)
        row.addWidget(self._folder, 1)
        row.addWidget(browse)
        form.addRow(tr("Folder:"), row)
        layout.addLayout(form)
        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        layout.addWidget(self._buttons)
        self._folder.textChanged.connect(self._refresh)
        self._sheets.itemChanged.connect(self._refresh)
        self._refresh()

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("Folder:"), self._folder.text())
        if folder:
            self._folder.setText(folder)

    def _retitle(self) -> None:
        """The titles of the sheets in the language picked; the ticks stay."""
        titles = dict(self._titles(self.language()))
        for k in range(self._sheets.count()):
            item = self._sheets.item(k)
            sheet = str(item.data(Qt.ItemDataRole.UserRole))
            item.setText(f"{sheet}  {titles[sheet]}")

    def _refresh(self) -> None:
        ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setEnabled(bool(self._folder.text().strip()) and bool(self.sheets()))

    def sheets(self) -> list[str]:
        out = []
        for k in range(self._sheets.count()):
            item = self._sheets.item(k)
            if item.checkState() == Qt.CheckState.Checked:
                out.append(str(item.data(Qt.ItemDataRole.UserRole)))
        return out

    def language(self) -> str:
        return str(self._language.currentData())

    def sheet_size(self) -> str:
        return str(self._size.currentData())

    def pdf(self) -> bool:
        return self._pdf.isChecked()

    def folder(self) -> Path:
        return Path(self._folder.text().strip())


__all__ = ["DrawingsExportDialog"]
