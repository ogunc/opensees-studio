"""The seismic storey checks as a widget: one sub-tab per table and "Apply scale factors".

Shown by the Results panel (its Seismic checks tab) and by Design → Storey
Seismic Checks. The tables come from :mod:`services.storey_checks`, in the
interface's language (:func:`services.report_storey_checks.translated_table`).
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.analysis import ScaleKey
from opensees_studio.core.number_format import format_number
from opensees_studio.services.report_storey_checks import translated_table
from opensees_studio.services.result_tables import ResultTable
from opensees_studio.views.i18n import current_language, tr


class StoreyChecksView(QWidget):
    """The storey check tables, with a button that writes the needed scale factors.

    ``table_view`` builds the view of one table (the Results panel's own, so
    its Decimals setting reaches it). ``updates`` maps a spectral case id to
    the factor it needs; ``apply`` writes them, or is None where they cannot be
    written.
    """

    def __init__(
        self,
        tables: list[ResultTable],
        table_view: Callable[[ResultTable], QTableView],
        updates: dict[ScaleKey, float],
        apply: Callable[[dict[ScaleKey, float]], None] | None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.updates = dict(updates)
        self._apply = apply
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        self.summary = QLabel(self._summary_text())
        self.summary.setWordWrap(True)
        bar.addWidget(self.summary, 1)
        self.apply_button = QPushButton(tr("Apply scale factors"))
        self.apply_button.setToolTip(
            tr("Write the needed scale factor into each response spectrum case (one undo step).")
        )
        self.apply_button.setEnabled(bool(self.updates) and apply is not None)
        self.apply_button.clicked.connect(self._on_apply)
        bar.addWidget(self.apply_button)
        layout.addLayout(bar)
        self.tabs = QTabWidget()
        language = current_language()
        for table in tables:
            shown = translated_table(table, language)
            page = QWidget()
            column = QVBoxLayout(page)
            column.setContentsMargins(0, 0, 0, 0)
            column.addWidget(QLabel(f"<b>{shown.title}</b>"))
            column.addWidget(table_view(shown), 1)
            for note in shown.notes:
                label = QLabel(note)
                label.setWordWrap(True)
                column.addWidget(label)
            self.tabs.addTab(page, _tab_name(table))
        layout.addWidget(self.tabs, 1)

    def _summary_text(self) -> str:
        if not self.updates:
            return tr("The spectral cases carry the scale factor they need.")
        return tr("{n} spectral case(s) need another scale factor: {factors}.").format(
            n=len(self.updates),
            factors=", ".join(format_number(v) for v in self.updates.values()),
        )

    def current_view(self) -> QTableView | None:
        page = self.tabs.currentWidget()
        return page.findChild(QTableView) if page is not None else None

    def _on_apply(self) -> None:
        if self._apply is not None and self.updates:
            self._apply(dict(self.updates))
            self.apply_button.setEnabled(False)


def _tab_name(table: ResultTable) -> str:
    if table.title == "Spectrum scaling":
        return tr("Scaling")
    axis = table.title.split(" ")[2] if table.title.startswith("Storey checks ") else "?"
    return axis


__all__ = ["StoreyChecksView"]
