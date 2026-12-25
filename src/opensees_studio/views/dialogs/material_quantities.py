"""Display → Material Quantities: steel, concrete, reinforcement and floor areas of the model."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtWidgets import (
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.services.result_tables import ResultTable
from opensees_studio.views.docks.results_panel import ResultTableModel
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog


class MaterialQuantitiesDialog(FittedDialog):
    """One tab per table of :func:`services.summary_tables.quantity_tables`.

    ``export`` is called by the Export button: the window's File → Export →
    Results Workbook, which writes these tables as well.
    """

    def __init__(
        self,
        tables: list[tuple[str, ResultTable]],
        export: Callable[[], Any] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Material Quantities"))
        self.setProperty(TOPIC_PROPERTY, "display.material_quantities")
        self.resize(900, 480)
        layout = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Lengths, areas, volumes and masses of the members and shells, in SI "
                "(m, m², m³, kg), by material and section."
            )
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.tabs = QTabWidget()
        self.models: list[ResultTableModel] = []
        for name, table in tables:
            page = QWidget()
            box = QVBoxLayout(page)
            box.setContentsMargins(0, 0, 0, 0)
            for note in table.notes:
                label = QLabel(note)
                label.setWordWrap(True)
                box.addWidget(label)
            if table.rows:
                model = ResultTableModel(table)
                self.models.append(model)
                view = QTableView()
                view.setModel(model)
                view.verticalHeader().setVisible(False)
                view.horizontalHeader().setSectionResizeMode(
                    QHeaderView.ResizeMode.ResizeToContents
                )
                box.addWidget(view)
            else:
                box.addWidget(QLabel(tr("No members, shells or plane elements to measure.")))
            self.tabs.addTab(page, tr(name))
        layout.addWidget(self.tabs)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        if export is not None:
            button = QPushButton(tr("Export Workbook…"))
            button.setToolTip(tr("Every table, these included, to an XLSX or ODS file."))
            button.clicked.connect(lambda: export())
            buttons.addButton(button, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
