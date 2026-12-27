"""Concrete Tank Wizard: a rectangular or circular reinforced concrete tank on the ground (ACI 350-20).

Three pages: the tank (rectangular or circular: plan, cells, walls, slabs and mesh), the materials, the
ground and the loads, and the earthquake of ACI 350.3-20 (optional). A
wireframe preview on the side follows every field.

Everything it builds comes from :mod:`opensees_studio.core.tanks.concrete`; the
wizard is fields, the preview and their translation into a
:class:`~opensees_studio.core.tanks.concrete.ConcreteTankSpec` and
:class:`~opensees_studio.core.tanks.concrete.ConcreteTankLoads`. The caller
plans and inserts the result, so cancelling leaves nothing behind. Given a
``planner``, the last page plans the tank as the fields stand and shows what
the project would gain, or why it cannot be built.
"""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QWidget,
)

from opensees_studio.core.number_format import format_number
from opensees_studio.core.tanks.aci350_3 import (
    IMPORTANCE,
    MIN_VERTICAL_RATIO,
    RESPONSE_MODIFICATION,
)
from opensees_studio.core.tanks.circular import CircularTankSpec
from opensees_studio.core.tanks.concrete import (
    CONCRETE_TANK_GROUP_COLOURS,
    ConcreteTankError,
    ConcreteTankLoads,
    ConcreteTankPlan,
    ConcreteTankSpec,
    partition_positions,
    tank_outline,
)
from opensees_studio.core.tanks.concrete_seismic import ConcreteTankSeismic
from opensees_studio.core.tanks.partial_partitions import parse_partial_partitions
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.views.dialogs.parametric_wizard import (
    CompletablePage,
    ParametricWizard,
    check_text,
    closing_note,
    number_field,
)
from opensees_studio.views.dialogs.wireframe_preview import WireframePreview
from opensees_studio.views.i18n import tr

#: What plans the tank the fields describe.
Planner = Callable[[ConcreteTankSpec | CircularTankSpec, ConcreteTankLoads], ConcreteTankPlan]


class ConcreteTankPreview(WireframePreview):
    """An isometric wireframe of the walls and slabs of the tank."""

    def set_tank(self, spec: ConcreteTankSpec | CircularTankSpec | None) -> None:
        """Draw the outline of ``spec``; None clears the preview."""
        if spec is None:
            self.clear()
            return
        nodes: list[SimpleNamespace] = []
        elements: list[SimpleNamespace] = []
        members: dict[str, list[int]] = {}
        for group, start, end in tank_outline(spec):
            a, b = len(nodes) + 1, len(nodes) + 2
            nodes += [SimpleNamespace(id=a, coords=start), SimpleNamespace(id=b, coords=end)]
            elements.append(SimpleNamespace(id=len(elements) + 1, nodes=(a, b)))
            members.setdefault(group, []).append(len(elements))
        self.set_members(nodes, elements, members, CONCRETE_TANK_GROUP_COLOURS, origin=spec.origin)


class ConcreteTankWizard(ParametricWizard):
    """Collects a rectangular concrete tank's geometry, materials and loads."""

    def __init__(
        self,
        *,
        units: UnitSystem = UnitSystem.SI_M_N,
        planner: Planner | None = None,
        parent: QWidget | None = None,
    ) -> None:
        preview = ConcreteTankPreview()
        super().__init__(
            title="Concrete Tank Wizard",
            topic="define.concrete_tank",
            units=units,
            preview=preview,
            parent=parent,
        )
        self._preview = preview
        self._planner = planner
        self._error = ""
        self._plan_error = ""
        self._metres = length_scale(units, UnitSystem.SI_M_N)
        self._build_geometry_page()
        self._build_loads_page()
        self._build_seismic_page()
        self.add_pages((self._page_geometry, self._page_loads, self._page_seismic))
        self._refresh()
        self.currentIdChanged.connect(lambda _id: self._refresh_plan())
        self.resize(880, 660)

    # ── pages ───────────────────────────────────────────────────────
    def _build_geometry_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._error
        page.setTitle("Tank")
        page.setSubTitle("The plan, the cells, the walls, the slabs and the mesh.")
        form = QFormLayout(page)
        self._geometry_form = form
        self._shape = QComboBox()
        self._shape.addItem(tr("Rectangular"), "rectangular")
        self._shape.addItem(tr("Circular"), "circular")
        self._shape.setToolTip(
            "A rectangular tank (one cell or several) or a circular one (one cell)."
        )
        self._diameter = self.length_field(12.0)
        self._diameter.setToolTip("Between the centre lines of the wall.")
        self._length = self.length_field(12.0)
        self._length.setToolTip("Along X, between the centre lines of the outer walls.")
        self._width = self.length_field(8.0)
        self._width.setToolTip("Along Y, between the centre lines of the outer walls.")
        self._height = self.length_field(4.0)
        self._height.setToolTip(
            "From the middle of the bottom slab to the middle of the roof slab (or the top "
            "of the walls of an open tank)."
        )
        self._depth = self.length_field(3.5)
        self._depth.setToolTip(
            "Depth of the liquid at its highest level, from the middle of the bottom slab."
        )
        self._cells_x = QSpinBox()
        self._cells_x.setRange(1, 20)
        self._cells_x.setToolTip("Cells along X: one partition wall parallel to Y between two.")
        self._cells_y = QSpinBox()
        self._cells_y.setRange(1, 20)
        self._cells_y.setToolTip("Cells along Y: one partition wall parallel to X between two.")
        self._partitions_x = QLineEdit()
        self._partitions_y = QLineEdit()
        for edit, axis in ((self._partitions_x, "X"), (self._partitions_y, "Y")):
            edit.setPlaceholderText(tr("equal cells"))
            edit.setToolTip(
                tr(
                    "{axis} of each partition from the centre line of the outer wall at the "
                    "origin, separated by spaces or ';' (a comma is a decimal point). Empty: "
                    "the cells are equal; filled, it sets the number of cells."
                ).format(axis=axis)
            )
        self._partial = QLineEdit()
        self._partial.setPlaceholderText("x=4: 0-5; y=3: 2-8")
        self._partial.setToolTip(
            "Partitions that do not run the whole way across, each its plane (x= or y=, from "
            "the outer wall at the origin) and from where to where along it, separated by "
            "';' (a comma is a decimal point). The liquid passes round them: they do not "
            "make cells."
        )
        self._wall = self.length_field(0.30)
        self._partition = self.length_field(0.25)
        self._bottom = self.length_field(0.35)
        self._covered = QCheckBox("Roof slab")
        self._covered.setChecked(True)
        self._covered.setToolTip("Unticked, the tank is open at the top.")
        self._roof = self.length_field(0.20)
        self._backfill = self.length_field(0.0)
        self._backfill.setToolTip(
            "Height of the soil against the outer walls, from the middle of the bottom slab "
            "(0: the tank stands free on the ground)."
        )
        self._groundwater = self.length_field(0.0)
        self._groundwater.setToolTip(
            "Height of the highest ground water level, from the middle of the bottom slab "
            "(0: none); at or below the top of the backfill."
        )
        self._toe = self.length_field(0.0)
        self._toe.setToolTip(
            "How far the bottom slab reaches beyond the outer face of the walls (0: it stops "
            "there). The backfill on it is a dead load and holds the empty tank down."
        )
        self._buttresses = QCheckBox("Buttresses")
        self._buttresses.setToolTip(
            "Plates square to the outer walls, outside, the full height of the walls: at the "
            "partitions and at most every Buttress spacing, never at the corners."
        )
        self._buttress_thickness = self.length_field(0.30)
        self._buttress_projection = self.length_field(0.50)
        self._buttress_projection.setToolTip(
            "How far a buttress stands out beyond the outer face of its wall."
        )
        self._buttress_spacing = self.length_field(0.0)
        self._buttress_spacing.setToolTip(
            "Largest distance between buttresses along a wall; 0: at the partitions only."
        )
        self._roof_beams = QComboBox()
        self._roof_beams.addItem(tr("None"), "")
        self._roof_beams.addItem(tr("Parallel to X"), "X")
        self._roof_beams.addItem(tr("Parallel to Y"), "Y")
        self._roof_beams.setToolTip(
            "Beams under the roof slab, from one outer wall to the other, equally spaced "
            "within each cell at no more than the Roof beam spacing."
        )
        self._roof_beam_width = self.length_field(0.30)
        self._roof_beam_depth = self.length_field(0.60)
        self._roof_beam_depth.setToolTip(
            "The whole depth of a roof beam, from the top of the roof slab; it must stay "
            "above the liquid."
        )
        self._roof_beam_spacing = self.length_field(3.0)
        self._mesh = self.length_field(0.5)
        self._mesh.setToolTip(
            "The longest side of a shell. The walls, the partitions and the liquid level "
            "always fall on element edges; a finer mesh gives sharper moments at the corners "
            "and where the walls meet the slabs."
        )
        form.addRow("Shape:", self._shape)
        form.addRow("Diameter:", self._diameter)
        form.addRow("Length (X):", self._length)
        form.addRow("Width (Y):", self._width)
        form.addRow("Wall height:", self._height)
        form.addRow("Liquid depth:", self._depth)
        form.addRow("Cells along X:", self._cells_x)
        form.addRow("Cells along Y:", self._cells_y)
        form.addRow("Partitions at X:", self._partitions_x)
        form.addRow("Partitions at Y:", self._partitions_y)
        form.addRow("Partial partitions:", self._partial)
        form.addRow("Wall thickness:", self._wall)
        form.addRow("Partition thickness:", self._partition)
        form.addRow("Bottom slab thickness:", self._bottom)
        form.addRow(self._covered)
        form.addRow("Roof slab thickness:", self._roof)
        form.addRow("Backfill height:", self._backfill)
        form.addRow("Ground water level:", self._groundwater)
        form.addRow("Slab projection:", self._toe)
        form.addRow(self._buttresses)
        form.addRow("Buttress thickness:", self._buttress_thickness)
        form.addRow("Buttress projection:", self._buttress_projection)
        form.addRow("Buttress spacing:", self._buttress_spacing)
        form.addRow("Roof beams:", self._roof_beams)
        form.addRow("Roof beam width:", self._roof_beam_width)
        form.addRow("Roof beam depth:", self._roof_beam_depth)
        form.addRow("Roof beam spacing:", self._roof_beam_spacing)
        form.addRow("Mesh size:", self._mesh)
        self._geometry_summary = QLabel()
        form.addRow(closing_note(self._geometry_summary))
        self._shape.currentIndexChanged.connect(self._refresh)
        for field in (
            self._diameter,
            self._length,
            self._width,
            self._height,
            self._depth,
            self._wall,
            self._partition,
            self._bottom,
            self._roof,
            self._backfill,
            self._groundwater,
            self._toe,
            self._buttress_thickness,
            self._buttress_projection,
            self._buttress_spacing,
            self._roof_beam_width,
            self._roof_beam_depth,
            self._roof_beam_spacing,
            self._mesh,
        ):
            field.valueChanged.connect(self._refresh)
        self._roof_beams.currentIndexChanged.connect(self._refresh)
        self._buttresses.toggled.connect(self._refresh)
        for spin in (self._cells_x, self._cells_y):
            spin.valueChanged.connect(self._refresh)
        for edit in (self._partitions_x, self._partitions_y, self._partial):
            edit.textChanged.connect(self._refresh)
        self._covered.toggled.connect(self._refresh)
        self._page_geometry = page

    def _build_loads_page(self) -> None:
        page = CompletablePage()
        page.setTitle("Materials and loads")
        page.setSubTitle("The concrete, the liquid, the ground, the backfill and the roof.")
        form = QFormLayout(page)
        self._fc = number_field(28.0, minimum=10.0, maximum=120.0, step=1.0, suffix="MPa")
        self._fc.setToolTip(
            "Specified compressive strength f'c. The plate modulus is Ec = 4700 √f'c "
            "(ACI 318-19 19.2.2.1), Poisson's ratio 0.2."
        )
        self._gamma_c = number_field(24.0, minimum=0.0, maximum=100.0, step=0.5, suffix="kN/m³")
        self._gamma_c.setToolTip("Unit weight of the reinforced concrete, for the self weight.")
        self._gamma_w = number_field(9.81, minimum=1.0, maximum=100.0, step=0.1, suffix="kN/m³")
        self._gamma_w.setToolTip(
            "Unit weight of the liquid: 9.81 for water, more for sludge or brine."
        )
        self._ks = number_field(20000.0, minimum=1.0, maximum=1e9, step=1000.0, suffix="kN/m³")
        self._ks.setToolTip(
            "Modulus of subgrade reaction under the bottom slab (Winkler springs per area, "
            "vertical). Take it from the geotechnical report."
        )
        self._qa = number_field(0.0, minimum=0.0, maximum=1e5, step=10.0, suffix="kPa")
        self._qa.setToolTip(
            "Allowable bearing pressure qa of the geotechnical report. When given, the "
            "subgrade modulus is Bowles' estimate 40 FS qa (kN/m³ for qa in kPa) instead of "
            "the field above; 0 keeps the field."
        )
        self._qa_fs = number_field(3.0, minimum=1.0, maximum=10.0, step=0.5)
        self._qa_fs.setToolTip(
            "Safety factor between the ultimate bearing capacity and qa, for Bowles' estimate."
        )
        self._roof_dead = number_field(0.0, minimum=0.0, maximum=1e4, step=0.5, suffix="kN/m²")
        self._roof_dead.setToolTip(
            "Superimposed dead load on the roof (finishes, fill), in the DEAD case."
        )
        self._roof_live = number_field(1.0, minimum=0.0, maximum=1e4, step=0.5, suffix="kN/m²")
        self._roof_live.setToolTip("Live load on the roof, its own case LIVE ROOF.")
        form.addRow("f'c:", self._fc)
        form.addRow("Concrete unit weight:", self._gamma_c)
        form.addRow("Liquid unit weight:", self._gamma_w)
        form.addRow("Subgrade modulus:", self._ks)
        form.addRow("Allowable bearing qa:", self._qa)
        form.addRow("Bearing safety factor:", self._qa_fs)
        self._compression_only = QCheckBox("Compression-only springs")
        self._compression_only.setToolTip(
            "The springs under the slab let go where it lifts: each combination becomes a "
            "Newton case of its own. Not with the earthquake."
        )
        form.addRow(self._compression_only)
        form.addRow("Roof dead load:", self._roof_dead)
        self._gamma_s = number_field(18.0, minimum=0.0, maximum=100.0, step=0.5, suffix="kN/m³")
        self._gamma_s.setToolTip("Unit weight of the backfill above the ground water.")
        self._gamma_sat = number_field(20.0, minimum=0.0, maximum=100.0, step=0.5, suffix="kN/m³")
        self._gamma_sat.setToolTip(
            "Saturated unit weight of the backfill below the ground water (its buoyant weight "
            "is this less 9.81)."
        )
        self._k0 = number_field(0.5, minimum=0.0, maximum=5.0, step=0.05)
        self._k0.setToolTip(
            "Lateral earth pressure coefficient. At rest (K0 = 1 - sin φ' for a normally "
            "consolidated soil) since the walls of a tank do not yield; take it from the "
            "geotechnical report."
        )
        self._surcharge = number_field(0.0, minimum=0.0, maximum=1e4, step=1.0, suffix="kN/m²")
        self._surcharge.setToolTip("Uniform load on the ground around the tank, times K0.")
        form.addRow("Roof live load:", self._roof_live)
        form.addRow("Soil unit weight:", self._gamma_s)
        form.addRow("Saturated soil unit weight:", self._gamma_sat)
        form.addRow("Earth pressure coefficient K0:", self._k0)
        self._flotation = number_field(1.25, minimum=1.0, maximum=5.0, step=0.05)
        self._flotation.setToolTip(
            "Least weight of the empty tank over the ground water uplift. ACI 350-20 gives no "
            "factor; 1.25 is a usual one in practice."
        )
        form.addRow("Surcharge:", self._surcharge)
        form.addRow("Flotation safety factor:", self._flotation)
        for field in (
            self._fc,
            self._gamma_c,
            self._gamma_w,
            self._ks,
            self._qa,
            self._qa_fs,
            self._roof_dead,
            self._roof_live,
            self._gamma_s,
            self._gamma_sat,
            self._k0,
            self._surcharge,
            self._flotation,
        ):
            field.valueChanged.connect(self._refresh_plan)
        self._qa.valueChanged.connect(self._refresh)
        self._compression_only.toggled.connect(self._refresh_plan)
        self._page_loads = page

    def _build_seismic_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._plan_error
        page.setTitle("Earthquake")
        page.setSubTitle(
            "ACI 350.3-20: impulsive and convective liquid, wall and roof inertia, "
            "vertical acceleration, earth pressure of Chapter 8."
        )
        form = QFormLayout(page)
        self._seismic = QCheckBox("Earthquake (ACI 350.3-20)")
        self._seismic.setToolTip(
            "Adds the cases EQ X/Y IMPULSIVE and CONVECTIVE, the combinations EQ V, EQ X and "
            "EQ Y (square root of the sum of the squares, 5.3.2) and the strength "
            "combinations of ACI 350-20 9.2.1 with E."
        )
        self._sds = number_field(1.0, minimum=0.01, maximum=5.0, step=0.05, suffix="g")
        self._sds.setToolTip(
            "Design spectral acceleration at short periods SDS (ASCE 7-16 11.4.5)."
        )
        self._sd1 = number_field(0.6, minimum=0.01, maximum=5.0, step=0.05, suffix="g")
        self._sd1.setToolTip("Design spectral acceleration at 1 s SD1 (ASCE 7-16 11.4.5).")
        self._tl = number_field(8.0, minimum=1.0, maximum=20.0, step=1.0, suffix="s")
        self._tl.setToolTip("Long-period transition period TL (ASCE 7-16 Figs. 22-14 to 22-17).")
        self._category = QComboBox()
        for category, factor in IMPORTANCE.items():
            self._category.addItem(f"{category}  (I = {format_number(factor)})", category)
        self._category.setCurrentIndex(2)
        self._category.setToolTip("Risk category; the importance factor I of Table 4.1.1a.")
        self._structure = QComboBox()
        for key, (on_grade, buried, _rc) in RESPONSE_MODIFICATION.items():
            self._structure.addItem(
                tr(key.capitalize())
                + f"  (Ri = {format_number(on_grade)} / {format_number(buried)})",
                key,
            )
        self._structure.setCurrentIndex(1)
        self._structure.setToolTip(
            "Base of the walls, for Ri of Table 4.1.1b (on grade / buried); Rc = 1.0."
        )
        self._vertical = number_field(
            MIN_VERTICAL_RATIO, minimum=MIN_VERTICAL_RATIO, maximum=2.0, step=0.05
        )
        self._vertical.setToolTip(
            "Ratio b of the vertical to the horizontal acceleration, at least 2/3 (4.1.4)."
        )
        self._kh = number_field(0.0, minimum=0.0, maximum=1e9, step=1000.0, suffix="kN/m³")
        self._kh.setToolTip(
            "Horizontal subgrade modulus under the bottom slab (X and Y); 0 takes the vertical one."
        )
        form.addRow(self._seismic)
        form.addRow("SDS:", self._sds)
        form.addRow("SD1:", self._sd1)
        form.addRow("TL:", self._tl)
        form.addRow("Risk category:", self._category)
        form.addRow("Structure:", self._structure)
        form.addRow("Vertical acceleration ratio b:", self._vertical)
        form.addRow("Horizontal subgrade modulus:", self._kh)
        self._flexible = QCheckBox("Flexible walls: period Ti of R9.2.4")
        self._flexible.setToolTip(
            "Open rectangular tank: Ti of cantilever walls fixed at the base (R9.2.4), and "
            "Ci of 9.4.1 from it; otherwise the walls are rigid, Ci = SDS."
        )
        self._interpolate = QCheckBox("Partially buried: interpolate Ri")
        self._interpolate.setToolTip(
            "Table 4.1.1b footnote: Ri linear between on grade and buried, by the part of "
            "the liquid depth below the ground; otherwise the on-grade Ri."
        )
        self._yielding = QCheckBox("Walls yield (active earth pressure)")
        self._yielding.setToolTip(
            "Chapter 8: the earthquake's earth pressure of a wall that moves enough for "
            "the active pressure, 3/8 of the at-rest one (R8.1a); otherwise R8.1b."
        )
        form.addRow(self._flexible)
        form.addRow(self._interpolate)
        form.addRow(self._yielding)
        self._loads_summary = QLabel()
        form.addRow(closing_note(self._loads_summary))
        self._seismic.toggled.connect(self._refresh)
        for box in (self._flexible, self._interpolate, self._yielding):
            box.toggled.connect(self._refresh_plan)
        for field in (self._sds, self._sd1, self._tl, self._vertical, self._kh):
            field.valueChanged.connect(self._refresh_plan)
        for combo in (self._category, self._structure):
            combo.currentIndexChanged.connect(self._refresh_plan)
        self._page_seismic = page

    # ── behaviour ───────────────────────────────────────────────────
    def _circular(self) -> bool:
        return bool(self._shape.currentData() == "circular")

    def _refresh(self, *_args: object) -> None:
        covered = self._covered.isChecked()
        self._roof.setEnabled(covered)
        circular = self._circular()
        form = self._geometry_form
        form.setRowVisible(self._diameter, circular)
        rectangular: tuple[QWidget, ...] = (
            self._length,
            self._width,
            self._cells_x,
            self._cells_y,
            self._partitions_x,
            self._partitions_y,
            self._partial,
            self._partition,
            self._toe,
            self._buttresses,
            self._buttress_thickness,
            self._buttress_projection,
            self._buttress_spacing,
            self._roof_beams,
            self._roof_beam_width,
            self._roof_beam_depth,
            self._roof_beam_spacing,
        )
        for row in rectangular:
            form.setRowVisible(row, not circular)
        fins = self._buttresses.isChecked()
        for row in (self._buttress_thickness, self._buttress_projection, self._buttress_spacing):
            row.setEnabled(fins)
        for edit, spin in (
            (self._partitions_x, self._cells_x),
            (self._partitions_y, self._cells_y),
        ):
            try:
                given = partition_positions(edit.text())
            except ConcreteTankError:
                given = ()
            spin.setEnabled(not given)
            if given and spin.value() != len(given) + 1:
                spin.blockSignals(True)
                spin.setValue(min(len(given) + 1, spin.maximum()))
                spin.blockSignals(False)
        multicell = self._cells_x.value() * self._cells_y.value() > 1
        self._partition.setEnabled(multicell or bool(self._partial.text().strip()))
        self._roof_beams.setEnabled(covered)
        beams = covered and bool(self._roof_beams.currentData())
        for row in (self._roof_beam_width, self._roof_beam_depth, self._roof_beam_spacing):
            row.setEnabled(beams)
        if hasattr(self, "_seismic"):
            from_qa = self._qa.value() > 0.0
            self._ks.setEnabled(not from_qa)
            self._qa_fs.setEnabled(from_qa)
            self._roof_dead.setEnabled(covered)
            self._roof_live.setEnabled(covered)
            buried = self._backfill.value() > 0.0
            self._flotation.setEnabled(self._groundwater.value() > 0.0)
            for field in (self._gamma_s, self._gamma_sat, self._k0, self._surcharge):
                field.setEnabled(buried)
            on = self._seismic.isChecked()
            widgets: tuple[QWidget, ...] = (
                self._sds,
                self._sd1,
                self._tl,
                self._category,
                self._structure,
                self._vertical,
                self._kh,
            )
            for control in widgets:
                control.setEnabled(on)
            self._flexible.setEnabled(on and not covered and not circular)
            depth = self._depth.value()
            self._interpolate.setEnabled(on and 0.0 < self._backfill.value() < depth)
            self._yielding.setEnabled(on and buried)
        try:
            spec = self.spec()
            spec.check()
        except ConcreteTankError as exc:
            self._error = str(exc)
            self._geometry_summary.setText(check_text(self._error))
            self._preview.set_tank(None)
        else:
            self._error = ""
            self._preview.set_tank(spec)
            self._geometry_summary.setText(
                tr(
                    "<b>{volume} m³</b> of liquid in {cells} cell(s), about {shells} shells."
                ).format(
                    volume=format_number(spec.capacity(self._metres)),
                    cells=spec.cells,
                    shells=spec.shell_count(),
                )
            )
        self._page_geometry.completeChanged.emit()
        self._refresh_plan()

    def _refresh_plan(self, *_args: object) -> None:
        """Plan the tank as the fields stand, when the last page is the one in sight."""
        if not hasattr(self, "_page_seismic"):
            return
        self._plan_error = ""
        text = ""
        if (
            self._planner is not None
            and not self._error
            and self.currentPage() is self._page_seismic
        ):
            planner = self._planner
            text, self._plan_error = self.dry_run(
                lambda: planner(self.spec(), self.loads()),
                self._plan_summary,
                cannot="Cannot create the tank:",
            )
        self._loads_summary.setText(text)
        self._page_seismic.completeChanged.emit()

    def _plan_summary(self, plan: ConcreteTankPlan) -> str:
        model = plan.model
        summary = plan.summary
        return "<br>".join(
            [
                tr(
                    "<b>{nodes}</b> joints, <b>{shells}</b> shells, <b>{cases}</b> new load "
                    "cases and <b>{combinations}</b> combinations."
                ).format(
                    nodes=len(model.nodes),
                    shells=summary.shells,
                    cases=len(model.cases),
                    combinations=len(model.combinations),
                ),
                tr("Concrete: {concrete} kN; liquid, every cell full: {liquid} kN.").format(
                    concrete=format_number(summary.concrete_weight),
                    liquid=format_number(summary.water_weight),
                ),
                tr("Ec = {ec} MPa.").format(ec=format_number(summary.ec)),
                *self._modulus_lines(),
                *self._flotation_lines(plan),
                *self._seismic_lines(plan),
                "<i>"
                + tr(
                    "Combinations of ACI 350-20 9.2.1, tank full and empty, with their "
                    "service ones: Design → Concrete Tank Reinforcement."
                )
                + "</i>",
            ]
        )

    def _modulus_lines(self) -> list[str]:
        loads = self.loads()
        if loads.allowable_bearing <= 0.0:
            return []
        return [
            tr("Subgrade modulus from qa (Bowles, 40 FS qa): {ks} kN/m³.").format(
                ks=format_number(loads.vertical_modulus)
            )
        ]

    @staticmethod
    def _flotation_lines(plan: ConcreteTankPlan) -> list[str]:
        summary = plan.summary
        if summary.uplift <= 0.0:
            return []
        line = tr(
            "Flotation, tank empty: weight {weight} kN, uplift {uplift} kN, ratio <b>{ratio}</b>."
        ).format(
            weight=format_number(summary.empty_weight),
            uplift=format_number(summary.uplift),
            ratio=format_number(summary.flotation_ratio),
        )
        verdict = (
            tr("<b>Below the flotation safety factor {factor}</b>: the empty tank floats.")
            if summary.floats
            else tr("At least the flotation safety factor {factor}.")
        ).format(factor=format_number(summary.flotation_required))
        return [f"{line} {verdict}"]

    @staticmethod
    def _seismic_lines(plan: ConcreteTankPlan) -> list[str]:
        seismic = plan.summary.seismic
        if seismic is None:
            return []
        lines = []
        for direction, f in seismic.forces.items():
            lines.append(
                tr(
                    "EQ {direction}, one cell: Ci = {ci}, Tc = {tc} s, Cc = {cc}, "
                    "Pi = {pi} kN, Pc = {pc} kN, base shear {v} kN."
                ).format(
                    direction=direction,
                    ci=format_number(f.ci),
                    tc=format_number(f.tc),
                    cc=format_number(f.cc),
                    pi=format_number(f.pi),
                    pc=format_number(f.pc),
                    v=format_number(f.base_shear),
                )
            )
        x, y = seismic.forces["X"], seismic.forces["Y"]
        if x is y and x.ti > 0.0:
            lines.append(tr("Ti = {ti} s (9.3.4).").format(ti=format_number(x.ti)))
        elif x is not y and x.ti > 0.0:
            lines.append(
                tr("Ti = {tx} s along X, {ty} s along Y (R9.2.4).").format(
                    tx=format_number(x.ti), ty=format_number(y.ti)
                )
            )
        if seismic.earth > 0.0:
            lines.append(
                tr(
                    "Earth pressure of the earthquake (Chapter 8): Peq = {peq} kN/m at "
                    "{height} m, on one side at a time."
                ).format(
                    peq=format_number(seismic.earth), height=format_number(seismic.earth_height)
                )
            )
        lines.append(
            tr("Ri = {ri}, Rc = {rc}, vertical acceleration ü_v = {uv} g.").format(
                ri=format_number(seismic.ri),
                rc=format_number(seismic.rc),
                uv=format_number(seismic.forces["X"].vertical_acceleration),
            )
        )
        return lines

    # ── results ─────────────────────────────────────────────────────
    def spec(self) -> ConcreteTankSpec | CircularTankSpec:
        """The tank the fields describe (checked when it is built)."""
        if self._circular():
            return CircularTankSpec(
                diameter=self._diameter.value(),
                wall_height=self._height.value(),
                water_depth=self._depth.value(),
                wall_thickness=self._wall.value(),
                bottom_thickness=self._bottom.value(),
                roof_thickness=self._roof.value() if self._covered.isChecked() else 0.0,
                mesh_size=self._mesh.value(),
                backfill_height=self._backfill.value(),
                groundwater_height=self._groundwater.value(),
            )
        return ConcreteTankSpec(
            length=self._length.value(),
            width=self._width.value(),
            wall_height=self._height.value(),
            water_depth=self._depth.value(),
            cells_x=self._cells_x.value(),
            cells_y=self._cells_y.value(),
            partitions_x=partition_positions(self._partitions_x.text()),
            partitions_y=partition_positions(self._partitions_y.text()),
            partial_partitions=parse_partial_partitions(self._partial.text()),
            wall_thickness=self._wall.value(),
            partition_thickness=self._partition.value(),
            bottom_thickness=self._bottom.value(),
            roof_thickness=self._roof.value() if self._covered.isChecked() else 0.0,
            mesh_size=self._mesh.value(),
            backfill_height=self._backfill.value(),
            groundwater_height=self._groundwater.value(),
            buttresses=self._buttresses.isChecked(),
            buttress_thickness=self._buttress_thickness.value(),
            buttress_projection=self._buttress_projection.value(),
            buttress_spacing=self._buttress_spacing.value(),
            slab_projection=self._toe.value(),
            roof_beams=self._roof_beams.currentData() if self._covered.isChecked() else "",
            roof_beam_width=self._roof_beam_width.value(),
            roof_beam_depth=self._roof_beam_depth.value(),
            roof_beam_spacing=self._roof_beam_spacing.value(),
        )

    def loads(self) -> ConcreteTankLoads:
        """The materials, the ground and the roof loads."""
        covered = self._covered.isChecked()
        return ConcreteTankLoads(
            fc=self._fc.value(),
            concrete_unit_weight=self._gamma_c.value(),
            water_unit_weight=self._gamma_w.value(),
            subgrade_modulus=self._ks.value(),
            allowable_bearing=self._qa.value(),
            bearing_safety_factor=self._qa_fs.value(),
            compression_only=self._compression_only.isChecked(),
            roof_dead=self._roof_dead.value() if covered else 0.0,
            roof_live=self._roof_live.value() if covered else 0.0,
            soil_unit_weight=self._gamma_s.value(),
            saturated_unit_weight=self._gamma_sat.value(),
            at_rest_coefficient=self._k0.value(),
            surcharge=self._surcharge.value(),
            flotation_safety_factor=self._flotation.value(),
            seismic=self.seismic(),
        )

    def seismic(self) -> ConcreteTankSeismic | None:
        """The earthquake of ACI 350.3-20, or None when it is off."""
        if not self._seismic.isChecked():
            return None
        return ConcreteTankSeismic(
            sds=self._sds.value(),
            sd1=self._sd1.value(),
            tl=self._tl.value(),
            importance=IMPORTANCE[self._category.currentData()],
            structure=self._structure.currentData(),
            vertical_ratio=self._vertical.value(),
            horizontal_subgrade_modulus=self._kh.value() or None,
            flexible_walls=self._flexible.isEnabled() and self._flexible.isChecked(),
            interpolate_ri=self._interpolate.isEnabled() and self._interpolate.isChecked(),
            yielding_walls=self._yielding.isEnabled() and self._yielding.isChecked(),
        )


__all__ = ["ConcreteTankPreview", "ConcreteTankWizard"]
