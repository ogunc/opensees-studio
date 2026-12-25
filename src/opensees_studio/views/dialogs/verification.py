"""Help → Verify Calculations: run the Verification Manual here and save the certificate.

The window lists every case under its section, fills in while the child process
(:class:`~opensees_studio.viewmodels.verification_runner.VerificationRunner`)
solves them, and writes the PDF of
:func:`~opensees_studio.services.verification.record.certificate`.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QCloseEvent, QColor
from PySide6.QtWidgets import (
    QDialogButtonBox,
    QFileDialog,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opensees_studio import __version__
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.number_format import shown_number
from opensees_studio.services.report_layout import RunningText
from opensees_studio.services.verification import record as rec
from opensees_studio.services.verification.manual import SECTIONS
from opensees_studio.services.verification.spanish import named
from opensees_studio.viewmodels.verification_runner import VerificationRunner
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.screen_fit import FittedDialog, MessageArea
from opensees_studio.views.table_copy import set_copy_text

_GOOD, _BAD = QColor("#15803d"), QColor("#b91c1c")
_RESULT = 5


class VerificationDialog(FittedDialog):
    """The cases by section, their result here, and the certificate."""

    def __init__(self, parent: QWidget | None = None, *, log: Callable[[str], None]) -> None:
        super().__init__(parent)
        self._log = log
        self._language = current_language()
        self.setWindowTitle("Verify Calculations")
        self.setProperty(TOPIC_PROPERTY, "help.verify_calculations")
        self.runner = VerificationRunner(self)
        self.runner.started.connect(self._on_started)
        self.runner.caseFinished.connect(self._on_case)
        self.runner.finished.connect(self._on_finished)

        layout = QVBoxLayout(self)
        intro = QLabel(
            "Solves the cases of the Verification Manual on this computer and compares each "
            "result with a closed-form, published or independently computed solution. Your "
            "project is not touched."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(
            ["Case", "Computed", "Reference", "Largest error", "Tolerance", "Result"]
        )
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, _RESULT + 1):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.tree)
        self._sections: dict[str, QTreeWidgetItem] = {}
        self._cases: dict[str, QTreeWidgetItem] = {}
        self._fill()
        self.progress = QProgressBar()
        self.progress.setRange(0, len(self._cases))
        layout.addWidget(self.progress)
        self.message = MessageArea()
        layout.addWidget(self.message)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.run_button = QPushButton("Verify")
        self.run_button.setDefault(True)
        self.run_button.clicked.connect(self._on_run)
        self.save_button = QPushButton("Save Certificate…")
        self.save_button.setEnabled(False)
        self.save_button.clicked.connect(self._on_save)
        buttons.addButton(self.run_button, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(self.save_button, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)
        self.resize(900, 640)

    # ── the list ─────────────────────────────────────────────────────
    def _fill(self) -> None:
        """Every case without a result, under its section."""
        self.tree.clear()
        self._sections.clear()
        self._cases.clear()
        for section in SECTIONS:
            if not section.cases:
                continue
            area, title = (named(t, self._language) for t in (section.area, section.title))
            top = QTreeWidgetItem(self.tree, [f"{area}: {title}"])
            font = top.font(0)
            font.setBold(True)
            top.setFont(0, font)
            top.setExpanded(True)
            for case in section.cases:
                text = f"{case.key} · {named(case.title, self._language)}"
                self._cases[case.key] = QTreeWidgetItem(top, [text])
                self._sections[case.key] = top

    @staticmethod
    def _mark(item: QTreeWidgetItem, passed: bool, text: str) -> None:
        item.setText(_RESULT, text)
        item.setForeground(_RESULT, QBrush(_GOOD if passed else _BAD))

    @staticmethod
    def _align(item: QTreeWidgetItem) -> None:
        for column in range(1, _RESULT):
            item.setTextAlignment(
                column, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )

    def _verdict(self, passed: bool) -> str:
        return rec.label("pass" if passed else "fail", self._language)

    # ── the run ──────────────────────────────────────────────────────
    def _on_run(self) -> None:
        if self.runner.is_running:
            self.run_button.setEnabled(False)
            self.runner.cancel()
            return
        self._fill()
        self.progress.setValue(0)
        self.message.clear_message()
        self.save_button.setEnabled(False)
        self.run_button.setText(tr("Stop"))
        self.runner.run()

    def _on_started(self, record: rec.VerificationRecord) -> None:
        self.progress.setMaximum(record.total)

    def _on_case(self, case: rec.CaseRecord) -> None:
        self.progress.setValue(self.progress.value() + 1)
        item = self._cases.get(case.key)
        if item is None:
            return
        worst = case.worst
        if worst is not None:
            item.setText(3, rec.error_text(worst))
            item.setText(4, rec.tolerance_text(worst))
        self._align(item)
        self._mark(item, case.passed, self._verdict(case.passed))
        if case.error:
            QTreeWidgetItem(item, [case.error])
        for check in case.checks:
            name = named(check.quantity, self._language)
            row = QTreeWidgetItem(
                item,
                [
                    name if check.unit == "-" else f"{name} [{check.unit}]",
                    rec.value_text(check.computed, check),
                    shown_number(check.reference),
                    rec.error_text(check),
                    rec.tolerance_text(check),
                ],
            )
            set_copy_text(row, shown_number(check.reference), 2)
            self._align(row)
            self._mark(row, check.passed, self._verdict(check.passed))
        if not case.passed:
            item.setExpanded(True)
        self._count(self._sections[case.key])

    def _count(self, section: QTreeWidgetItem) -> None:
        """``3 / 4`` beside a section: how many of its cases pass."""
        results = [
            item.text(_RESULT)
            for key, item in self._cases.items()
            if self._sections[key] is section
        ]
        passed = results.count(self._verdict(True))
        failed = results.count(self._verdict(False))
        self._mark(section, not failed, f"{passed} / {len(results)}")

    def _on_finished(self, record: rec.VerificationRecord | None, error: str) -> None:
        self.run_button.setText(tr("Verify"))
        self.run_button.setEnabled(True)
        if record is None:
            self.message.show_message(error or tr("The verification was stopped."), "error")
            return
        self.save_button.setEnabled(bool(record.cases))
        counted = tr("{passed} of {total} cases pass.").format(
            passed=record.passed, total=record.total
        )
        if record.ok:
            self.message.show_message(counted, "info")
        else:
            why = "" if record.complete else error or tr("The verification was stopped.")
            self.message.show_message(f"{counted} {why}".strip(), "error" if why else "warning")
        self._log(f"Verification: {record.passed} of {record.total} cases pass.")

    # ── the certificate ──────────────────────────────────────────────
    def _on_save(self) -> None:
        record = self.runner.record
        if record is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("Save the verification certificate"),
            f"opensees-studio-{__version__}-verification.pdf",
            "PDF (*.pdf)",
        )
        if not path:
            return
        if Path(path).suffix.lower() != ".pdf":
            path += ".pdf"
        try:
            write_certificate(record, path, self._language)
        except OSError as exc:
            self.message.show_message(str(exc), "error")
            return
        self.message.show_message(tr("Certificate saved: {path}").format(path=path), "info")
        self._log(f"Verification certificate written: {path}.")

    def closeEvent(self, event: QCloseEvent) -> None:
        self.runner.cancel()
        super().closeEvent(event)


def write_certificate(record: rec.VerificationRecord, path: str | Path, language: str) -> Path:
    """The certificate as a PDF, with the version and the date on every page."""
    from opensees_studio.views.report_pdf import write_pdf

    running = RunningText(
        header_left=rec.label("title", language),
        header_right=f"OpenSees Studio {record.version}",
        footer_left=record.date.strftime("%Y-%m-%d %H:%M"),
        skip_first_page=False,
        page_format=rec.label("page_format", language),
    )
    return write_pdf(rec.certificate(record, language), path, running=running)
