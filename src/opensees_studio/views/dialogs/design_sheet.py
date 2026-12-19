"""One member's design calculation on US Letter pages: preview, print, PDF and JPG.

Opened by right-clicking a frame member while the steel or concrete ratios are
on the model. The page is :func:`services.calc_memory.member_sheet`, the member's
sheet of the calculation memory; the preview paints it with the same writer as
the PDF (:mod:`views.report_pdf`), so what is on screen is what is printed.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtPrintSupport import QPrintDialog, QPrinter, QPrintPreviewWidget
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.services.report_i18n import translate as report_translate
from opensees_studio.services.report_layout import RunningText
from opensees_studio.views.i18n import tr
from opensees_studio.views.report_pdf import LETTER, page_images, print_page, write_pdf

#: The sheet of one member in a language ("en" or "es").
SheetBuilder = Callable[[str], str]


class DesignSheetWindow(QDialog):
    """Non-modal preview of one member's design calculation."""

    def __init__(
        self,
        element_id: int,
        build: SheetBuilder,
        *,
        language: str = "en",
        label: str = "",
        project_name: str = "",
        stem: str = "model",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.element_id = element_id
        #: How the member is named (``B12``); its id when not given.
        self.label = label or str(element_id)
        self._build = build
        self._project_name = project_name
        self._stem = stem
        self.setWindowTitle(f"{tr('Design calculation')} - {self.label}")
        self.setProperty(TOPIC_PROPERTY, "design.steel_ratios")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.resize(820, 960)

        self._language = QComboBox()
        self._language.addItem("English", "en")
        self._language.addItem("Español", "es")
        self._language.setCurrentIndex(1 if language == "es" else 0)
        self._printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        self.preview = QPrintPreviewWidget(self._printer, self)
        self.preview.paintRequested.connect(self._paint)
        self.preview.setZoomMode(QPrintPreviewWidget.ZoomMode.FitToWidth)

        print_button = QPushButton(tr("Print…"))
        print_button.clicked.connect(self.print_sheet)
        pdf_button = QPushButton(tr("Export PDF…"))
        pdf_button.clicked.connect(self._ask_pdf)
        jpg_button = QPushButton(tr("Export JPG…"))
        jpg_button.clicked.connect(self._ask_jpg)
        close_button = QPushButton(tr("Close"))
        close_button.clicked.connect(self.close)

        bar = QHBoxLayout()
        bar.addWidget(QLabel(tr("Language:")))
        bar.addWidget(self._language)
        bar.addStretch(1)
        for button in (print_button, pdf_button, jpg_button, close_button):
            bar.addWidget(button)
        layout = QVBoxLayout(self)
        layout.addLayout(bar)
        layout.addWidget(self.preview, 1)
        self.page = self._build(self.language())
        self._language.currentIndexChanged.connect(self._rebuild)

    # ── content ──────────────────────────────────────────────────────
    def language(self) -> str:
        return str(self._language.currentData())

    def set_builder(self, build: SheetBuilder) -> None:
        """New results for the same member: rebuild the page and repaint."""
        self._build = build
        self._rebuild()

    def _rebuild(self) -> None:
        self.page = self._build(self.language())
        self.preview.updatePreview()

    def _running(self) -> RunningText:
        return RunningText(
            header_left=self._project_name,
            header_right=self.label,
            footer_left="OpenSees Studio",
            skip_first_page=False,
            page_format=report_translate("Page {page} of {pages}", self.language()),
        )

    def _paint(self, printer: QPrinter) -> None:
        print_page(self.page, printer, running=self._running(), page_size=LETTER)

    # ── output ───────────────────────────────────────────────────────
    def print_sheet(self) -> None:
        dialog = QPrintDialog(self._printer, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._paint(self._printer)

    def _default_name(self, suffix: str) -> str:
        return f"{self._stem}-{self.label}{suffix}"

    def _ask_pdf(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Export PDF"), self._default_name(".pdf"), "PDF (*.pdf)"
        )
        if path:
            self.export_pdf(path)

    def _ask_jpg(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Export JPG"), self._default_name(".jpg"), "JPEG (*.jpg *.jpeg)"
        )
        if path:
            self.export_jpg(path)

    def export_pdf(self, path: str | Path) -> Path | None:
        try:
            return write_pdf(self.page, path, running=self._running(), page_size=LETTER)
        except OSError as exc:
            QMessageBox.critical(self, tr("Export PDF"), str(exc))
            return None

    def export_jpg(self, path: str | Path, *, dpi: int = 150) -> list[Path]:
        """One JPG per Letter page: ``name.jpg``, then ``name-2.jpg``, ``name-3.jpg``…"""
        target = Path(path)
        if target.suffix.lower() not in (".jpg", ".jpeg"):
            target = target.with_suffix(".jpg")
        written: list[Path] = []
        images = page_images(self.page, running=self._running(), page_size=LETTER, dpi=dpi)
        for index, image in enumerate(images):
            out = target if index == 0 else target.with_name(f"{target.stem}-{index + 1}.jpg")
            if not image.save(str(out), "JPG", 92):  # type: ignore[call-overload]
                QMessageBox.critical(self, tr("Export JPG"), f"Could not write {out}.")
                return written
            written.append(out)
        return written
