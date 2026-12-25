"""Results panel: a dock that tabulates the latest analysis output.

One tab per table of :mod:`opensees_studio.services.result_tables`: static
displacements, reactions and element forces; the pushover curve; modal
frequencies; response spectrum peaks and modes; the time history of a chosen
node; Totals, what the supports take altogether about the origin
(:mod:`services.reaction_totals`); a Storeys tab when the project defines storeys. Cells keep the full double. The "Decimals" setting (default
3, as everywhere, up to 15; scientific notation for very small or large values,
``core.number_format``) changes the display only, and "Export CSV..." writes the current
tab at full precision with a header naming the units.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import COMBINATION_LABELS, Project
from opensees_studio.core.analysis import ScaleKey
from opensees_studio.core.number_format import DECIMALS, format_number
from opensees_studio.services.element_forces import stale_pushover_note
from opensees_studio.services.result_tables import (
    HISTORY_KINDS,
    ResultTable,
    accidental_torsion_table,
    buckling_tables,
    combination_tables,
    display_text,
    full_text,
    ida_table,
    influence_stops_table,
    modal_tables,
    node_history_table,
    pushover_tables,
    response_spectrum_tables,
    section_cut_table,
    static_tables,
    storey_table,
    write_csv,
)
from opensees_studio.services.results import (
    BucklingResults,
    CombinationResults,
    IdaResults,
    InfluenceLineResults,
    ModalResults,
    PushoverResults,
    ResponseSpectrumResults,
    StaticResults,
    TransientResults,
)
from opensees_studio.services.step_balance import balance_notes
from opensees_studio.services.storey_checks import (
    check_tables,
    scale_factor_updates,
    storey_checks,
)
from opensees_studio.services.summary_tables import totals_for_result
from opensees_studio.services.wall_forces import wall_force_table
from opensees_studio.views.docks.storey_checks_view import StoreyChecksView
from opensees_studio.views.i18n import tr
from opensees_studio.views.table_copy import COPY_ROLE, copy_selection, enable_full_copy
from opensees_studio.views.theme import set_text_tone
from opensees_studio.views.unverified_mark import add_mark

DEFAULT_DECIMALS = DECIMALS
MAX_DECIMALS = 15

_Index = QModelIndex | QPersistentModelIndex


class ResultTableModel(QAbstractTableModel):
    """Read-only model over a :class:`ResultTable`; ``decimals`` rounds the display only."""

    def __init__(self, table: ResultTable, decimals: int = DEFAULT_DECIMALS) -> None:
        super().__init__()
        self.table = table
        self._decimals = decimals

    def set_decimals(self, decimals: int) -> None:
        self._decimals = decimals
        if self.table.rows:
            last = self.index(len(self.table.rows) - 1, len(self.table.columns) - 1)
            self.dataChanged.emit(self.index(0, 0), last, [Qt.ItemDataRole.DisplayRole])

    def rowCount(self, parent: _Index = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.table.rows)

    def columnCount(self, parent: _Index = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.table.columns)

    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        value = self.table.rows[index.row()][index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            return display_text(value, self._decimals)
        if role == Qt.ItemDataRole.UserRole:
            return value
        if role == COPY_ROLE:
            return full_text(value)
        if role == Qt.ItemDataRole.TextAlignmentRole and not isinstance(value, str):
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        return None

    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.table.columns[section]
        return None


class ResultTableView(QTableView):
    """A results table whose Copy puts every digit on the clipboard (``views.table_copy``)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        enable_full_copy(self)

    def copy_selection(self) -> str:
        """The selected cells at full precision, tab-separated, one line per row."""
        return copy_selection(self)


class ResultsPanel(QWidget):
    """Tabbed view that swaps based on the type of results received."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._models: list[ResultTableModel] = []
        self._transient: TransientResults | None = None
        self._project: Project | None = None
        self._results: Any | None = None
        #: The current case results, from which a combination's totals are combined.
        self.case_results: Callable[[], Mapping[int, Any]] = dict
        #: Writes spectral scale factors (case id → factor); None leaves the button off.
        self.apply_scales: Callable[[dict[ScaleKey, float]], None] | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        # The dock shares the bottom of the window with Console and Reactions: with a
        # case on show its tables would raise the dock's minimum height and push the
        # window past the screen at 125 %, so a short dock scrolls instead.
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget(scroll)
        scroll.setWidget(body)
        outer.addWidget(scroll)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(4, 4, 4, 4)
        self._title = QLabel("<i>(no results yet)</i>")
        self._title.setWordWrap(True)
        layout.addWidget(self._title)
        # What the results on show cannot be trusted for (an old pushover file).
        self._warning = QLabel("")
        self._warning.setObjectName("staleResultsNote")
        set_text_tone(self._warning, "error")
        self._warning.setWordWrap(True)
        self._warning.setVisible(False)
        layout.addWidget(self._warning)

        bar = QHBoxLayout()
        bar.addWidget(QLabel("Decimals:"))
        self._decimals = QSpinBox()
        self._decimals.setRange(1, MAX_DECIMALS)
        self._decimals.setValue(DEFAULT_DECIMALS)
        self._decimals.setToolTip("Display only; Export CSV writes every digit.")
        self._decimals.valueChanged.connect(self._on_decimals_changed)
        bar.addWidget(self._decimals)
        bar.addStretch(1)
        self._export = QPushButton("Export CSV…")
        self._export.setToolTip("Write the current table at full precision, units in the header.")
        self._export.clicked.connect(self._on_export_clicked)
        self._export.setEnabled(False)
        bar.addWidget(self._export)
        layout.addLayout(bar)

        self._tabs = QTabWidget()
        self._tabs.currentChanged.connect(lambda _i: self._export.setEnabled(bool(self.tables())))
        layout.addWidget(self._tabs)

    # ── public API ───────────────────────────────────────────────────
    def refresh(self, project: Project | None = None) -> None:
        """Rebuild every table from the same results, e.g. after a display-unit change.

        Values and headers are both regenerated from the project's current
        display units, so they can never disagree. The selected tab survives.
        """
        if self._results is None:
            return
        index = self._tabs.currentIndex()
        self.show_results(self._results, project if project is not None else self._project)
        if 0 <= index < self._tabs.count():
            self._tabs.setCurrentIndex(index)

    def show_results(self, results: Any, project: Project | None = None) -> None:
        self._tabs.clear()
        self._models = []
        self._transient = None
        self._results = results
        self._project = project
        stale = stale_pushover_note(project, results)
        warnings = [tr(stale)] if stale else []
        warnings += balance_notes(results)
        self._warning.setText(
            "<br>".join(tr("Warning: {text}").format(text=text) for text in warnings)
        )
        self._warning.setVisible(bool(warnings))
        if results is None:
            self._title.clear()
            self._export.setEnabled(False)
            return
        if isinstance(results, StaticResults):
            self._title.setText(
                f"<b>Static — case #{results.case_id} '{results.case_name}'</b>  "
                f"({results.n_steps} step(s))"
            )
            for table, name in zip(
                static_tables(results, project),
                ("Displacements", "Reactions", "Element forces"),
                strict=True,
            ):
                self._add_table_tab(table, name)
        elif isinstance(results, PushoverResults):
            self._title.setText(
                f"<b>Pushover: case #{results.case_id} '{results.case_name}'</b>  "
                f"({results.n_steps} step(s))"
            )
            for table, name in zip(
                pushover_tables(results, project),
                ("Curve", "Displacements", "Element forces"),
                strict=True,
            ):
                self._add_table_tab(table, name)
        elif isinstance(results, ModalResults):
            solver = (
                f"  (eigen solver {results.solver}, {results.n_free_dof} free DOF)"
                if results.solver
                else ""
            )
            self._title.setText(
                f"<b>Modal — case #{results.case_id} '{results.case_name}'</b>{solver}"
            )
            self._add_table_tab(modal_tables(results)[0], "Frequencies")
        elif isinstance(results, BucklingResults):
            self._title.setText(
                f"<b>Buckling — case #{results.case_id} '{results.case_name}'</b>  "
                f"({results.solver} eigen solver, {results.n_equations} equations)"
            )
            for table, name in zip(
                buckling_tables(results, project), ("Load factors", "Members"), strict=True
            ):
                self._add_table_tab(table, name)
        elif isinstance(results, IdaResults):
            self._title.setText(
                f"<b>IDA — case #{results.case_id} '{results.case_name}'</b>  "
                f"({len(results.im)} runs)"
            )
            self._add_table_tab(ida_table(results), "IDA curve")
        elif isinstance(results, ResponseSpectrumResults):
            damping = (
                f", damping {format_number(results.damping_ratio)}"
                if results.damping_ratio is not None
                else ""
            )
            solver = f", eigen solver {results.solver}" if results.solver else ""
            self._title.setText(
                f"<b>Response spectrum — case #{results.case_id} '{results.case_name}'</b>  "
                f"({results.direction_label()}, {results.combination}{damping}{solver})"
            )
            tabs = ["Combined displacements"]
            if results.node_reaction:
                tabs.append("Combined reactions")
            if results.element_forces:
                tabs.append("Combined element forces")
            tabs.append("Modes")
            for name, table in zip(tabs, response_spectrum_tables(results, project), strict=True):
                self._add_table_tab(table, name)
            torsion = accidental_torsion_table(results, project)
            if torsion is not None:
                self._add_table_tab(torsion, "Accidental torsion")
        elif isinstance(results, InfluenceLineResults):
            self._title.setText(
                f"<b>Influence line — case #{results.case_id} '{results.case_name}'</b>  "
                f"({results.n_steps} stops; Display → Influence Line plots a response)"
            )
            self._add_table_tab(influence_stops_table(results), "Stops")
        elif isinstance(results, CombinationResults):
            bounds = "" if results.single_valued else ", max and min"
            cases = ", ".join(f"#{cid}" for cid in results.case_ids)
            self._title.setText(
                f"<b>Combination '{results.combination_name}'</b>  "
                f"({COMBINATION_LABELS[results.combination_type]}{bounds}; cases {cases})"
            )
            for name, table in combination_tables(results, project):
                self._add_table_tab(table, name)
        elif isinstance(results, TransientResults):
            self._title.setText(
                f"<b>Transient — case #{results.case_id} '{results.case_name}'</b>  "
                f"({results.steps_summary()} × dt={format_number(results.dt)})"
            )
            self._transient = results
            self._tabs.addTab(self._transient_summary(results), "Summary")
            self._tabs.addTab(self._history_tab(project), "Node history")
        else:
            self._title.setText("<i>(unsupported result type)</i>")
        totals = totals_for_result(project, results, self.case_results())
        if totals is not None:
            self._add_table_tab(totals, "Totals")
        storeys = storey_table(results, project)
        if storeys is not None:
            self._add_table_tab(storeys, "Storeys")
            self._add_checks_tab(project)
        cuts = section_cut_table(results, project)
        if cuts is not None:
            self._add_table_tab(cuts, "Section cuts")
        walls = wall_force_table(results, project)
        if walls is not None:
            self._add_table_tab(walls, "Piers and spandrels")
        self._export.setEnabled(bool(self.tables()))

    def tables(self) -> list[ResultTable]:
        """The tables of the current tab (empty for a tab without one)."""
        model = self.current_model()
        return [model.table] if model is not None else []

    def current_model(self) -> ResultTableModel | None:
        page = self._tabs.currentWidget()
        if isinstance(page, StoreyChecksView):
            view = page.current_view()
        else:
            view = page.findChild(QTableView) if page is not None else None
        model = view.model() if view is not None else None
        return model if isinstance(model, ResultTableModel) else None

    def decimals(self) -> int:
        return self._decimals.value()

    def set_decimals(self, decimals: int) -> None:
        self._decimals.setValue(decimals)

    def export_current(self, path: Path | str) -> Path | None:
        """Write the current tab's table to ``path``; ``None`` when the tab has no table."""
        tables = self.tables()
        return write_csv(tables[0], path) if tables else None

    # ── slots ────────────────────────────────────────────────────────
    def _on_decimals_changed(self, decimals: int) -> None:
        for model in self._models:
            model.set_decimals(decimals)

    def _on_export_clicked(self) -> None:
        tables = self.tables()
        if not tables:
            return
        suggested = tables[0].title.lower().replace(" ", "_").replace("(", "").replace(")", "")
        path, _ = QFileDialog.getSaveFileName(
            self, "Export table as CSV", f"{suggested}.csv", "CSV files (*.csv)"
        )
        if path:
            self.export_current(path)

    # ── builders ─────────────────────────────────────────────────────
    def _table_view(self, table: ResultTable) -> QTableView:
        model = ResultTableModel(table, self._decimals.value())
        self._models.append(model)
        view = ResultTableView()
        view.setModel(model)
        view.verticalHeader().setVisible(False)
        view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        return view

    def _add_table_tab(self, table: ResultTable, name: str) -> None:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel(f"<b>{table.title}</b>"))
        for text in table.notes:
            label = QLabel(f"Warning: {text}")
            label.setObjectName("resultWarning")
            label.setWordWrap(True)
            set_text_tone(label, "error")
            layout.addWidget(label)
        if table.rows:
            layout.addWidget(self._table_view(table))
        else:
            layout.addWidget(QLabel("<i>(no data)</i>"))
        self._tabs.addTab(w, name)

    def _add_checks_tab(self, project: Project | None) -> None:
        """The Seismic checks tab: scaling, irregularities, θ, Ax, ρ (needs the ELF cases)."""
        if project is None:
            return
        checks = storey_checks(project, self.case_results())
        if checks is None:
            return
        view = StoreyChecksView(
            check_tables(project, checks),
            self._table_view,
            scale_factor_updates(project, checks),
            self.apply_scales,
        )
        view.tabs.currentChanged.connect(lambda _i: self._export.setEnabled(bool(self.tables())))
        add_mark(view)  # Design → Storey Seismic Checks has the mark on its own window
        self._tabs.addTab(view, tr("Seismic checks"))

    def _transient_summary(self, r: TransientResults) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.addWidget(
            QLabel(
                f"<b>Steps:</b> {r.steps_summary()}<br>"
                f"<b>dt:</b> {format_number(r.dt)}<br>"
                f"<b>Total time:</b> {format_number(r.n_steps * r.dt)}<br>"
                f"<b>HDF5 file:</b> <code>{r.h5_path}</code>"
            )
        )
        layout.addWidget(QLabel("<i>Node histories: see the Node history tab.</i>"))
        layout.addStretch(1)
        return w

    def _history_tab(self, project: Project | None) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        pick = QHBoxLayout()
        pick.addWidget(QLabel("Node:"))
        self._history_node = QComboBox()
        for nid in sorted(n.id for n in project.nodes) if project is not None else []:
            self._history_node.addItem(str(nid), nid)
        pick.addWidget(self._history_node)
        pick.addWidget(QLabel("Quantity:"))
        self._history_kind = QComboBox()
        for kind, label in zip(
            HISTORY_KINDS, ("Displacement", "Velocity", "Acceleration"), strict=True
        ):
            self._history_kind.addItem(tr(label), kind)
        pick.addWidget(self._history_kind)
        pick.addStretch(1)
        layout.addLayout(pick)
        self._history_caption = QLabel("")
        layout.addWidget(self._history_caption)
        self._history_view = ResultTableView()
        self._history_view.verticalHeader().setVisible(False)
        self._history_view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self._history_view)
        self._history_node.currentIndexChanged.connect(self._refresh_history)
        self._history_kind.currentIndexChanged.connect(self._refresh_history)
        self._refresh_history()
        return w

    def _refresh_history(self) -> None:
        results, node_id = self._transient, self._history_node.currentData()
        if results is None or node_id is None:
            self._history_caption.setText("<i>(no node to show)</i>")
            return
        try:
            table = node_history_table(
                results, int(node_id), self._history_kind.currentData(), self._project
            )
        except (KeyError, OSError) as exc:
            self._history_caption.setText(f"<i>{exc}</i>")
            self._history_view.setModel(None)
            self._export.setEnabled(False)
            return
        old = self._history_view.model()
        if isinstance(old, ResultTableModel) and old in self._models:
            self._models.remove(old)
        model = ResultTableModel(table, self._decimals.value())
        self._models.append(model)
        self._history_view.setModel(model)
        self._history_caption.setText(f"<b>{table.title}</b>")
        self._export.setEnabled(bool(self.tables()))
