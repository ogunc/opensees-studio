"""Monopole wizard: a tapered round or polygonal steel pole with TIA-222-H wind.

Three pages: the pole (its sides and segments), the appurtenances and feed
lines, and the wind of the site. A wireframe preview on the side follows the
segments. Everything it builds comes from
:mod:`opensees_studio.core.towers.monopole`; the caller plans and inserts the
result (``commands.generated``). Given a ``planner``, the last page plans the
pole as the fields stand and says what the project would gain, or why not.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.number_format import format_number
from opensees_studio.core.project import Project
from opensees_studio.core.towers import Appurtenance, TowerError, TowerLoads
from opensees_studio.core.towers.monopole import (
    POLE_COLOUR,
    Monopole,
    MonopolePlan,
    MonopoleSpec,
    PoleSegment,
    build_monopole,
)
from opensees_studio.core.units import UnitSystem
from opensees_studio.core.warehouse import length_from_m
from opensees_studio.views.dialogs.parametric_wizard import (
    CompletablePage,
    ParametricWizard,
    cannot_text,
    check_text,
    closing_note,
)
from opensees_studio.views.dialogs.tower_pages import AppurtenanceEditor, WindForm
from opensees_studio.views.dialogs.wireframe_preview import WireframePreview
from opensees_studio.views.float_field import format_float
from opensees_studio.views.i18n import tr

#: What plans the pole the fields describe: ``(spec, loads)``.
Planner = Callable[[MonopoleSpec, TowerLoads], MonopolePlan]

#: Columns of the segment table.
SEGMENT_COLUMNS = ("Length", "Bottom diameter", "Top diameter", "Wall thickness", "Lap")

#: Segments a new pole starts with, in metres: about 31 m in three shafts.
DEFAULT_SEGMENTS = (
    (12.0, 0.9, 0.7, 0.008, 0.0),
    (12.0, 0.72, 0.52, 0.006, 1.2),
    (9.0, 0.54, 0.4, 0.005, 0.9),
)

#: (label, sides) of the pole, in the order the wizard offers them.
SIDE_LABELS = (
    ("12 sides", 12),
    ("16 sides", 16),
    ("18 sides", 18),
    ("8 sides", 8),
    ("Round", 0),
)


class MonopolePreview(WireframePreview):
    """The pole as a line, from the base to the top."""

    def set_pole(self, pole: Monopole | None) -> None:
        if pole is None:
            self.clear()
            return
        self.set_members(
            pole.nodes,
            pole.elements,
            {"pole": [e.id for e in pole.elements]},
            {"pole": POLE_COLOUR},
            origin=pole.spec.origin,
        )


class MonopoleWizard(ParametricWizard):
    """Collects a monopole's segments, appurtenances and wind."""

    def __init__(
        self,
        *,
        units: UnitSystem = UnitSystem.SI_M_N,
        planner: Planner | None = None,
        parent: QWidget | None = None,
    ) -> None:
        preview = MonopolePreview()
        super().__init__(
            title="Monopole Wizard",
            topic="define.monopole",
            units=units,
            preview=preview,
            parent=parent,
        )
        self._preview = preview
        self._planner = planner
        self._error = ""
        self._plan_error = ""
        self._build_pole_page()
        self._build_appurtenances_page()
        self._build_wind_page()
        self.add_pages((self._page_pole, self._page_items, self._page_wind))
        self._refresh()
        self.currentIdChanged.connect(lambda _id: self._refresh_plan())
        self.resize(900, 660)

    # ── pages ───────────────────────────────────────────────────────
    def _build_pole_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._error
        self._page_pole = page
        page.setTitle("Pole")
        page.setSubTitle("Its shafts from the base up, each tapering from its bottom to its top.")
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self._sides = QComboBox()
        for label, sides in SIDE_LABELS:
            self._sides.addItem(tr(label), userData=sides)
        self._element_length = self.length_field(1.5)
        self._element_length.setToolTip("The pole is cut into members no longer than this.")
        form.addRow("Cross-section:", self._sides)
        form.addRow("Member length:", self._element_length)
        layout.addLayout(form)
        self._segments = QTableWidget(0, len(SEGMENT_COLUMNS))
        self._segments.setHorizontalHeaderLabels(
            [f"{tr(c)} [{self._unit}]" for c in SEGMENT_COLUMNS]
        )
        self._segments.setToolTip(
            "One row per shaft from the base up. Diameters across flats for a polygon. Lap: "
            "how far the shaft slips over the one below (0 for the bottom one)."
        )
        layout.addWidget(self._segments)
        buttons = QHBoxLayout()
        add = QPushButton("Add segment")
        remove = QPushButton("Remove last segment")
        add.clicked.connect(self._add_segment)
        remove.clicked.connect(self._remove_segment)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self._pole_summary = QLabel()
        layout.addWidget(closing_note(self._pole_summary))
        for values in DEFAULT_SEGMENTS:
            self.add_segment(PoleSegment(*(length_from_m(v, self._units) for v in values)))
        self._segments.itemChanged.connect(self._refresh)
        self._sides.currentIndexChanged.connect(self._refresh)
        self._element_length.valueChanged.connect(self._refresh)

    def _build_appurtenances_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._items.error
        self._page_items = page
        page.setTitle("Appurtenances")
        page.setSubTitle("Antennas, dishes and mounts at their elevation, and the feed lines.")
        layout = QVBoxLayout(page)
        height = sum(length_from_m(s[0] - s[4], self._units) for s in DEFAULT_SEGMENTS)
        self._items = AppurtenanceEditor(height)
        layout.addWidget(self._items)
        self._items.add_default(height - length_from_m(0.5, self._units))
        self._items.changed.connect(page.completeChanged)

    def _build_wind_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._plan_error
        page.setTitle("Wind (TIA-222-H)")
        page.setSubTitle("The basic wind speed of the site and its exposure.")
        layout = QVBoxLayout(page)
        self._wind = WindForm(patterns=False)
        layout.addWidget(self._wind)
        self._wind_summary = QLabel()
        layout.addWidget(closing_note(self._wind_summary))
        self._wind.changed.connect(self._refresh_plan)
        self._page_wind = page

    # ── behaviour ───────────────────────────────────────────────────
    def add_segment(self, segment: PoleSegment) -> None:
        """A row for ``segment`` at the top of the pole."""
        row = self._segments.rowCount()
        self._segments.blockSignals(True)
        self._segments.insertRow(row)
        values = (
            segment.length,
            segment.bottom_diameter,
            segment.top_diameter,
            segment.thickness,
            segment.lap,
        )
        for column, value in enumerate(values):
            self._segments.setItem(row, column, QTableWidgetItem(format_float(value)))
        self._segments.blockSignals(False)
        self._refresh()

    def _add_segment(self) -> None:
        rows = self._segments.rowCount()
        try:
            last = self.spec().segments[-1] if rows else None
        except ValueError:
            last = None
        if last is None:
            self.add_segment(
                PoleSegment(*(length_from_m(v, self._units) for v in DEFAULT_SEGMENTS[0]))
            )
            return
        top = last.top_diameter
        self.add_segment(
            PoleSegment(last.length, top, top * 0.8, last.thickness, last.length * 0.1)
        )

    def _remove_segment(self) -> None:
        if self._segments.rowCount() > 0:
            self._segments.removeRow(self._segments.rowCount() - 1)
            self._refresh()

    def _refresh(self, *_args: object) -> None:
        try:
            spec = self.spec()
            pole = build_monopole(
                spec, Project(), first_node_id=1, first_element_id=1, first_section_id=1
            )
        except ValueError as exc:
            self._error = str(exc)
            self._pole_summary.setText(check_text(self._error))
            self._preview.set_pole(None)
        else:
            self._error = ""
            self._preview.set_pole(pole)
            if hasattr(self, "_items"):
                self._items.set_default_elevation(spec.height)
            self._pole_summary.setText(
                tr("Height <b>{height} {unit}</b>, {members} members.").format(
                    height=format_number(spec.height), unit=self._unit, members=len(pole.elements)
                )
            )
        self._page_pole.completeChanged.emit()
        self._refresh_plan()

    def _refresh_plan(self, *_args: object) -> None:
        if not hasattr(self, "_page_wind"):
            return
        self._plan_error = ""
        text = ""
        ready = not self._error and not self._items.error
        if self._planner is not None and ready and self.currentPage() is self._page_wind:
            try:
                plan = self._planner(self.spec(), self.loads())
            except ValueError as exc:
                self._plan_error = str(exc)
                text = cannot_text("Cannot create the monopole:", self._plan_error)
            else:
                model = plan.model
                text = tr(
                    "<b>{nodes}</b> joints, <b>{elements}</b> members, <b>{cases}</b> new load "
                    "cases and <b>{combinations}</b> combinations."
                ).format(
                    nodes=len(model.nodes),
                    elements=len(model.elements),
                    cases=len(model.cases),
                    combinations=len(model.combinations),
                )
                first = next(iter(plan.wind.values()), None)
                if first is not None:
                    text += "<br>" + tr(
                        "Wind on the pole and its feed lines: <b>{force} kN</b>."
                    ).format(force=format_number(first / 1000.0))
        self._wind_summary.setText(text)
        self._page_wind.completeChanged.emit()

    # ── results ─────────────────────────────────────────────────────
    def spec(self) -> MonopoleSpec:
        """The pole the fields describe.

        Raises:
            TowerError: if they do not describe one.
        """
        segments: list[PoleSegment] = []
        for row in range(self._segments.rowCount()):
            values: list[float] = []
            for column in range(len(SEGMENT_COLUMNS)):
                item = self._segments.item(row, column)
                text = item.text().strip().replace(",", ".") if item is not None else ""
                try:
                    values.append(float(text))
                except ValueError:
                    raise TowerError(
                        tr("Segment {row}: every column is a number.").format(row=row + 1)
                    ) from None
            segments.append(PoleSegment(*values))
        spec = MonopoleSpec(
            segments=tuple(segments),
            sides=int(self._sides.currentData()),
            element_length=self._element_length.value(),
        )
        spec.check()
        return spec

    def loads(self) -> TowerLoads:
        """The wind, the appurtenances and the feed lines."""
        height = self.spec().height
        return TowerLoads(
            wind=self._wind.wind(),
            ice=self._wind.tower_ice(),
            seismic=self._wind.tower_seismic(),
            appurtenances=self._items.appurtenances(),
            feed_lines=self._items.feed_lines(height),
        )

    def add_appurtenance(self, item: Appurtenance) -> None:
        self._items.add(item)


__all__ = ["MonopolePreview", "MonopoleWizard"]
