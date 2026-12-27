"""What the viewport shows of the results: the views of the Display menu."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import QObject, QPoint, Qt
from PySide6.QtWidgets import QDockWidget, QLabel, QMessageBox, QWidget

from opensees_studio.core import (
    ResponseSpectrum,
    ResponseSpectrumCase,
    UnitConverter,
    UnitSystem,
)
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.labels import label_of
from opensees_studio.core.model_check import Finding
from opensees_studio.core.number_format import format_number
from opensees_studio.core.unverified import modules_of_case, modules_of_chapter
from opensees_studio.services.deformation import (
    DeformationSource,
    linear_static_auto_scale,
    modal_to_deformation,
    motion_to_deformation,
    peak_static_displacement,
    static_to_deformation,
)
from opensees_studio.services.element_diagrams import (
    ElementDiagramBundle,
    combine_element_bundles,
    element_diagram_bundle,
)
from opensees_studio.services.element_forces import ForceComponent, stale_pushover_note
from opensees_studio.services.element_forces import auto_scale as force_diagram_auto_scale
from opensees_studio.services.results import (
    BucklingResults,
    CombinationResults,
    InfluenceLineResults,
    ModalResults,
    PushoverResults,
    ResponseSpectrumResults,
    StaticResults,
    TransientResults,
)
from opensees_studio.services.shell_fields import shell_elements
from opensees_studio.services.transient_shapes import TransientShapes
from opensees_studio.viewmodels.results_session import ResultsSession
from opensees_studio.views.canvas3d import ModelCanvas
from opensees_studio.views.canvas3d.design_ratio_renderer import DesignRatioRenderer
from opensees_studio.views.canvas3d.diagram_renderer import DiagramRenderer
from opensees_studio.views.canvas3d.model_renderer import RendererMode
from opensees_studio.views.canvas3d.shell_contour_renderer import ShellContourRenderer
from opensees_studio.views.controllers.shell import Shell
from opensees_studio.views.dialogs import ElementDiagramWindow, InfluenceLineDialog
from opensees_studio.views.dialogs.design_sheet import DesignSheetWindow
from opensees_studio.views.dialogs.export_animation import ask_animation_options
from opensees_studio.views.docks import (
    DeformedShapeView,
    DesignRatioView,
    ForceDiagramView,
    HysteresisView,
    ModeShapeAnimator,
    PushoverCurveView,
    ResponseSpectrumView,
    ShellContourView,
    TimeHistoryView,
)
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.unverified_mark import short_mark


@dataclass
class _OpenView:
    """The view in the dock, and what it does when another case is chosen."""

    name: str
    #: What it shows, for the line that replaces it: "static cases and combinations".
    shows: str
    widget: QWidget
    supports: Callable[[object], bool]
    #: Show the results on screen now (called only when ``supports`` them).
    refresh: Callable[[], None]
    mode: str | None = None


#: Why there is no force diagram, said by the dialog and the greyed-out command.
FORCE_DIAGRAM_NEEDS = (
    "Run a static, staged, pushover or transient case, or show a load combination: a "
    "force diagram draws the member forces of one step. Modal, response spectrum and "
    "influence-line results have none to draw at a step."
)


class DisplayController(QObject):
    """The post-processing views and the dock each one opens.

    One view at a time: a deformed shape, a mode shape, a force diagram, shell
    contours, a time-history, hysteresis, pushover or response spectrum plot,
    the design ratios, a mechanism of Check Model. Each puts its panel in
    :attr:`dock` (replacing the previous one), draws on the focused viewport
    and names itself in the viewport's caption; Back to Model View takes all of
    it away. When another case is chosen the open view follows it
    (:meth:`results_changed`), or says in one line why it cannot show it.
    :attr:`mode` says what the canvas shows when the pointer and the
    right-click depend on it ("force", "deformed", "mode").

    ``results`` is the window's results session, and ``diagram``, ``contours``
    and ``ratios`` the overlays it draws on the main viewport. ``canvases``
    lists every viewport, the main one first (the caption goes on all of
    them), ``busy`` is the window's wait cursor and ``select_rows`` selects
    what a mechanism moves. A member diagram window can change the results on
    screen and the display units: ``results_for_key`` resolves its choice,
    ``show_results`` points the window at it, and ``display_units`` and
    ``set_display_units`` are the window's. ``step`` is the row of the case the
    View toolbar's step arrows are on and ``follow_steps`` makes a layer the one
    they re-draw (the force diagram does), or none.
    """

    def __init__(
        self,
        shell: Shell,
        *,
        results: ResultsSession,
        diagram: DiagramRenderer,
        contours: ShellContourRenderer,
        ratios: DesignRatioRenderer,
        canvases: Callable[[], Iterable[ModelCanvas]],
        busy: Callable[[str], AbstractContextManager[None]],
        select_rows: Callable[[Sequence[int], Sequence[int]], None],
        results_for_key: Callable[[str], object | None],
        show_results: Callable[[object], None],
        display_units: Callable[[], UnitSystem],
        set_display_units: Callable[[UnitSystem], None],
        step: Callable[[], int] = lambda: -1,
        follow_steps: Callable[[Callable[[int], None] | None], None] = lambda apply: None,
    ) -> None:
        super().__init__(shell.window)
        self._shell = shell
        self._vm = shell.vm
        self._window = shell.window
        self._results = results
        self._diagram = diagram
        self._contours = contours
        self._ratios = ratios
        self._canvases = canvases
        self._busy = busy
        self._select_rows = select_rows
        self._results_for_key = results_for_key
        self._show_results = show_results
        self._display_units = display_units
        self._set_display_units = set_display_units
        self._step = step
        self._follow_steps = follow_steps
        #: The active post-processing dock, or None in the model view.
        self.dock: QDockWidget | None = None
        #: "force", "deformed", "mode" or "ratios" while the canvas shows one of them.
        self.mode: str | None = None
        #: What the viewport is displaying ("Deformed Shape"), after the case name.
        self.title: str | None = None
        self._units_refresh: Callable[[], None] | None = None  # re-show the dock in new units
        self._view: _OpenView | None = None
        #: True while the open view cannot show the case on screen and says so.
        self._view_empty = False
        #: The open member diagram windows (right-click on a member of a force
        #: diagram or a deformed shape); they close with the view they belong to.
        self.member_windows: list[ElementDiagramWindow] = []
        #: The design report whose ratios are on the model (right-click a member
        #: for its calculation sheet), and the sheets open.
        self._ratio_report: Any = None
        self.sheet_windows: list[DesignSheetWindow] = []

    def refresh_units(self) -> bool:
        """Re-show the open view in the display units; False when none re-shows itself."""
        if self._units_refresh is None:
            return False
        self._units_refresh()
        return True

    def set_member_units(self, converter: UnitConverter) -> None:
        """Show the open member diagram windows in the display units."""
        for window in self.member_windows:
            window.set_units(converter)

    def set_title(self, title: str | None) -> None:
        """Say what the viewport draws ("Deformed Shape"), after the case's name."""
        self.title = title
        if self._results.latest is not None:
            self.set_caption(self._results.caption_for(self._vm.project, self._results.latest))

    def set_caption(self, text: str | None, *, case: bool = True) -> None:
        """Name what every viewport shows: ``Case: <text>``, then the open view's title.

        ``case=False`` writes ``text`` as it is (the design ratios are no case).
        """
        if text and case:
            text = tr("Case: {name}").format(name=text)
            if self._runs_marked_case():
                text = f"{text}  ·  {short_mark()}"
            if self.title:
                text = f"{text}  ·  {self.title}"
        for canvas in self._canvases():
            canvas.set_result_label(text)

    def _runs_marked_case(self) -> bool:
        """The case on screen is of a type not yet verified (buckling, IDA)."""
        project, case_id = self._vm.project, getattr(self._results.latest, "case_id", None)
        cases = project.analyses if project is not None else ()
        return any(c.id == case_id and modules_of_case(c.type) for c in cases)

    def _open_view(
        self,
        name: str,
        widget: QWidget,
        *,
        shows: str,
        supports: Callable[[object], bool],
        refresh: Callable[[], None],
    ) -> None:
        """Remember the view just put in the dock, for :meth:`results_changed`."""
        self._view = _OpenView(name, shows, widget, supports, refresh, self.mode)
        self._view_empty = False

    def results_changed(self) -> None:
        """Another case is on screen: the open view shows it, or says why it cannot."""
        view, dock = self._view, self.dock
        if view is None or dock is None:
            return
        results = self._results.latest
        if results is None or not view.supports(results):
            self._show_empty(view, dock)
            return
        if self._view_empty:
            self._put_in_dock(dock, view.widget)
            self._view_empty = False
            self.mode = view.mode
        view.refresh()

    def _show_empty(self, view: _OpenView, dock: QDockWidget) -> None:
        """One line instead of the view, and nothing of another case on the canvas."""
        if isinstance(view.widget, ModeShapeAnimator):
            view.widget.pause()
        self.mode = None
        self.set_title(None)
        self._diagram.clear()
        self._contours.clear()
        self._shell.canvas()._renderer.set_mode(RendererMode.MODEL)
        self._shell.canvas().render()
        case = self._results.caption_for(self._vm.project, self._results.latest)
        label = QLabel(
            tr("{view} shows {what}, not {case}.").format(
                view=tr(view.name), what=tr(view.shows), case=case.replace("  ·  ", " · ")
            )
        )
        label.setObjectName("emptyView")
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setMargin(8)
        # A short dock wraps the line: keep room for it instead of cutting it.
        label.setMinimumHeight(5 * label.fontMetrics().lineSpacing())
        self._put_in_dock(dock, label)
        self._view_empty = True

    @staticmethod
    def _put_in_dock(dock: QDockWidget, widget: QWidget) -> None:
        """Replace the dock's widget; the view behind a line stays the dock's child."""
        previous = dock.widget()
        if previous is widget:
            return
        dock.setWidget(widget)
        widget.show()
        if previous is not None:
            previous.hide()
            if previous.objectName() == "emptyView":
                previous.deleteLater()

    def register_units_refresh(
        self,
        view: Any,
        after: Callable[[], None] | None = None,
    ) -> None:
        """Remember how to re-show ``view`` when the display units change.

        ``view`` must expose ``set_units(UnitConverter)``; ``after`` re-applies
        whatever the dock draws (a diagram overlay, a deformed shape). The dock
        being torn down, or another project being opened, drops the callback.
        """
        project = self._vm.project

        def _refresh() -> None:
            if self.dock is None or self._vm.project is not project:
                return
            view.set_units(UnitConverter.of(project.meta))
            if after is not None:
                after()

        self._units_refresh = _refresh

    def show_deformed(self) -> None:
        """Display → Show Deformed Shape: the static result (or one bound of a combination)."""
        static = self._results.static()
        if static is None or self._vm.project is None:
            QMessageBox.information(
                self._window,
                "Deformed Shape",
                "Run a Static analysis or a load combination first (Display works on the "
                "latest results).",
            )
            return
        self.tear_down()
        suggested = linear_static_auto_scale(self._vm.project, static)
        view = DeformedShapeView(suggested_scale=suggested)
        view.show_bounds(self._results.is_envelope())
        dock = QDockWidget("Deformed Shape", self._window)
        dock.setWidget(view)
        self._window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self.dock = dock
        self.mode = "deformed"
        self.set_title("Deformed Shape")

        # The member curves integrate the moment diagrams: build the shape once
        # per result and let the slider only change its scale.
        shapes: list[tuple[object, str, DeformationSource]] = []

        def _apply(scale: float) -> None:
            bound = view.current_bound()
            current = self._results.static(bound)
            if current is None or self._vm.project is None:
                return
            results = self._results.latest
            if shapes and shapes[0][0] is results and shapes[0][1] == bound:
                src = shapes[0][2]
            else:
                # Span loads are read back from a case: not for a combination.
                src = static_to_deformation(
                    self._vm.project,
                    current,
                    span_loads=isinstance(results, StaticResults),
                )
                shapes[:] = [(results, bound, src)]
            self._shell.canvas()._renderer.set_mode(
                RendererMode.DEFORMED, replace(src, scale=scale)
            )
            self._shell.canvas().render()

        def _on_bound(bound: str) -> None:
            current = self._results.static(bound)
            if current is not None and self._vm.project is not None:
                view.set_peak_displacement(peak_static_displacement(self._vm.project, current))
            _apply(view.current_scale)

        view.scaleChanged.connect(_apply)
        view.boundChanged.connect(_on_bound)
        view.closed.connect(self.back_to_model)
        view.set_units(UnitConverter.of(self._vm.project.meta))
        view.set_peak_displacement(peak_static_displacement(self._vm.project, static))
        _apply(suggested)  # initial frame at the suggested scale
        self.register_units_refresh(view, after=lambda: _apply(view.current_scale))

        def _refresh() -> None:
            current = self._results.static()
            if current is None or self._vm.project is None:
                return
            view.show_bounds(self._results.is_envelope())
            self.set_title("Deformed Shape")
            view.set_peak_displacement(peak_static_displacement(self._vm.project, current))
            view.set_suggested(linear_static_auto_scale(self._vm.project, current))

        self._open_view(
            "Deformed Shape",
            view,
            shows="static cases and load combinations",
            supports=lambda results: isinstance(results, StaticResults | CombinationResults),
            refresh=_refresh,
        )

    def show_mode_shape(self) -> None:
        """Display → Animate Mode Shape: the modal or buckling result on screen, one mode at a time."""
        latest = self._results.latest
        if not isinstance(latest, ModalResults | BucklingResults) or self._vm.project is None:
            QMessageBox.information(
                self._window,
                "Mode Shape",
                "Run a Modal or Buckling analysis first.",
            )
            return
        self.tear_down()
        if isinstance(latest, BucklingResults):
            factors = [float(f) for f in latest.load_factors]
            labels = [
                tr("Mode {n}  —  λ = {factor}").format(n=i + 1, factor=format_number(f))
                for i, f in enumerate(factors)
            ]
            animator = ModeShapeAnimator(
                len(factors), [], labels=labels, title=tr("Buckled Shape Animator")
            )
        else:
            n_modes = len(latest.eigenvalues)
            freqs = list(latest.frequencies)
            animator = ModeShapeAnimator(n_modes, freqs)
        dock = QDockWidget("Mode Shape Animator", self._window)
        dock.setWidget(animator)
        self._window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self.dock = dock
        self.mode = "mode"

        def _apply(mode: int, scale: float, phase: float) -> None:
            if not isinstance(self._results.latest, ModalResults | BucklingResults):
                return
            self.set_title(f"Mode Shape {mode + 1}")
            src = modal_to_deformation(
                self._vm.project, self._results.latest, mode=mode, scale=scale, phase=phase
            )
            self._shell.canvas()._renderer.set_mode(RendererMode.MODAL, src)
            self._shell.canvas().render()

        animator.frameChanged.connect(_apply)
        animator.closed.connect(self.back_to_model)
        animator.exportRequested.connect(
            lambda: self._export_mode_shape(animator, _apply),
        )
        # Another modal case has its own modes and frequencies: open it anew.
        self._open_view(
            "Mode Shape Animator",
            animator,
            shows="modal cases",
            supports=lambda results: isinstance(results, ModalResults),
            refresh=self.show_mode_shape,
        )
        animator.show_frame()  # draw the first mode, not the model, until it plays

    def _mode_frequencies(self) -> list[float]:
        """The frequencies (Hz) of the modal case on screen."""
        results = self._results.latest
        return [float(f) for f in results.frequencies] if isinstance(results, ModalResults) else []

    def _export_mode_shape(self, animator, apply_callable) -> None:  # type: ignore[no-untyped-def]
        """Capture one period of the current mode shape to MP4/GIF.

        Runs synchronously on the main thread — typically <10s for a
        100-node model. We deliberately don't push this to a QThread
        because the off-screen renderer must be touched from the GUI
        thread (VTK's Qt-backed render window isn't thread-safe).
        """
        from PySide6.QtWidgets import QFileDialog

        path, _sel = QFileDialog.getSaveFileName(
            self._window,
            "Export Mode Shape Animation",
            f"mode_{animator.current_mode() + 1}.mp4",
            "MP4 Video (*.mp4);;GIF Animation (*.gif);;WebM Video (*.webm)",
        )
        if not path:
            return

        from opensees_studio.services.animation_export import export_mode_shape_video

        mode = animator.current_mode()
        scale = animator.current_scale()

        canvas = self._shell.canvas()
        periods = [1.0 / f if f > 0.0 else 0.0 for f in self._mode_frequencies()]
        period = periods[mode] if mode < len(periods) else 0.0
        n_frames, frame = 60, 0

        def set_phase(phase: float) -> None:
            nonlocal frame
            canvas.set_frame_note(
                tr("Scale {scale} · t = {time} s").format(
                    scale=f"{scale:.4g}", time=f"{period * frame / n_frames:.4f}"
                )
            )
            frame += 1
            apply_callable(mode, scale, phase)

        try:
            self._shell.log(f"Exporting mode {mode + 1} animation → {path} …")
            with self._fixed_view(canvas):
                export_mode_shape_video(
                    canvas,
                    set_phase,
                    Path(path),
                    n_frames=n_frames,
                    fps=30,
                    progress=lambda i, n: self._window.statusBar().showMessage(
                        f"Exporting frame {i}/{n}",
                    ),
                )
            self._window.statusBar().clearMessage()
            self._shell.log(f"Export complete: {path}")
        except Exception as exc:
            QMessageBox.critical(
                self._window,
                "Export failed",
                f"Could not write the animation:\n\n{exc}\n\n"
                "MP4 export requires FFmpeg via imageio. Try .gif as a fallback.",
            )

    def show_force_diagram(self) -> None:
        """Display → Show Force Diagram: N, V, M or T along the line elements.

        A static, staged, pushover or transient case is drawn at the row the step
        arrows of the View toolbar are on (the last one when the diagram opens), and
        the diagram follows them; a combination has one row.
        """
        if self._results.force_results() is None or self._vm.project is None:
            QMessageBox.information(
                self._window,
                "Force Diagram",
                FORCE_DIAGRAM_NEEDS,
            )
            return
        if self._results.is_envelope():
            self._shell.log(
                "The force diagram draws both bounds of the combination: the maximum and the "
                "minimum diagram, labelled at their extreme values."
            )
        self.tear_down()
        # The diagram follows the step arrows, from the last row of the case.
        self._follow_steps(lambda _step: _render(view.current_component(), view.current_scale))

        # Pick the component with the largest abs_max as the initial choice
        # so the user sees something even if N (the default) happens to be
        # zero (cantilever bending case, etc.).
        best_comp, best_data = self._best_initial_component()
        suggested = force_diagram_auto_scale(self._vm.project, best_data)

        view = ForceDiagramView(suggested_scale=suggested)
        # Sync the picker to the auto-chosen best component WITHOUT firing
        # signals (we'll emit a single render below).
        view._component.blockSignals(True)
        idx = view._component.findData(best_comp)
        if idx >= 0:
            view._component.setCurrentIndex(idx)
        view._component.blockSignals(False)

        dock = QDockWidget("Force Diagram", self._window)
        dock.setWidget(view)
        self._window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self.dock = dock
        self.mode = "force"

        def _render(component: ForceComponent, scale: float) -> None:
            if self._results.force_results() is None:
                return
            self.set_title(f"Force Diagram {component.name}")
            data = self._results.diagram_data(self._vm.project, component, self._step())
            if data.element_ids.size == 0:
                self._shell.log(
                    f"Nothing to draw for {component.name}: a force diagram runs "
                    "between the two ends of a line element, and no such element "
                    "returned forces (shells and quads have no ends)."
                )
            view.set_note(stale_pushover_note(self._vm.project, self._results.force_results()))
            self._diagram.render(self._vm.project, data, scale)
            self._shell.canvas().render()

        def _on_component_changed(component: ForceComponent) -> None:
            # Recompute the suggested scale for the new component and push
            # it back into the view, which will re-emit `changed`.
            data = self._results.diagram_data(self._vm.project, component, self._step())
            new_scale = force_diagram_auto_scale(self._vm.project, data)
            view.set_scale_base(new_scale)

        view.componentChanged.connect(_on_component_changed)
        view.changed.connect(_render)
        view.closed.connect(self.back_to_model)
        view.set_units(UnitConverter.of(self._vm.project.meta))

        # Force the first render now that everything is wired.
        view._emit_changed()
        self.register_units_refresh(
            view,
            after=lambda: _render(view.current_component(), view.current_scale),
        )
        self._open_view(
            "Force Diagram",
            view,
            shows="static, staged, pushover and transient cases and load combinations",
            supports=lambda results: isinstance(
                results, StaticResults | CombinationResults | PushoverResults | TransientResults
            ),
            refresh=lambda: _on_component_changed(view.current_component()),
        )

    def _best_initial_component(self):
        """Return the (component, data) pair with the largest |force|.

        Used when first opening the diagram dock so we don't show an empty
        diagram for cases where the default component happens to be zero.
        """
        best_comp = ForceComponent.N
        best_data = self._results.diagram_data(self._vm.project, ForceComponent.N, self._step())
        best_max = best_data.abs_max
        for comp in (
            ForceComponent.V2,
            ForceComponent.V3,
            ForceComponent.M2,
            ForceComponent.M3,
            ForceComponent.T,
        ):
            d = self._results.diagram_data(self._vm.project, comp, self._step())
            if d.abs_max > best_max:
                best_max, best_comp, best_data = d.abs_max, comp, d
        return best_comp, best_data

    def shell_contours(self) -> None:
        """Display → Show Shell Contours: colour the shell faces by a field.

        The dock is the control; the canvas overlay is the renderer, and the two
        talk through `ShellContourView.changed`. The scale box starts at 0 (the
        undeformed model) because a force or moment contour is read on the
        geometry it belongs to, and warping is what makes a deformation contour
        legible.
        """
        static = self._results.static()
        if static is None or self._vm.project is None:
            QMessageBox.information(
                self._window,
                "Shell Contours",
                "Run a Static analysis first: the contour shows its displacements and "
                "its shell section resultants.",
            )
            return
        if not shell_elements(self._vm.project):
            QMessageBox.information(
                self._window,
                "Shell Contours",
                "This model has no shell elements. A contour paints shell faces "
                "(ShellMITC4 or quad elements).",
            )
            return

        self.tear_down()
        if self._results.is_envelope():
            self._shell.log(
                "Shell contours paint one value per face: they show the maximum bound of "
                "the combination."
            )
        view = ShellContourView(n_steps=static.n_steps)
        dock = QDockWidget("Shell Contours", self._window)
        dock.setWidget(view)
        self._window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        dock.resize(700, 500)
        self.dock = dock

        def _render(field_key: str, step: int, scale: float, directions: bool) -> None:
            current = self._results.static()
            if current is None or self._vm.project is None:
                return
            self._contours.render(
                self._vm.project,
                current,
                field_key,
                step=step,
                scale=scale,
                show_directions=directions,
                units=view.target_units,
            )
            self._shell.canvas().render()

        view.changed.connect(_render)
        view.closed.connect(self.back_to_model)
        view.set_units(UnitConverter.of(self._vm.project.meta))
        # The colour bar carries a unit, so a display-unit change repaints.
        view.unitsChanged.connect(
            lambda: _render(
                view.current_field(),
                view.current_step(),
                view.current_scale(),
                view.directions_wanted(),
            ),
        )
        view._field.setFocus()
        view.emit_changed()
        self.register_units_refresh(view)

        def _refresh() -> None:
            field, scale = view._field.currentIndex(), view.current_scale()
            self.shell_contours()  # another case has its own steps
            reopened = self.dock.widget() if self.dock is not None else None
            if isinstance(reopened, ShellContourView) and reopened is not view:
                reopened._field.setCurrentIndex(field)
                reopened._scale.setValue(scale)
                reopened.emit_changed()

        self._open_view(
            "Shell Contours",
            view,
            shows="static cases and load combinations",
            supports=lambda results: isinstance(results, StaticResults | CombinationResults),
            refresh=_refresh,
        )

    def show_time_history(self) -> None:
        """Display → Time-History Plot: a response of the transient result against time."""
        if not isinstance(self._results.latest, TransientResults) or self._vm.project is None:
            QMessageBox.information(
                self._window,
                "Time-History Plot",
                "Run a Transient (time-history) analysis first.",
            )
            return
        self.tear_down()
        view = TimeHistoryView()
        view.set_results(self._results.latest)
        view.set_available_nodes([n.id for n in self._vm.project.nodes])
        dock = QDockWidget("Time-History Plot", self._window)
        dock.setWidget(view)
        self._window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        # Plotter docks deserve more space than the slim deformed-shape panel.
        dock.resize(700, 500)
        self.dock = dock
        view.closed.connect(self.back_to_model)
        view.set_units(UnitConverter.of(self._vm.project.meta))
        self.register_units_refresh(view)
        self._open_view(
            "Time-History Plot",
            view,
            shows="transient cases",
            supports=lambda results: isinstance(results, TransientResults),
            refresh=lambda: view.switch_results(cast(TransientResults, self._results.latest)),
        )

    def export_th_animation(self) -> None:
        """Export the deformed shape evolution over a transient analysis."""
        if not isinstance(self._results.latest, TransientResults) or self._vm.project is None:
            QMessageBox.information(
                self._window,
                "Export Time-History Animation",
                "Run a Transient (time-history) analysis first.",
            )
            return
        from PySide6.QtWidgets import QFileDialog

        from opensees_studio.services.animation_export import export_time_history_video

        results = self._results.latest
        if results.n_steps < 1:
            QMessageBox.information(
                self._window,
                "Export Time-History Animation",
                "The transient run completed no steps, so there is nothing to animate.",
            )
            return
        shapes = TransientShapes(self._vm.project, results)
        options = ask_animation_options(shapes, self._window)
        if options is None:
            return

        path, _ = QFileDialog.getSaveFileName(
            self._window,
            "Export Time-History Animation",
            f"timehistory_{results.case_name}.mp4",
            "MP4 Video (*.mp4);;GIF Animation (*.gif);;WebM Video (*.webm)",
        )
        if not path:
            return

        canvas = self._shell.canvas()

        def set_step(step: int) -> None:
            canvas._renderer.set_mode(RendererMode.DEFORMED, shapes.at_step(step, options.scale))
            canvas.set_frame_note(
                tr("Scale {scale} · t = {time} s").format(
                    scale=f"{options.scale:.4g}", time=f"{shapes.time[step]:.2f}"
                )
            )

        try:
            self._shell.log(f"Exporting time-history animation → {path} …")
            with self._busy("Exporting animation…"), self._fixed_view(canvas):
                export_time_history_video(
                    canvas,
                    set_step,
                    Path(path),
                    results.n_steps,
                    fps=30,
                    steps=options.steps,
                    progress=lambda i, n: self._window.statusBar().showMessage(
                        f"Exporting frame {i}/{n}",
                    ),
                )
            self._window.statusBar().clearMessage()
            self._shell.log(
                f"Export complete: {path} (deformation scale {options.scale:.4g} in every frame)"
            )
        except Exception as exc:
            QMessageBox.critical(
                self._window,
                "Export failed",
                f"Could not write the animation:\n\n{exc}\n\n"
                "MP4 export requires FFmpeg via imageio. Try .gif as a fallback.",
            )

    @contextmanager
    def _fixed_view(self, canvas: ModelCanvas) -> Iterator[None]:
        """The frames of a video share the camera and the axes; the view comes back after.

        Each frame only moves the drawn points, so nothing here re-fits the camera;
        putting it back at the end covers what a listener might have done, and the
        frame note and the last deformation do not stay on the viewport.
        """
        renderer = canvas._renderer
        mode, deformation = renderer.mode, renderer.deformation
        camera = canvas.camera_position
        try:
            yield
        finally:
            canvas.set_frame_note(None)
            renderer.set_mode(mode, deformation)
            canvas.camera_position = camera
            canvas.render()

    def show_hysteresis(self) -> None:
        """Display → Hysteresis Plot: one response of the transient result against another."""
        if not isinstance(self._results.latest, TransientResults) or self._vm.project is None:
            QMessageBox.information(
                self._window,
                "Hysteresis Plot",
                "Run a Transient (time-history) analysis first.",
            )
            return
        self.tear_down()
        view = HysteresisView()
        view.set_results(self._results.latest)
        view.set_available_nodes([n.id for n in self._vm.project.nodes])
        view.set_available_elements([e.id for e in self._vm.project.elements])
        dock = QDockWidget("Hysteresis Plot", self._window)
        dock.setWidget(view)
        self._window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        dock.resize(700, 500)
        self.dock = dock
        view.closed.connect(self.back_to_model)
        view.set_units(UnitConverter.of(self._vm.project.meta))
        self.register_units_refresh(view)
        self._open_view(
            "Hysteresis Plot",
            view,
            shows="transient cases",
            supports=lambda results: isinstance(results, TransientResults),
            refresh=lambda: view.switch_results(cast(TransientResults, self._results.latest)),
        )

    def show_pushover(self) -> None:
        """Display → Show Pushover Curve."""
        if not isinstance(self._results.latest, PushoverResults):
            QMessageBox.information(
                self._window,
                "Pushover Curve",
                "Run a Pushover analysis first.",
            )
            return
        self.tear_down()
        # Plot axes follow the project's units and ndf so a kip-in / ndf=3
        # Moment-Curvature model shows "in" / "kip·in" (or "1/in") rather than
        # hard-coded SI m / N. The display conversion is applied by the view.
        units = self._vm.project.meta.units if self._vm.project is not None else UnitSystem.SI_M_N
        display = self._vm.project.meta.display_units if self._vm.project is not None else None
        ndf = self._vm.project.ndf if self._vm.project is not None else 6
        view = PushoverCurveView(units=units, ndf=ndf, display_units=display)
        view.set_results(self._results.latest)
        dock = QDockWidget("Pushover Curve", self._window)
        dock.setWidget(view)
        self._window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        dock.resize(700, 500)
        self.dock = dock
        view.closed.connect(self.back_to_model)
        self.register_units_refresh(view)
        self._open_view(
            "Pushover Curve",
            view,
            shows="pushover cases",
            supports=lambda results: isinstance(results, PushoverResults),
            refresh=lambda: view.set_results(cast(PushoverResults, self._results.latest)),
        )

    def show_response_spectrum(self) -> None:
        """Display → Show Response Spectrum: the spectrum and the modes on it."""
        if (
            not isinstance(self._results.latest, ResponseSpectrumResults)
            or self._vm.project is None
        ):
            QMessageBox.information(
                self._window,
                "Response Spectrum",
                "Run a Response-Spectrum analysis first.",
            )
            return
        self.tear_down()
        view = ResponseSpectrumView()
        spectra = self._spectra_on_screen()
        view.set_results(self._results.latest, spectra[0], spectra[1:])
        dock = QDockWidget("Response Spectrum", self._window)
        dock.setWidget(view)
        self._window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        dock.resize(800, 600)
        self.dock = dock
        view.closed.connect(self.back_to_model)
        view.set_units(UnitConverter.of(self._vm.project.meta))
        self.register_units_refresh(view)
        self._open_view(
            "Response Spectrum",
            view,
            shows="response spectrum cases",
            supports=lambda results: isinstance(results, ResponseSpectrumResults),
            refresh=lambda: view.set_results(
                cast(ResponseSpectrumResults, self._results.latest),
                *self._spectra_split(),
            ),
        )

    def _spectra_on_screen(self) -> list[ResponseSpectrum | None]:
        """The spectra the case on screen refers to, one per direction, for the plot: the
        curve the modes were read from, scale factor included."""
        project, results = self._vm.project, self._results.latest
        if project is None or not isinstance(results, ResponseSpectrumResults):
            return [None]
        case = next((c for c in project.analyses if c.id == results.case_id), None)
        if not isinstance(case, ResponseSpectrumCase):
            return [None]
        by_id = {s.id: s for s in project.spectra}
        spectra: list[ResponseSpectrum | None] = []
        for item in case.all_directions():
            spectrum = by_id.get(item.spectrum_id)
            if spectrum is not None and item.scale_factor != 1.0:
                scaled = [a * item.scale_factor for a in spectrum.accelerations]
                spectrum = spectrum.model_copy(update={"accelerations": scaled})
            spectra.append(spectrum)
        return spectra or [None]

    def _spectra_split(self) -> tuple[ResponseSpectrum | None, list[ResponseSpectrum | None]]:
        """:meth:`_spectra_on_screen` as the first direction and the others."""
        spectra = self._spectra_on_screen()
        return spectra[0], spectra[1:]

    def influence_line(self) -> None:
        """Display → Influence Line: one response of the influence-line case on screen."""
        results = self._results.latest
        if not isinstance(results, InfluenceLineResults) or self._vm.project is None:
            QMessageBox.information(
                self._window,
                "Influence Line",
                "Run an influence-line case first (Analyze → Cases… → Add → InfluenceLine).",
            )
            return
        dialog = InfluenceLineDialog(self._vm.project, results, parent=self._window)
        dialog.exec()

    def design_ratios(
        self, report: Any, settings: DesignSettings, *, concrete: bool = False
    ) -> None:
        """The ratio overlay and its legend dock; Back to model clears both."""
        self.back_to_model()
        self.mode = "ratios"
        self._ratio_report = report
        self._ratios.render(self._vm.project, report.members, limit=settings.ratio_limit)
        view = DesignRatioView()
        if concrete:
            view.set_report(report, method="", limit=settings.ratio_limit, code=report.code)
        else:
            view.set_report(
                report, method=settings.method, limit=settings.ratio_limit, code=settings.code
            )
        dock = QDockWidget("Concrete Ratios" if concrete else "Steel Ratios", self._window)
        dock.setWidget(view)
        self._window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self.dock = dock
        failing = {m.element_id for m in report.failing}

        def _select_failing() -> None:
            self._shell.canvas().selection.set_selection(set(), failing)
            self._window.statusBar().showMessage(
                f"Selected {len(failing)} failing member(s).", 4000
            )

        view.selectFailing.connect(_select_failing)
        view.closed.connect(self.back_to_model)
        caption = (
            f"Concrete ratios · {report.code}"
            if concrete
            else f"Steel ratios · {settings.code} {settings.method}"
        )
        chapter = "Concrete frame members" if concrete else "Steel frame check"
        if modules_of_chapter(chapter, self._vm.project):
            caption = f"{caption}  ·  {short_mark()}"
        self.set_caption(caption, case=False)
        self._shell.canvas().render()

    def mechanism(self, finding: Finding) -> None:
        """Animate the free motions of a mechanism finding on the model."""
        project = self._vm.project
        if project is None or not finding.modes:
            return
        self.tear_down()
        modes = list(finding.modes)
        labels = [f"Motion {k}: {m.kind.replace('_', ' ')}" for k, m in enumerate(modes, 1)]
        animator = ModeShapeAnimator(
            len(modes), [0.0] * len(modes), labels=labels, title="Mechanism"
        )
        dock = QDockWidget("Mechanism", self._window)
        dock.setWidget(animator)
        self._window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self.dock = dock

        def _apply(mode: int, scale: float, phase: float) -> None:
            if not 0 <= mode < len(modes) or self._vm.project is None:
                return
            chosen = modes[mode]
            src = motion_to_deformation(self._vm.project, chosen.motion, scale=scale, phase=phase)
            self._shell.canvas()._renderer.set_mode(RendererMode.MODAL, src)
            self._select_rows(chosen.node_ids, chosen.element_ids)
            self._window.statusBar().showMessage(f"{chosen.description} {chosen.hint}")

        animator.frameChanged.connect(_apply)
        animator.closed.connect(self.back_to_model)
        animator._export_btn.hide()  # a mechanism is not a result to export
        _apply(0, 1.0, 1.0)
        self._shell.log("Mechanism: " + " ".join(m.description for m in modes))

    # ── the diagrams of one member, in a window of its own ───────────
    def open_member_at(self, pos: QPoint, canvas: ModelCanvas) -> bool:
        """Open the clicked member's window, or return False for the normal menu.

        The behaviour belongs to the post-processing views: without a force
        diagram or a deformed shape on screen the right-click stays what it
        always was. With the design ratios on the model the member's design
        calculation opens instead (:meth:`show_design_sheet`).
        """
        if self.mode == "ratios" and canvas is next(iter(self._canvases())):
            local = canvas.mapFromGlobal(pos)
            element_id = canvas.frame_element_at(local.x(), local.y())
            return element_id is not None and self.show_design_sheet(element_id) is not None
        if self.mode not in ("force", "deformed"):
            return False
        if canvas is not next(iter(self._canvases())):
            return False
        if self.mode == "force" and not self._diagram.is_drawn:
            return False
        project = self._vm.project
        if project is None or self._results.static() is None:
            return False
        local = canvas.mapFromGlobal(pos)
        element_id = canvas.frame_element_at(local.x(), local.y())
        if element_id is None:
            return False
        self.show_member(element_id)
        return True

    def show_design_sheet(self, element_id: int) -> DesignSheetWindow | None:
        """The design calculation of one member on Letter pages, or None if it was not checked."""
        from opensees_studio.services.calc_memory import member_sheet

        project = self._vm.project
        report = self._ratio_report
        member = next(
            (m for m in getattr(report, "members", []) if m.element_id == element_id), None
        )
        if project is None or member is None:
            return None

        def build(language: str) -> str:
            return member_sheet(project, member, language="es" if language == "es" else "en")

        for window in self.sheet_windows:
            if window.element_id == element_id:
                window.set_builder(build)
                window.show()
                window.raise_()
                window.activateWindow()
                return window
        window = DesignSheetWindow(
            element_id,
            build,
            language=current_language(),
            label=label_of(project, "element", element_id),
            project_name=project.meta.name,
            stem=self._vm.path.stem if self._vm.path is not None else "model",
            parent=self._window,
        )
        window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.sheet_windows.append(window)
        window.destroyed.connect(
            lambda _object=None, opened=window: self._forget_sheet_window(opened)
        )
        window.show()
        self._shell.log(f"Element {element_id}: opened its design calculation.")
        return window

    def _forget_sheet_window(self, window: DesignSheetWindow) -> None:
        if window in self.sheet_windows:
            self.sheet_windows.remove(window)

    def show_member(self, element_id: int) -> None:
        """Build and show the diagram window of one frame member."""
        bundle = self._member_bundle(element_id)
        project = self._vm.project
        if bundle is None or project is None:
            return
        converter = UnitConverter.of(project.meta)
        choices = self._results.member_choices(self._vm.project)
        current = self._results.current_key()
        for window in self.member_windows:
            if window.bundle.element_id == element_id:
                window.set_bundle(bundle, converter)
                window.set_result_choices(choices, current)
                window.show()
                window.raise_()
                window.activateWindow()
                return
        window = ElementDiagramWindow(bundle, converter, self._window)
        self.member_windows.append(window)
        window.set_result_choices(choices, current)
        window.resultChanged.connect(
            lambda key, opened=window: self._on_member_result_changed(opened, key)
        )
        window.unitsChanged.connect(self._on_member_units_changed)
        window.destroyed.connect(
            lambda _object=None, opened=window: self._forget_member_window(opened)
        )
        window.show()
        window.raise_()
        window.activateWindow()
        self._shell.log(f"Element {element_id}: opened its diagram window.")

    def _member_bundle(self, element_id: int) -> ElementDiagramBundle | None:
        """The current result's bundle for one member, or None when it has none."""
        project = self._vm.project
        if project is None:
            return None
        results = self._results.latest
        case_name = results.combination_name if isinstance(results, CombinationResults) else None
        if isinstance(results, CombinationResults) and self._results.is_envelope():
            return combine_element_bundles(
                element_diagram_bundle(
                    project,
                    results.max,
                    element_id,
                    label="Max",
                    case_name=case_name,
                ),
                element_diagram_bundle(
                    project,
                    results.min,
                    element_id,
                    label="Min",
                    case_name=case_name,
                ),
            )
        static = self._results.static()
        if static is None:
            return None
        # Stations read a static case's loads back; a combination bound has no
        # single load pattern, so its curves stay linear.
        return element_diagram_bundle(
            project,
            static,
            element_id,
            stations=isinstance(results, StaticResults),
            case_name=case_name,
        )

    def _on_member_result_changed(self, window: ElementDiagramWindow, key: str) -> None:
        """Switch the result from the member window, keeping that window open."""
        results = self._results_for_key(key)
        if results is None or not isinstance(results, StaticResults | CombinationResults):
            window.set_result_choices(
                self._results.member_choices(self._vm.project), self._results.current_key()
            )
            return
        self._show_results(results)
        self.refresh_units()
        bundle = self._member_bundle(window.bundle.element_id)
        project = self._vm.project
        if bundle is None or project is None:
            return
        window.set_bundle(bundle, UnitConverter.of(project.meta))
        window.set_result_choices(
            self._results.member_choices(self._vm.project), self._results.current_key()
        )

    def _forget_member_window(self, window: ElementDiagramWindow) -> None:
        """Drop a closed window from the references that keep it alive."""
        if window in self.member_windows:
            self.member_windows.remove(window)

    def _on_member_units_changed(self, value: str) -> None:
        """Change the display units from the member window's picker."""
        try:
            chosen = UnitSystem(value)
        except ValueError:
            return
        if chosen is self._display_units():
            return
        self._set_display_units(chosen)

    def close_member_windows(self) -> None:
        """Close the member windows of a view that is being replaced."""
        for window in list(self.member_windows):
            window.close()
        self.member_windows.clear()
        for sheet in list(self.sheet_windows):
            sheet.close()
        self.sheet_windows.clear()

    # ── what the pointer is over ─────────────────────────────────────
    def element_tooltips_enabled(self) -> bool:
        """False while a deformed or a mode shape is drawn: they are read at the joints."""
        return self.mode not in ("deformed", "mode")

    def node_tooltip(self, node_id: int) -> str | None:
        """Hover text for a joint: where it is, its restraint, mass, members and loads."""
        from opensees_studio.core.hover import node_summary

        project = self._vm.project
        if project is None:
            return None
        text = None
        if self.mode == "deformed":
            text = self._deformed_node_tooltip(node_id)
        elif self.mode == "mode":
            text = self._mode_shape_node_tooltip(node_id)
        return text if text is not None else node_summary(project, node_id)

    @staticmethod
    def _node_box(title: str, subtitle: str, rows: list[tuple[str, str, str]]) -> str:
        """The rich-text box a joint's hover shows: a title, a line and a value table."""
        from html import escape

        cells = "".join(
            f"<tr><td><b>{escape(label)}</b></td><td align='right'>&nbsp;{escape(value)}</td>"
            f"<td>&nbsp;{escape(unit)}</td></tr>"
            for label, value, unit in rows
        )
        return (
            f"<b>{escape(title)}</b><br>{escape(subtitle)}"
            f"<table cellspacing='0' cellpadding='1'>{cells}</table>"
        )

    def _joint_title(self, node_id: int) -> str:
        project = self._vm.project
        node = next((n for n in project.nodes if n.id == node_id), None) if project else None
        title = tr("Joint {id}").format(id=node_id)
        return f"{title} ({node.name})" if node is not None and node.name else title

    def _mode_shape_node_tooltip(self, node_id: int) -> str | None:
        """A box with the joint and its components in the mode the animator draws."""
        from opensees_studio.core.hover import node_mode_shape

        project = self._vm.project
        results = self._results.latest
        view = self.dock.widget() if self.dock is not None else None
        if project is None or not isinstance(results, ModalResults | BucklingResults):
            return None
        if not isinstance(view, ModeShapeAnimator):
            return None
        mode = view.current_mode() + 1
        rows = node_mode_shape(project, results, node_id, mode)
        if rows is None:
            return None
        subtitle = tr("Mode {n}").format(n=mode)
        if isinstance(results, BucklingResults):
            if mode - 1 < len(results.load_factors):
                subtitle += f" · λ = {format_number(float(results.load_factors[mode - 1]))}"
        elif mode - 1 < len(results.periods):
            subtitle += f" · T = {format_number(float(results.periods[mode - 1]))} s"
        return self._node_box(
            self._joint_title(node_id),
            subtitle,
            [(label, f"{format_number(value)}", "") for label, value, _rotation in rows],
        )

    def _deformed_node_tooltip(self, node_id: int) -> str | None:
        """A box with the joint and its displacements in the case the deformed shape draws."""
        from opensees_studio.core.hover import node_displacements

        project = self._vm.project
        view = self.dock.widget() if self.dock is not None else None
        bound = view.current_bound() if isinstance(view, DeformedShapeView) else "max"
        results = self._results.static(bound)
        if project is None or results is None:
            return None
        rows = node_displacements(project, results, node_id)
        if rows is None:
            return None
        case = self._results.caption_for(self._vm.project, self._results.latest).split("  ·  ")[0]
        if self._results.is_envelope():
            case += " · " + (tr("Max") if bound == "max" else tr("Min"))
        converter = UnitConverter.of(project.meta)
        length = converter.labels.length
        return self._node_box(
            self._joint_title(node_id),
            tr("Case: {name}").format(name=case),
            [
                (
                    label,
                    f"{format_number(value if rotation else value * converter.length)}",
                    "rad" if rotation else length,
                )
                for label, value, rotation in rows
            ],
        )

    def element_tooltip(self, element_id: int) -> str | None:
        """Hover text for the canvas: a bearing's key parameters, else the element summary."""
        from opensees_studio.core import BEARING_CLASSES, SLIDING_BEARING_CLASSES
        from opensees_studio.core.hover import element_summary

        if self._vm.project is None:
            return None
        try:
            el = self._vm.project.element(element_id)
        except KeyError:
            return None
        if not isinstance(el, BEARING_CLASSES):
            return element_summary(self._vm.project, element_id)
        if isinstance(el, SLIDING_BEARING_CLASSES):
            try:
                friction = self._vm.project.friction_model(el.friction_model_id).type
            except KeyError:
                friction = "missing"
            lines = [
                f"{el.type} #{el.id}, nodes {el.nodes[0]}-{el.nodes[1]}",
                f"Kinit = {format_number(el.k_init)}, friction model #{el.friction_model_id} ({friction})",
            ]
            if el.type == "SingleFPBearing":
                units = self._vm.project.meta.units
                lines.append(
                    f"Reff = {format_number(el.r_eff)}, T = 2 pi sqrt(Reff / g) = "
                    f"{format_number(el.isolated_period(units))} s"
                )
            return "\n".join(lines)
        lines = [
            f"{el.type} #{el.id}, nodes {el.nodes[0]}-{el.nodes[1]}",
            f"Kinit = {format_number(el.k_init)}, Qd = {format_number(el.qd)}, alpha1 = {format_number(el.alpha1)}",
            f"u_y = {format_number(el.yield_displacement)}, F_y = {format_number(el.yield_force)}",
        ]
        if el.alpha2:
            lines.append(f"alpha2 = {format_number(el.alpha2)}, mu = {format_number(el.mu)}")
        if el.type == "ElastomericBearingBoucWen":
            lines.append(
                f"eta = {format_number(el.eta)}, beta = {format_number(el.beta)}, gamma = {format_number(el.gamma)}"
            )
        return "\n".join(lines)

    # ── leaving a view ───────────────────────────────────────────────
    def back_to_model(self) -> None:
        """Display → Back to Model View: close the view and clear every overlay."""
        self.tear_down()
        self.set_caption(None)
        self._diagram.clear()
        self._contours.clear()
        self._ratios.clear()
        self._shell.canvas()._renderer.set_mode(RendererMode.MODEL)
        self._shell.canvas().render()

    def tear_down(self) -> None:
        """Remove the open view's dock; the overlays stay for the next view to replace."""
        if self.dock is not None:
            self._window.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None
        self.mode = None
        self._ratio_report = None
        if self.title is not None:
            # The next view names itself; until then the caption is the case alone.
            self.set_title(None)
        self._units_refresh = None
        self._view = None
        self._view_empty = False
        self._follow_steps(None)
        self.close_member_windows()
