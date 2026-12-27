"""Telecom tower wizard: a self-supporting lattice tower with TIA-222-H wind.

Four pages: the geometry of the tower, the sections of its legs, diagonals and
horizontals, the appurtenances (antennas, dishes, feed lines) and the wind of
the site. A wireframe preview on the side follows the geometry.

Everything it builds comes from :mod:`opensees_studio.core.towers` and
:mod:`opensees_studio.core.lattice_tower`; the wizard is fields, the preview
and their translation into a
:class:`~opensees_studio.core.lattice_tower.LatticeTowerSpec`, a section
choice and :class:`~opensees_studio.core.towers.TowerLoads`. The caller plans
and inserts the result (``commands.generated``). Given a ``planner``, the last
page plans the tower as the fields stand and shows what the project would gain,
or why it cannot be built.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.lattice_tower import (
    BRACING_LABELS,
    GROUP_COLOURS,
    GROUPS,
    LatticeTower,
    LatticeTowerError,
    LatticeTowerSpec,
    build_lattice_tower,
    uniform_panels,
)
from opensees_studio.core.number_format import format_number
from opensees_studio.core.towers import (
    DEFAULT_TOWER_SHAPES,
    Appurtenance,
    TowerLoads,
    TowerPlan,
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
from opensees_studio.views.dialogs.wizard_sections import (
    DefineSections,
    chosen_section,
    define_sections_button,
    fill_section_combo,
    new_section_combo,
)
from opensees_studio.views.i18n import tr

#: What plans the tower the fields describe: ``(spec, sections, loads)``.
Planner = Callable[[LatticeTowerSpec, Mapping[str, int | None], TowerLoads], TowerPlan]


class TowerPreview(WireframePreview):
    """An isometric wireframe of the tower: legs, diagonals and horizontals."""

    def set_tower(self, tower: LatticeTower | None) -> None:
        """Draw ``tower``; None clears the preview."""
        if tower is None:
            self.clear()
            return
        self.set_members(
            tower.nodes, tower.elements, tower.members, GROUP_COLOURS, origin=tower.spec.origin
        )


class TowerWizard(ParametricWizard):
    """Collects a lattice tower's geometry, sections, appurtenances and wind."""

    TITLE = "Telecom Tower Wizard"
    TOPIC = "define.tower"

    def __init__(
        self,
        sections: list[Any],
        *,
        units: UnitSystem = UnitSystem.SI_M_N,
        planner: Planner | None = None,
        define_sections: DefineSections | None = None,
        parent: QWidget | None = None,
    ) -> None:
        preview = TowerPreview()
        super().__init__(
            title=self.TITLE,
            topic=self.TOPIC,
            units=units,
            preview=preview,
            parent=parent,
        )
        self._preview = preview
        self._sections = sections
        self._define_sections = define_sections
        self._planner = planner
        self._error = ""
        self._plan_error = ""
        self._build_geometry_page()
        self._build_sections_page()
        self._build_appurtenances_page()
        self._build_wind_page()
        self.add_pages(
            (
                self._page_geometry,
                self._page_sections,
                self._page_items,
                *self._extra_pages(),
                self._page_wind,
            )
        )
        self._refresh()
        self.currentIdChanged.connect(lambda _id: self._refresh_plan())
        self.resize(900, 660)

    # ── pages ───────────────────────────────────────────────────────
    def _extra_pages(self) -> tuple[Any, ...]:
        """Pages a subclass adds before the wind page (the guyed mast's guys)."""
        return ()

    def _build_geometry_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._error
        page.setTitle("Tower geometry")
        page.setSubTitle("A self-supporting lattice tower on three or four legs.")
        form = QFormLayout(page)
        self._legs = QComboBox()
        self._legs.addItem(tr("3 legs (triangular)"), userData=3)
        self._legs.addItem(tr("4 legs (square)"), userData=4)
        self._height = self.length_field(30.0)
        self._base_width = self.length_field(4.5)
        self._base_width.setToolTip("Face width at the base, between leg centres.")
        self._top_width = self.length_field(1.5)
        self._top_width.setToolTip("Face width of the straight top part.")
        self._taper = self.length_field(24.0)
        self._taper.setToolTip(
            "Height where the taper ends; above it the tower is straight. Zero: straight "
            "from the base (then the base and top widths must be equal)."
        )
        self._panels = QSpinBox()
        self._panels.setRange(1, 200)
        self._panels.setValue(10)
        self._panels.setToolTip("Panels of equal height from the base to the top.")
        self._bracing = QComboBox()
        for label, pattern in BRACING_LABELS:
            self._bracing.addItem(tr(label), userData=pattern)
        self._horizontals = QCheckBox("Horizontals at every level")
        self._fixed = QCheckBox("Fixed base (pinned otherwise)")
        form.addRow("Legs:", self._legs)
        form.addRow("Tower height:", self._height)
        form.addRow("Base width:", self._base_width)
        form.addRow("Top width:", self._top_width)
        form.addRow("Taper ends at:", self._taper)
        form.addRow("Panels:", self._panels)
        form.addRow("Bracing:", self._bracing)
        form.addRow(self._horizontals)
        form.addRow(self._fixed)
        self._geometry_summary = QLabel()
        form.addRow(closing_note(self._geometry_summary))
        for field in (self._height, self._base_width, self._top_width, self._taper):
            field.valueChanged.connect(self._refresh)
        self._panels.valueChanged.connect(self._refresh)
        for combo in (self._legs, self._bracing):
            combo.currentIndexChanged.connect(self._refresh)
        for box in (self._horizontals, self._fixed):
            box.toggled.connect(self._refresh)
        self._page_geometry = page

    def _build_sections_page(self) -> None:
        page = CompletablePage()
        page.setTitle("Sections")
        page.setSubTitle("One section for each kind of member.")
        form = QFormLayout(page)
        self._section_combos: dict[str, QComboBox] = {}
        for key, label in GROUPS.items():
            combo = new_section_combo(self._default_text(key), self._sections)
            combo.currentIndexChanged.connect(self._refresh_plan)
            self._section_combos[key] = combo
            form.addRow(tr(label) + ":", combo)
        button = define_sections_button(self, self._define_sections, self.set_sections)
        if button is not None:
            form.addRow(button)
        note = QLabel(
            "<i>The wind on the tower is taken from the width of each member facing it, so "
            "choose AISC angles, pipes or tubes. The sections that do not exist yet are "
            "created with the tower, as the same undoable step. They are a starting point, "
            "not a design: run the steel check after the analysis.</i>"
        )
        form.addRow(closing_note(note))
        self._page_sections = page

    def _build_appurtenances_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._items.error
        self._page_items = page
        page.setTitle("Appurtenances")
        page.setSubTitle("Antennas, dishes and mounts at their elevation, and the feed lines.")
        layout = QVBoxLayout(page)
        self._items = AppurtenanceEditor(self._height.value())
        layout.addWidget(self._items)
        self._items.add_default(self._height.value() - length_from_m(0.5, self._units))
        self._items.changed.connect(page.completeChanged)

    def _build_wind_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._plan_error
        page.setTitle("Wind (TIA-222-H)")
        page.setSubTitle("The basic wind speed of the site and its exposure.")
        layout = QVBoxLayout(page)
        self._wind = WindForm()
        layout.addWidget(self._wind)
        self._wind_summary = QLabel()
        layout.addWidget(closing_note(self._wind_summary))
        self._wind.changed.connect(self._refresh_plan)
        self._page_wind = page

    # ── behaviour ───────────────────────────────────────────────────
    @staticmethod
    def _default_text(key: str) -> str:
        return tr("Create {name}").format(name=DEFAULT_TOWER_SHAPES[key])

    def set_sections(self, sections: list[Any]) -> None:
        """Offer ``sections`` in the combo boxes, keeping what each one shows."""
        self._sections = sections
        for key, combo in self._section_combos.items():
            fill_section_combo(combo, self._default_text(key), sections)

    def add_appurtenance(self, item: Appurtenance) -> None:
        """A row for ``item`` at the end of the appurtenance table."""
        self._items.add(item)

    def _refresh(self, *_args: object) -> None:
        try:
            spec = self.spec()
            tower = build_lattice_tower(spec, dict.fromkeys(GROUPS, 1))
        except LatticeTowerError as exc:
            self._error = str(exc)
            self._geometry_summary.setText(check_text(self._error))
            self._preview.set_tower(None)
        else:
            self._error = ""
            self._preview.set_tower(tower)
            self._geometry_summary.setText(
                tr("{nodes} joints, {elements} members, panels {panel} {unit} high.").format(
                    nodes=len(tower.nodes),
                    elements=len(tower.elements),
                    panel=format_number(spec.panels[0].height),
                    unit=self._unit,
                )
            )
        self._page_geometry.completeChanged.emit()
        self._refresh_plan()

    def _refresh_plan(self, *_args: object) -> None:
        """Plan the tower as the fields stand, when the last page is the one in sight."""
        if not hasattr(self, "_page_wind"):
            return
        self._plan_error = ""
        text = ""
        ready = not self._error and not self._items.error and self._extra_ready()
        if self._planner is not None and ready and self.currentPage() is self._page_wind:
            try:
                plan = self._planner(self.spec(), self.section_choice(), self.loads())
            except ValueError as exc:
                self._plan_error = str(exc)
                text = cannot_text("Cannot create the tower:", self._plan_error)
            else:
                text = self._plan_summary(plan)
        self._wind_summary.setText(text)
        self._page_wind.completeChanged.emit()

    def _extra_ready(self) -> bool:
        return True

    def _plan_summary(self, plan: TowerPlan) -> str:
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
        if first:
            text += "<br>" + tr(
                "Wind normal to a face: <b>{force} kN</b> on the structure and its feed "
                "lines, qz from {low} to {high} Pa."
            ).format(
                force=format_number(sum(r.force for r in first) / 1000.0),
                low=format_number(min(r.qz for r in first)),
                high=format_number(max(r.qz for r in first)),
            )
        return text

    # ── results ─────────────────────────────────────────────────────
    def spec(self) -> LatticeTowerSpec:
        """The tower the fields describe.

        Raises:
            LatticeTowerError: if they do not describe one.
        """
        height = self._height.value()
        if height <= 0.0:
            raise LatticeTowerError("The tower must have a positive height.")
        return LatticeTowerSpec(
            legs=int(self._legs.currentData()),
            base_width=self._base_width.value(),
            top_width=self._top_width.value(),
            taper_height=self._taper.value(),
            panels=uniform_panels(height, self._panels.value(), self._bracing.currentData()),
            horizontals=self._horizontals.isChecked(),
            fixed_base=self._fixed.isChecked(),
        )

    def section_choice(self) -> dict[str, int | None]:
        """Section id per member kind; None means "create the default one"."""
        return {key: chosen_section(combo) for key, combo in self._section_combos.items()}

    def appurtenances(self) -> tuple[Appurtenance, ...]:
        """The rows of the appurtenance table.

        Raises:
            ValueError: when a cell is not a number.
        """
        return self._items.appurtenances()

    def loads(self) -> TowerLoads:
        """The wind, the appurtenances and the feed lines."""
        return TowerLoads(
            wind=self._wind.wind(),
            ice=self._wind.tower_ice(),
            seismic=self._wind.tower_seismic(),
            appurtenances=self.appurtenances(),
            feed_lines=self._items.feed_lines(self._height.value()),
        )


__all__ = ["TowerPreview", "TowerWizard"]
