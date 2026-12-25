"""Sign wizard: a sign or billboard on one or two posts from a few numbers.

Three pages: the panel and its posts, the sections of the posts and of the
frame of the panel, and the wind with the design code that combines it. A
wireframe preview on the side follows every field.

Everything it builds comes from :mod:`opensees_studio.core.signs`; the wizard
is fields, the preview and their translation into a
:class:`~opensees_studio.core.signs.SignSpec`, a section choice and a
:class:`~opensees_studio.core.signs.SignLoads`. The caller plans and inserts the
result (``commands.generated``), so cancelling leaves nothing behind. Given a
``planner``, the last page plans the sign as the fields stand and shows the
wind cases the project would gain, or why it cannot be built.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QLabel, QSpinBox, QWidget

from opensees_studio.core.code_combinations import CODES
from opensees_studio.core.signs import (
    DEFAULT_PANEL_DEAD_KPA,
    DEFAULT_SIGN_SHAPES,
    SIGN_MEMBERS,
    SIGN_WIND_METHODS,
    Sign,
    SignError,
    SignLoads,
    SignPlan,
    SignSpec,
    SignWind,
    build_sign,
)
from opensees_studio.core.signs.plan import SIGN_GROUP_COLOURS
from opensees_studio.core.units import UnitSystem
from opensees_studio.core.warehouse import pressure_from_kpa
from opensees_studio.core.wind import ASCE7_EXPOSURES, RNC07_ROUGHNESS, RNC07_TOPOGRAPHY
from opensees_studio.views.dialogs.parametric_wizard import (
    CompletablePage,
    ParametricWizard,
    cannot_text,
    check_text,
    closing_note,
    number_field,
)
from opensees_studio.views.dialogs.wireframe_preview import WireframePreview
from opensees_studio.views.dialogs.wizard_sections import (
    DefineSections,
    chosen_section,
    define_sections_button,
    fill_section_combo,
    new_section_combo,
)
from opensees_studio.views.i18n import tr

#: What plans the sign the fields describe: ``(spec, sections, loads)``.
Planner = Callable[[SignSpec, Mapping[str, int | None], SignLoads], SignPlan]

#: Labels of :data:`opensees_studio.core.signs.SIGN_MEMBERS`.
SECTION_LABELS: dict[str, str] = {
    "post": "Posts",
    "rail": "Horizontal rails",
    "stud": "Vertical studs",
}

#: The codes whose combinations a sign can take: the wind and the dead load.
SIGN_CODES: tuple[str, ...] = ("asce7_lrfd", "asce7_asd", "rnc07", "nscm")

#: The code each wind method starts with.
CODE_FOR_METHOD: dict[str, str] = {"asce7": "asce7_lrfd", "rnc07": "rnc07"}

#: (label, shape key of ``SignWind.post_shape``).
POST_SHAPES: tuple[tuple[str, str], ...] = (("Round", "round"), ("Square", "square"))

#: RNC-07 Tabla 5: wind zones 1 to 3 (Managua is zone 1).
RNC07_ZONES: tuple[int, ...] = (1, 2, 3)


class SignPreview(WireframePreview):
    """An isometric wireframe of the sign: posts, rails and studs."""

    def set_sign(self, sign: Sign | None) -> None:
        """Draw ``sign``; None clears the preview."""
        if sign is None:
            self.clear()
            return
        self.set_members(
            sign.nodes, sign.elements, sign.members, SIGN_GROUP_COLOURS, origin=sign.spec.origin
        )


class SignWizard(ParametricWizard):
    """Collects a sign's panel, posts, sections, wind and design code."""

    def __init__(
        self,
        sections: list[Any],
        *,
        units: UnitSystem = UnitSystem.SI_M_N,
        planner: Planner | None = None,
        define_sections: DefineSections | None = None,
        parent: QWidget | None = None,
    ) -> None:
        preview = SignPreview()
        super().__init__(
            title="Sign Wizard", topic="define.sign", units=units, preview=preview, parent=parent
        )
        self._preview = preview
        self._sections = sections
        self._define_sections = define_sections
        self._planner = planner
        self._error = ""
        self._plan_error = ""
        self._build_geometry_page()
        self._build_sections_page()
        self._build_wind_page()
        self.add_pages((self._page_geometry, self._page_sections, self._page_wind))
        self._on_method_changed()
        self._refresh()
        self.currentIdChanged.connect(lambda _id: self._refresh_plan())
        self.resize(860, 640)

    # ── pages ───────────────────────────────────────────────────────
    def _build_geometry_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._error
        page.setTitle("Panel and posts")
        page.setSubTitle("The size of the panel, how high it stands, and what holds it up.")
        form = QFormLayout(page)
        self._width = self.length_field(6.0)
        self._height = self.length_field(3.0)
        self._clearance = self.length_field(4.0)
        self._clearance.setToolTip(
            "Height from the ground to the bottom of the panel (s is the panel's height, "
            "h the clearance plus the panel)."
        )
        self._posts = QComboBox()
        self._posts.addItem(tr("One post"), userData=1)
        self._posts.addItem(tr("Two posts"), userData=2)
        self._posts.setCurrentIndex(1)
        self._spacing = self.length_field(3.6)
        self._spacing.setToolTip("Distance between the two posts, under the panel.")
        self._offset = self.length_field(0.0, minimum=-1e9)
        self._offset.setToolTip(
            "Horizontal distance from the post to the centre of the panel: 0 centres it, "
            "half its width puts the post at one edge (a flag sign)."
        )
        self._rails = QSpinBox()
        self._rails.setRange(2, 50)
        self._rails.setValue(3)
        self._rails.setToolTip(
            "Horizontal members across the panel, the top and the bottom one included. "
            "They run through the posts and carry the wind of the panel."
        )
        self._studs = QSpinBox()
        self._studs.setRange(0, 50)
        self._studs.setValue(0)
        self._studs.setToolTip(
            "Vertical studs between the two at the edges of the panel, pinned to the rails."
        )
        form.addRow("Panel width:", self._width)
        form.addRow("Panel height:", self._height)
        form.addRow("Clearance under the panel:", self._clearance)
        form.addRow("Posts:", self._posts)
        form.addRow("Distance between posts:", self._spacing)
        form.addRow("Panel offset from the post:", self._offset)
        form.addRow("Rails:", self._rails)
        form.addRow("Studs between the edges:", self._studs)
        self._geometry_summary = QLabel()
        self._geometry_summary.setWordWrap(True)
        form.addRow(self._geometry_summary)
        self._geometry_form = form
        for field in (self._width, self._height, self._clearance, self._spacing, self._offset):
            field.valueChanged.connect(self._refresh)
        for spin in (self._rails, self._studs):
            spin.valueChanged.connect(self._refresh)
        self._posts.currentIndexChanged.connect(self._refresh)
        self._page_geometry = page

    def _build_sections_page(self) -> None:
        page = CompletablePage()
        page.setTitle("Sections")
        page.setSubTitle("One section for each kind of member.")
        form = QFormLayout(page)
        self._section_combos: dict[str, QComboBox] = {}
        for key in SIGN_MEMBERS:
            combo = new_section_combo(self._default_text(key), self._sections)
            combo.currentIndexChanged.connect(self._refresh_plan)
            self._section_combos[key] = combo
            form.addRow(tr(SECTION_LABELS[key]) + ":", combo)
        button = define_sections_button(self, self._define_sections, self.set_sections)
        if button is not None:
            form.addRow(button)
        note = QLabel(
            "<i>The sections that do not exist yet are created with the sign, as the same "
            "undoable step, from the AISC library. They are a starting point, not a design: "
            "run the steel check after the analysis.</i>"
        )
        form.addRow(closing_note(note))
        self._page_sections = page

    def _build_wind_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._plan_error
        page.setTitle("Wind and design code")
        page.setSubTitle("The wind on the panel and the posts, and the code that combines it.")
        form = QFormLayout(page)
        self._method = QComboBox()
        for key, label in SIGN_WIND_METHODS.items():
            self._method.addItem(label, userData=key)
        self._code = QComboBox()
        for key in SIGN_CODES:
            self._code.addItem(CODES[key].label, userData=key)
        self._speed = number_field(0.0, minimum=0.0, maximum=200.0, step=1.0, suffix="m/s")
        self._exposure = QComboBox()
        for key in ASCE7_EXPOSURES:
            self._exposure.addItem(key, userData=key)
        self._exposure.setCurrentIndex(max(0, self._exposure.findData("C")))
        self._exposure.setToolTip("ASCE 7-22 26.7: exposure category B, C or D.")
        self._kzt = number_field(1.0, minimum=0.01, maximum=10.0, step=0.05)
        self._kzt.setToolTip("ASCE 7-22 26.8: topographic factor Kzt, 1 on flat ground.")
        self._ke = number_field(1.0, minimum=0.01, maximum=2.0, step=0.01)
        self._ke.setToolTip("ASCE 7-22 Table 26.9-1: ground elevation factor Ke, 1 at sea level.")
        self._zone = QComboBox()
        for zone in RNC07_ZONES:
            self._zone.addItem(str(zone), userData=zone)
        self._zone.setToolTip("RNC-07 Art. 50, Table 5 and Figure 7: wind zone. Managua is zone 1.")
        self._group = QComboBox()
        for key in ("A", "B"):
            self._group.addItem(key, userData=key)
        self._group.setCurrentIndex(1)
        self._group.setToolTip("RNC-07 Table 5: group A (essential, 200 years) or B (50 years).")
        self._roughness = QComboBox()
        for key in RNC07_ROUGHNESS:
            self._roughness.addItem(key, userData=key)
        self._roughness.setCurrentIndex(max(0, self._roughness.findData("R2")))
        self._roughness.setToolTip("RNC-07 Art. 51, Table 6: terrain roughness R1 to R4.")
        self._topography = QComboBox()
        for key in RNC07_TOPOGRAPHY:
            self._topography.addItem(key, userData=key)
        self._topography.setCurrentIndex(max(0, self._topography.findData("T3")))
        self._topography.setToolTip("RNC-07 Art. 52, Table 7: local topography T1 to T5.")
        self._solidity = number_field(1.0, minimum=0.01, maximum=1.0, step=0.05)
        self._solidity.setToolTip(
            "Solid area of the panel over its gross area: 1 for a solid sign. ASCE 7-22 "
            "takes openings under 30 % (0.7 to 1) as a solid sign with the reduction "
            "1 - (1 - ε)^1.5 of Figure 29.3-1; RNC-07 Art. 54 takes it as Φ."
        )
        self._return_corner = number_field(0.0, minimum=0.0, maximum=10.0, step=0.1)
        self._return_corner.setToolTip(
            "ASCE 7-22 Figure 29.3-1: length of a return corner over the panel's "
            "height, Lr/s, for Case C. 0 for a flat sign."
        )
        self._post_width = self.length_field(0.22)
        self._post_width.setToolTip(
            "Width of a post facing the wind: its diameter, or the side of a square post. "
            "0 leaves the posts without wind."
        )
        self._post_shape = QComboBox()
        for label, _key in POST_SHAPES:
            self._post_shape.addItem(tr(label))
        self._panel_dead = self.pressure_field(DEFAULT_PANEL_DEAD_KPA)
        self._panel_dead.setToolTip(
            "Weight of the face, its frame and the lighting per area of panel, on the "
            "rails. The self weight of the members is already in the dead load case."
        )
        self._wind_on = QCheckBox("Create the wind load cases")
        self._wind_on.setChecked(True)

        for combo in (self._method, self._code):
            combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            combo.setMinimumContentsLength(22)
        form.addRow(self._wind_on)
        form.addRow("Wind method:", self._method)
        form.addRow("Wind speed:", self._speed)
        form.addRow("Exposure:", self._exposure)
        form.addRow("Topographic factor Kzt:", self._kzt)
        form.addRow("Ground elevation factor Ke:", self._ke)
        form.addRow("Wind zone:", self._zone)
        form.addRow("Group:", self._group)
        form.addRow("Terrain roughness:", self._roughness)
        form.addRow("Topography:", self._topography)
        form.addRow("Solidity of the panel:", self._solidity)
        form.addRow("Return corner Lr/s:", self._return_corner)
        form.addRow("Post width:", self._post_width)
        form.addRow("Post shape:", self._post_shape)
        form.addRow("Panel dead load:", self._panel_dead)
        form.addRow("Design code:", self._code)
        self._wind_summary = QLabel()
        self._wind_summary.setWordWrap(True)
        form.addRow(closing_note(self._wind_summary))
        self._wind_form = form
        self._method.currentIndexChanged.connect(self._on_method_changed)
        self._wind_on.toggled.connect(self._on_method_changed)
        for field in (
            self._speed,
            self._kzt,
            self._ke,
            self._solidity,
            self._return_corner,
            self._post_width,
            self._panel_dead,
        ):
            field.valueChanged.connect(self._refresh_plan)
        for combo in (
            self._exposure,
            self._zone,
            self._group,
            self._roughness,
            self._topography,
            self._post_shape,
            self._code,
        ):
            combo.currentIndexChanged.connect(self._refresh_plan)
        self._page_wind = page

    # ── behaviour ───────────────────────────────────────────────────
    @staticmethod
    def _default_text(key: str) -> str:
        return tr("Create {name}").format(name=DEFAULT_SIGN_SHAPES[key])

    def set_sections(self, sections: list[Any]) -> None:
        """Offer ``sections`` in the combo boxes, keeping what each one shows."""
        self._sections = sections
        for key, combo in self._section_combos.items():
            fill_section_combo(combo, self._default_text(key), sections)

    def _on_method_changed(self, *_args: object) -> None:
        method = str(self._method.currentData())
        asce = method == "asce7"
        speed = 0.0 if not asce else self._speed.value() or 50.0
        self._speed.blockSignals(True)
        self._speed.setValue(speed)
        self._speed.blockSignals(False)
        self._speed.setToolTip(
            tr("ASCE 7-22 Figure 26.5-1: basic wind speed V (3-s gust at 10 m).")
            if asce
            else tr(
                "RNC-07 Table 5: regional speed VR. 0 takes the value of the table for the "
                "zone and group."
            )
        )
        index = self._code.findData(CODE_FOR_METHOD[method])
        if index >= 0:
            self._code.blockSignals(True)
            self._code.setCurrentIndex(index)
            self._code.blockSignals(False)
        on = self._wind_on.isChecked()
        for widget, shown in (
            (self._exposure, asce),
            (self._kzt, asce),
            (self._ke, asce),
            (self._return_corner, asce),
            (self._zone, not asce),
            (self._group, not asce),
            (self._roughness, not asce),
            (self._topography, not asce),
        ):
            self._wind_form.setRowVisible(widget, shown)
        for widget in (
            self._method,
            self._speed,
            self._exposure,
            self._kzt,
            self._ke,
            self._return_corner,
            self._zone,
            self._group,
            self._roughness,
            self._topography,
            self._solidity,
            self._post_width,
            self._post_shape,
        ):
            widget.setEnabled(on)
        self._refresh_plan()

    def _refresh(self, *_args: object) -> None:
        two = self._posts.currentData() == 2
        self._geometry_form.setRowVisible(self._spacing, two)
        self._geometry_form.setRowVisible(self._offset, not two)
        try:
            spec = self.spec()
            sign = build_sign(spec, dict.fromkeys(SIGN_MEMBERS, 1))
        except SignError as exc:
            self._error = str(exc)
            self._geometry_summary.setText(check_text(self._error))
            self._preview.set_sign(None)
        else:
            self._error = ""
            self._preview.set_sign(sign)
            self._geometry_summary.setText(
                tr(
                    "Panel <b>{width} × {height} {unit}</b>, top <b>{top} {unit}</b> above "
                    "the ground: {nodes} joints, {elements} members."
                ).format(
                    width=f"{spec.panel_width:g}",
                    height=f"{spec.panel_height:g}",
                    top=f"{spec.top:g}",
                    unit=self._unit,
                    nodes=len(sign.nodes),
                    elements=len(sign.elements),
                )
            )
        self._page_geometry.completeChanged.emit()
        self._refresh_plan()

    def _refresh_plan(self, *_args: object) -> None:
        """Plan the sign as the fields stand, when the last page is the one in sight."""
        if not hasattr(self, "_page_wind"):
            return
        self._plan_error = ""
        text = ""
        try:
            loads = self.loads()
        except SignError as exc:
            self._plan_error = str(exc)
            text = check_text(self._plan_error)
        else:
            if (
                self._planner is not None
                and not self._error
                and self.currentPage() is self._page_wind
            ):
                try:
                    plan = self._planner(self.spec(), self.section_choice(), loads)
                except ValueError as exc:
                    self._plan_error = str(exc)
                    text = cannot_text("Cannot create the sign:", self._plan_error)
                else:
                    text = self._plan_summary(plan)
        self._wind_summary.setText(text)
        self._page_wind.completeChanged.emit()

    def _plan_summary(self, plan: SignPlan) -> str:
        model = plan.model
        lines = [
            tr(
                "<b>{nodes}</b> joints, <b>{elements}</b> members, <b>{cases}</b> new load "
                "cases and <b>{combinations}</b> combinations."
            ).format(
                nodes=len(model.nodes),
                elements=len(model.elements),
                cases=len(model.cases),
                combinations=len(model.combinations),
            )
        ]
        wind = [case.name for case in model.cases if case.name and case.name.startswith("Wind")]
        if wind:
            lines.append(tr("Wind cases: {names}.").format(names=", ".join(wind)))
        return "<br>".join(lines)

    # ── results ─────────────────────────────────────────────────────
    def spec(self) -> SignSpec:
        """The sign the fields describe.

        Raises:
            SignError: if they do not describe one.
        """
        two = self._posts.currentData() == 2
        return SignSpec(
            panel_width=self._width.value(),
            panel_height=self._height.value(),
            clearance=self._clearance.value(),
            posts=2 if two else 1,
            post_spacing=self._spacing.value() if two else 0.0,
            panel_offset=0.0 if two else self._offset.value(),
            rails=self._rails.value(),
            studs=self._studs.value(),
        )

    def section_choice(self) -> dict[str, int | None]:
        """Section id per member kind; None means "create the default one"."""
        return {key: chosen_section(combo) for key, combo in self._section_combos.items()}

    def wind(self) -> SignWind | None:
        """The wind the fields describe; None when no wind cases are wanted.

        Raises:
            SignError: if they do not describe one.
        """
        if not self._wind_on.isChecked():
            return None
        return SignWind(
            method=str(self._method.currentData()),
            speed=self._speed.value(),
            exposure=str(self._exposure.currentData()),
            kzt=self._kzt.value(),
            ke=self._ke.value(),
            zone=int(self._zone.currentData()),
            group=str(self._group.currentData()),
            roughness=str(self._roughness.currentData()),
            topography=str(self._topography.currentData()),
            solidity=self._solidity.value(),
            return_corner=self._return_corner.value(),
            post_width=self._post_width.value(),
            post_shape=POST_SHAPES[self._post_shape.currentIndex()][1],
        )

    def loads(self) -> SignLoads:
        """The panel's weight, the wind and the code.

        Raises:
            SignError: if the numbers do not describe them.
        """
        per_kpa = pressure_from_kpa(1.0, self._units)
        return SignLoads(
            code=str(self._code.currentData()),
            panel_dead=self._panel_dead.value() / per_kpa,
            wind=self.wind(),
        )


__all__ = ["SignPreview", "SignWizard"]
