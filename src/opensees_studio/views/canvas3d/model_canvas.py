"""3D model viewport (Qt-embeddable PyVista interactor).

This is the central widget. It owns:
- a ``ModelRenderer`` (does the painting)
- a ``SelectionState`` (shared with the rest of the UI)
- picking wiring that translates clicks into selection-state updates
- the standard scene furniture (axes, grid)

It exposes signals that other widgets can subscribe to without
needing a reference to the renderer.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Collection, Iterable, Sequence
from typing import Any

import numpy as np
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPen, QResizeEvent, QWheelEvent
from PySide6.QtWidgets import QToolTip, QWidget
from pyvistaqt import QtInteractor

from opensees_studio.core import Project
from opensees_studio.core.reactions import ReactionRow
from opensees_studio.core.selection import box_selection, line_selection
from opensees_studio.core.view_settings import ViewSettings
from opensees_studio.views.canvas3d import camera_zoom
from opensees_studio.views.canvas3d.corner_overlay import (
    MARGIN,
    CornerOverlay,
    Run,
    case_label_enabled,
)
from opensees_studio.views.canvas3d.model_renderer import ModelRenderer
from opensees_studio.views.canvas3d.pattern_key import (
    PatternEntry,
    PatternKey,
    hidden_patterns,
    remember_hidden,
)
from opensees_studio.views.canvas3d.release_guard import ReleaseWhenWindowCloses
from opensees_studio.views.canvas3d.selection import SelectionState
from opensees_studio.views.canvas3d.snapping import FrameSnap, SnapMode, frame_snap_candidates
from opensees_studio.views.canvas3d.style import RenderStyle

_PICK_DEBUG = os.environ.get("OSS_PICK_DEBUG") == "1"

#: How far the pointer may travel between press and release and still count as a
#: click. The old bound was 3 px, and a hand that drifts more than that — a
#: trackpad, a fast mouse, a trembling one, a remote desktop that quantises
#: motion — had every click swallowed as a bogus camera drag: "no se puede
#: dibujar". A deliberate orbit travels much further, and the camera is put back
#: where it was whenever a click is accepted, so drift leaves no trace.
CLICK_MAX_DRIFT_PX = 20.0


def _point_in_polygon(point: np.ndarray, polygon: np.ndarray) -> bool:
    """Even-odd test for a click inside a projected face."""
    x, y = float(point[0]), float(point[1])
    inside = False
    count = len(polygon)
    previous = count - 1
    for index in range(count):
        xi, yi = float(polygon[index][0]), float(polygon[index][1])
        xj, yj = float(polygon[previous][0]), float(polygon[previous][1])
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        previous = index
    return inside


def _point_segment_distance(point: np.ndarray, start: np.ndarray, end: np.ndarray) -> float:
    """Distance from ``point`` to segment ``start-end``, all in screen pixels."""
    axis = end - start
    length_sq = float(axis @ axis)
    if length_sq <= 1e-12:
        return float(np.linalg.norm(point - start))
    t = float(np.clip((point - start) @ axis / length_sq, 0.0, 1.0))
    return float(np.linalg.norm(point - (start + t * axis)))


#: How much the *view* must turn before a gesture is called an orbit. Pixels are
#: a proxy — a trembling hand or a tap-and-move on a trackpad drifts tens of
#: pixels while barely turning the camera, and rejecting those made drawing feel
#: broken. Three degrees is visible; jitter is two orders of magnitude below it.
CAMERA_DRAG_ANGLE_DEG = 3.0

#: A pan does not turn the camera, so it is measured on the focal point: moving
#: it more than this share of the viewing distance is a deliberate pan.
CAMERA_DRAG_PAN_FRACTION = 0.05


class _RubberBand(QWidget):
    """The rectangle drawn over the viewport while the user drags.

    A window (dragged left to right) is drawn solid blue, a crossing box (right
    to left) dashed green, so the user sees which rule the release will apply.
    """

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.crossing = False
        self.hide()

    def paintEvent(self, _event: Any) -> None:
        painter = QPainter(self)
        if self.crossing:
            painter.setPen(QPen(QColor(0, 160, 80), 1.0, Qt.PenStyle.DashLine))
        else:
            painter.setPen(QPen(QColor(0, 140, 255), 1.0, Qt.PenStyle.SolidLine))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))


class _RubberLine(QWidget):
    """The line drawn over the viewport while Select → Intersecting Line drags."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.ends = (QPointF(), QPointF())
        self.hide()

    def paintEvent(self, _event: Any) -> None:
        painter = QPainter(self)
        painter.setPen(QPen(QColor(230, 120, 0), 1.5, Qt.PenStyle.DashLine))
        painter.drawLine(*self.ends)


class ModelCanvas(QtInteractor):
    """The central 3D viewport widget."""

    # Convenience signals re-emitted from SelectionState.
    nodePicked = Signal(int)
    elementPicked = Signal(int)
    #: Emitted when a press/release moved too far to be a click while a
    #: pick-consuming tool was armed, so the user learns why nothing happened.
    dragNotAClick = Signal()
    #: A right-click that did not zoom (VTK zooms on a right drag): the global
    #: screen position to open the view's context menu at.
    contextMenuRequested = Signal(QPoint)
    #: Emitted when the user clicks an empty area of the viewport.
    #: Payload: world-space (x, y, z) obtained by unprojecting the click
    #: onto the Z=0 plane. Tools use this to place new geometry.
    emptyClicked = Signal(float, float, float, bool)
    """Empty-space click: world x, y, z, and whether it snapped to a grid
    intersection (False = it landed on the working plane where the ray crossed
    it)."""
    cursorMoved = Signal(object)
    """The model point under the pointer as ``(x, y, z, kind)`` — kind is the
    snap that produced it (``"grid"``, a member snap, or ``"plane"`` where the
    pointer meets the working plane) — or None when the pointer is over no
    such point (a plane seen edge-on, or the pointer left the view)."""
    #: Select → Intersecting Line finished (a line was drawn) or was cancelled.
    lineSelectFinished = Signal()
    #: View → Zoom Window finished (a rectangle was zoomed to) or was cancelled.
    zoomWindowFinished = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        style: RenderStyle | None = None,
        selection: SelectionState | None = None,
    ) -> None:
        super().__init__(parent)
        self._style = style or RenderStyle()
        self._settings = ViewSettings()
        self.selection = selection or SelectionState(self)
        self._renderer = ModelRenderer(self, self._style, self._settings)
        self._release_guard = ReleaseWhenWindowCloses(self)  # finalized when its window closes
        # Camera-settled resize of screen-relative markers. The timer collapses
        # a burst of ModifiedEvent callbacks (a wheel zoom emits many) into one
        # cheap update: the node point size is a property write, and only the
        # support/load/reaction glyphs are rebuilt.
        self._screen_scale_timer = QTimer(self)
        self._screen_scale_timer.setSingleShot(True)
        self._screen_scale_timer.setInterval(120)
        self._screen_scale_timer.timeout.connect(self._refresh_screen_sizes)
        self.camera.AddObserver("ModifiedEvent", self._on_camera_modified)
        self._default_selection_enabled = True
        self._box_origin: QPointF | None = None
        self._rubber_band: _RubberBand | None = None
        #: Select → Intersecting Line: the next left drag draws a line, not a box.
        self.line_select_armed = False
        #: View → Zoom Window: the next left drag frames a rectangle, whatever
        #: tool is armed, and selects nothing.
        self.zoom_window_armed = False
        self._rubber_line: _RubberLine | None = None
        self._snap_preview_enabled = False  # toggled by Draw tools
        #: True while ``_emit_hover`` is notifying listeners; it renders after.
        self._hover_render_pending = False
        #: Node OSNAP: highlight the joint under the pointer. Measure turns it
        #: on; it is off for the Select tool and the draw tools.
        self._node_snap_preview_enabled = False
        #: Object snaps on members, toggled from the left-hand icon bar.
        self._snap_modes: frozenset[SnapMode] = frozenset()
        #: World point the perpendicular snap is measured from: the first
        #: point of the draw gesture, or None before it starts.
        self._snap_reference: tuple[float, float, float] | None = None
        #: What the last empty click resolved to ("grid", "plane", a SnapMode value).
        self._last_snap_kind = "plane"
        self.last_click_pos: tuple[float, float] | None = None
        #: Optional provider of hover text per element id (set by the main
        #: window); elements it returns None for show no tooltip.
        self.element_tooltip: Callable[[int], str | None] | None = None
        #: Set by a tool that resolves a click itself from where it meets the
        #: working plane (quick draw): returns True when it used the click.
        self.plane_click_handler: Callable[[tuple[float, float, float]], bool] | None = None
        #: The same for joints, tried before the elements.
        self.node_tooltip: Callable[[int], str | None] | None = None
        #: Asked on every hover when set: False turns the element tooltips off
        #: (a results view that reads joints), so only joints answer, from
        #: a little further away.
        self.element_tooltips_enabled: Callable[[], bool] | None = None
        #: ("node" | "element", id) of the tooltip on screen.
        self._tooltip_element: tuple[str, int] | None = None
        # SAP2000-style "working plane": when set, snap filters to grid
        # intersections lying on the plane so the user drawing in plan
        # view doesn't accidentally grab a Z=3 intersection from Z=0.
        self._working_plane: tuple[str, float] | None = None
        # Needed so mouseMoveEvent fires without a button pressed.
        self.setMouseTracking(True)

        self._build_scene_furniture()
        #: Top-left label: the case on screen; without one, the load pattern key.
        self._case_label = CornerOverlay(self, "top-left")
        self._case_label_on = case_label_enabled()
        self._case_label.set_on(self._case_label_on)
        #: Which project the hidden load patterns are remembered for (the window sets it).
        self.project_key: Callable[[], str] = str
        self._pattern_key = PatternKey(self)
        self._pattern_key.hiddenChanged.connect(self._on_hidden_patterns)
        self._renderer.hidden_load_patterns = lambda: hidden_patterns(self.project_key())
        #: Top-right key of View → Color By.
        self._color_key = CornerOverlay(self, "top-right")
        #: Bottom-left line of an exported video's frames (scale and time).
        self._frame_note = CornerOverlay(self, "bottom-left")
        self._result_caption = ""
        self._renderer.on_keys_changed = self._update_overlays
        # No track_click_position — we use Qt's mousePressEvent directly.

        # Re-render on selection change so highlighting updates.
        self.selection.selectionChanged.connect(self._renderer.update_selection)

    def apply_style(self, style: RenderStyle) -> None:
        """Adopt ``style`` (dark mode) in this viewport and repaint it."""
        self._style = style
        self.set_background(style.background_bottom, top=style.background_top)  # type: ignore[arg-type]
        self._renderer.set_style(style)
        self._update_overlays()

    # ── Qt event override: this is the actual entry point for picking. ──
    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Catch left-clicks for picking; let everything else pass through.

        We deliberately override at the Qt level rather than going through
        PyVista's track_click_position / enable_mesh_picking. Those layers
        proved unreliable in this scene (vtkHardwareSelector overflows on
        glyph meshes, picker references aren't always exposed). Qt's mouse
        event is the lowest-level guaranteed signal.

        The base ``super().mousePressEvent`` MUST still be called so VTK
        rotate/pan/zoom keep working.
        """
        if event.button() == Qt.MouseButton.LeftButton:
            # Every left gesture must record its modifiers: the box path returns
            # below, and a stale Ctrl/Shift would otherwise turn the next plain
            # click (or box) into a removal.
            self._press_modifiers = event.modifiers()
        if event.button() == Qt.MouseButton.LeftButton and (
            self._default_selection_enabled or self.zoom_window_armed
        ):
            # Left drag draws the selection box, so it must not reach VTK: the
            # camera turns with the middle button instead (see below).
            self._box_origin = event.position()
            self._show_rubber_band(self._box_origin, self._box_origin)
            return
        if event.button() == Qt.MouseButton.MiddleButton:
            # Orbit moved here because the left button now draws the box: the
            # event is forwarded as a left drag, which is what VTK rotates on.
            forwarded = QMouseEvent(
                event.type(),
                event.position(),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                event.modifiers(),
            )
            super().mousePressEvent(forwarded)  # type: ignore[no-untyped-call]
            return
        if event.button() == Qt.MouseButton.LeftButton:
            # Remember where the press started and what the camera looked like:
            # whether this becomes a click or a drag depends on how far the
            # pointer travels (see CLICK_MAX_DRIFT_PX), and an accepted click
            # restores the camera VTK turned during the drift.
            self._press_pos = event.position()
            self._press_camera = self._camera_state()
        elif event.button() == Qt.MouseButton.RightButton:
            self._right_press_pos = event.position()
            self._right_press_camera = self._camera_state()
        super().mousePressEvent(event)  # type: ignore[no-untyped-call]

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        # VTK finishes its interaction inside `super()` and may still apply the
        # rotation as the button goes up, so the pick is handled afterwards:
        # anything restored before that would be overwritten.
        if event.button() == Qt.MouseButton.LeftButton and self._box_origin is not None:
            origin = self._box_origin
            self._box_origin = None
            self._hide_rubber_band()
            rect = QRectF(origin, event.position()).normalized()
            drift = (
                (event.position().x() - origin.x()) ** 2 + (event.position().y() - origin.y()) ** 2
            ) ** 0.5
            if self.zoom_window_armed:
                # A click is not a rectangle: stay armed for the real drag.
                if drift > CLICK_MAX_DRIFT_PX:
                    self.zoom_to_rect(rect)
                    self.set_zoom_window(False)
            elif drift <= CLICK_MAX_DRIFT_PX:
                # The same budget the canvas has always used: a small drift is a
                # click, and only a real drag draws a box.
                self._handle_click(event.position().x(), event.position().y())
            elif self.line_select_armed:
                self._select_on_line(origin, event.position())
                self.set_line_select(False)
            else:
                # SAP2000's rule: left to right is a window (what is inside),
                # right to left a crossing box (what it touches). A normalised
                # rect cannot say this: its left is always the smaller x.
                self._select_in_box(rect, crossing=event.position().x() < origin.x())
            return
        if event.button() == Qt.MouseButton.MiddleButton:
            forwarded = QMouseEvent(
                event.type(),
                event.position(),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton,
                event.modifiers(),
            )
            super().mouseReleaseEvent(forwarded)  # type: ignore[no-untyped-call]
            return
        super().mouseReleaseEvent(event)  # type: ignore[no-untyped-call]
        if event.button() == Qt.MouseButton.RightButton:
            press = getattr(self, "_right_press_pos", None)
            self.__dict__.pop("_right_press_pos", None)
            if press is not None:
                pos = event.position()
                drift = ((pos.x() - press.x()) ** 2 + (pos.y() - press.y()) ** 2) ** 0.5
                if drift <= CLICK_MAX_DRIFT_PX:
                    # A click, not a zoom drag: undo the bit of zoom VTK applied.
                    self._restore_camera(getattr(self, "_right_press_camera", None))
                    self.render()
                    self.contextMenuRequested.emit(self.mapToGlobal(pos.toPoint()))
            return
        if event.button() == Qt.MouseButton.LeftButton:
            release_pos = event.position()
            press = getattr(self, "_press_pos", None)
            if press is not None:
                dx = release_pos.x() - press.x()
                dy = release_pos.y() - press.y()
                drift = (dx * dx + dy * dy) ** 0.5
                if self._default_selection_enabled:
                    # Selecting: the tighter budget, and a camera that did not
                    # move at all also counts as a click.
                    clicked = drift <= CLICK_MAX_DRIFT_PX or not self._camera_moved_since_press()
                else:
                    # A tool is armed and the user meant to place something. The
                    # only alternative a gesture has is orbiting, so the question
                    # is exactly "did the view move?" — pixels are a poor proxy, a
                    # trackpad tap drifts a lot while turning the camera almost
                    # not at all, and a fast flick turns it without drifting far.
                    clicked = not self._camera_moved_visibly()
                if clicked:
                    # A click: undo the sub-threshold rotation VTK applied while
                    # the pointer drifted, so the view does not creep.
                    self._restore_camera(getattr(self, "_press_camera", None))
                    self._handle_click(release_pos.x(), release_pos.y())
                else:
                    if _PICK_DEBUG:
                        print(
                            f"[pick] press/release treated as a drag "
                            f"(drift {drift:.1f}px, view turned or panned)",
                        )
                    if not self._default_selection_enabled:
                        # A tool is armed and the user expected a pick: say so
                        # instead of leaving them clicking at a dead canvas.
                        self.dragNotAClick.emit()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """Live snap-target preview — hover highlight on the closest grid
        intersection within pixel tolerance. Skipped entirely when the
        default selection tool is active (no need to hint at snap there).
        """
        if self._box_origin is not None:
            if self.line_select_armed and not self.zoom_window_armed:
                self._show_rubber_line(self._box_origin, event.position())
            else:
                self._show_rubber_band(self._box_origin, event.position())
            return
        super().mouseMoveEvent(event)  # type: ignore[no-untyped-call]
        if self.element_tooltip is not None or self.node_tooltip is not None:
            self._update_element_tooltip(event.position().x(), event.position().y())
        pos = event.position()
        cx, cy, dpr = self._to_device(pos.x(), pos.y())
        if not self._snap_preview_enabled:
            # No tool to snap for: report where the pointer meets the working plane.
            free = self.world_on_working_plane(cx, cy)
            self.cursorMoved.emit(None if free is None else (*free, "plane"))
            return
        # Node OSNAP first: a joint is a smaller, more explicit target than the
        # grid or a member, and Measure wants the yellow highlight on it.
        # Each branch tells the listeners before it renders, so a draw tool's
        # dashed preview lands in the same frame as the snap marker.
        if self._node_snap_preview_enabled:
            node = self._nearest_node(pos.x(), pos.y())
            if node is not None and node[1] <= 18.0:
                point = self._renderer.node_point(node[0])
                if point is not None:
                    self._renderer.set_hover_snap(point, kind="node")
                    self._emit_hover((*point, "node"))
                    return
        # A member snap is more specific than the grid, so it previews first.
        snap = self.frame_snap_at(pos.x(), pos.y(), 15.0)
        if snap is not None:
            self._renderer.set_hover_snap(snap.point, kind=snap.mode.value)
            self._emit_hover((*map(float, snap.point), snap.mode.value))
            return
        tol_px = 15.0 * dpr
        target = self._nearest_grid_intersection_px(cx, cy, tol_px)
        kind = "grid"
        if target is None:
            # Off the intersection: preview where the click would actually land
            # — the nearest grid crossing, or the working plane without a grid.
            free = self.world_on_working_plane(cx, cy)
            target = self._nearest_grid_crossing(free) if free is not None else None
            if target is None and free is not None:
                target, kind = free, "plane"
            elif target is None:
                kind = ""
        self._renderer.set_hover_snap(target if kind != "plane" else None, kind=kind)
        self._emit_hover(None if target is None else (*map(float, target), kind))

    def _emit_hover(self, payload: tuple[Any, ...] | None) -> None:
        """Report the snapped point under the pointer, then render once.

        The listeners' preview updates are folded into that one render.
        """
        self._hover_render_pending = True
        try:
            self.cursorMoved.emit(payload)
        finally:
            self._hover_render_pending = False
        self.render()

    def leaveEvent(self, event: Any) -> None:
        """The pointer left the view: there is no point under it any more."""
        self.cursorMoved.emit(None)
        super().leaveEvent(event)  # type: ignore[no-untyped-call]

    def _to_device(self, qt_x: float, qt_y: float) -> tuple[float, float, float]:
        """Qt logical (top-left) position to VTK device pixels (bottom-up) plus the DPR.

        Flipped against the render window's whole rows, not ``height() * dpr``
        (601 logical rows are 751.25 at 125 percent): see ``_device_height``.
        """
        dpr = float(self.devicePixelRatioF()) if hasattr(self, "devicePixelRatioF") else 1.0
        return qt_x * dpr, self._device_height(dpr) - qt_y * dpr, dpr

    def _device_height(self, dpr: float) -> float:
        """VTK's display height in device pixels: the render window's, else ``height() * dpr``."""
        window = getattr(self, "render_window", None)
        height = int(window.GetSize()[1]) if window is not None else 0
        return float(height) if height > 0 else self.height() * dpr

    def _nearest_frame(self, qt_x: float, qt_y: float) -> tuple[int, float, float] | None:
        """The frame-style element nearest the pointer: id, distance and on-screen length.

        Both lengths are in logical pixels.
        """
        cx, cy, dpr = self._to_device(qt_x, qt_y)
        frame_pd = self._renderer._frame_pd
        frame_ids = self._renderer._frame_ids_ordered
        if frame_pd is None or not frame_ids:
            return None
        # Segments of the drawn lines: a bent member (deformed shape) has several.
        a_world, b_world, owner = self._renderer.frame_segments()
        a_screen = self._project_world_to_screen(a_world, self.renderer)
        b_screen = self._project_world_to_screen(b_world, self.renderer)
        if a_screen is None or b_screen is None or not len(a_screen) or not len(b_screen):
            return None
        p = np.array([cx, cy], dtype=float)
        ab = b_screen - a_screen
        ab_sq = (ab**2).sum(axis=1)
        ab_sq = np.where(ab_sq == 0, 1.0, ab_sq)
        t = np.clip(((p - a_screen) * ab).sum(axis=1) / ab_sq, 0.0, 1.0)
        d2 = ((p - (a_screen + t[:, None] * ab)) ** 2).sum(axis=1)
        idx = int(np.argmin(d2))
        row = int(owner[idx])
        # The on-screen length is the member's, joint to joint.
        a_chord, b_chord = self._renderer.frame_chords()
        chord = self._project_world_to_screen(
            np.vstack([a_chord[row : row + 1], b_chord[row : row + 1]]), self.renderer
        )
        if chord is not None and len(chord) == 2:
            length = float(np.linalg.norm(chord[1] - chord[0])) / dpr
        else:
            length = float(np.linalg.norm(ab[idx])) / dpr
        return int(frame_ids[row]), float(np.sqrt(d2[idx])) / dpr, length

    def frame_element_at(
        self, qt_x: float, qt_y: float, tol_logical_px: float = 18.0
    ) -> int | None:
        """Id of the frame-style element whose screen segment is within tolerance, else None."""
        nearest = self._nearest_frame(qt_x, qt_y)
        return nearest[0] if nearest is not None and nearest[1] <= tol_logical_px else None

    def _nearest_node(self, qt_x: float, qt_y: float) -> tuple[int, float] | None:
        """The joint nearest the pointer and its distance in logical pixels."""
        cx, cy, dpr = self._to_device(qt_x, qt_y)
        node_pd = self._renderer._node_pd
        node_ids = self._renderer._node_ids_ordered
        if node_pd is None or not node_ids:
            return None
        screen = self._project_world_to_screen(np.asarray(node_pd.points), self.renderer)
        if screen is None or not len(screen):
            return None
        d2 = (screen[:, 0] - cx) ** 2 + (screen[:, 1] - cy) ** 2
        idx = int(np.argmin(d2))
        return int(node_ids[idx]), float(np.sqrt(d2[idx])) / dpr

    def node_at(self, qt_x: float, qt_y: float, tol_logical_px: float = 12.0) -> int | None:
        """Id of the joint drawn within tolerance of the pointer, else None."""
        nearest = self._nearest_node(qt_x, qt_y)
        return nearest[0] if nearest is not None and nearest[1] <= tol_logical_px else None

    def _update_element_tooltip(self, qt_x: float, qt_y: float) -> None:
        """Show the provider's text while hovering a joint or an element that has one.

        Whichever is nearer the pointer wins, a joint on a tie: on a joint the
        members meeting there are as near as it is, and in the middle of a
        short member (a bearing) the member is nearer than its joints. A
        member shorter on screen than a joint marker (a bearing, or one seen
        end-on) wins the tie, or it could never be hovered at all.
        """
        key: tuple[str, int] | None = None
        text = None
        elements_on = self.element_tooltip is not None and (
            self.element_tooltips_enabled is None or self.element_tooltips_enabled()
        )
        node = self._nearest_node(qt_x, qt_y) if self.node_tooltip is not None else None
        frame = self._nearest_frame(qt_x, qt_y) if elements_on else None
        node_ok = node is not None and node[1] <= (12.0 if elements_on else 18.0)
        frame_ok = frame is not None and frame[1] <= 18.0
        node_wins = (
            not frame_ok
            or frame is None
            or node is None
            or node[1] < frame[1]
            or (node[1] == frame[1] and frame[2] >= 24.0)
        )
        if node_ok and node is not None and node_wins:
            if self.node_tooltip is not None:
                key, text = ("node", node[0]), self.node_tooltip(node[0])
        elif frame_ok and frame is not None and self.element_tooltip is not None:
            key, text = ("element", frame[0]), self.element_tooltip(frame[0])
        if text is None:
            if self._tooltip_element is not None:
                QToolTip.hideText()
                self._tooltip_element = None
            return
        if key != self._tooltip_element:
            self._tooltip_element = key
            QToolTip.showText(self.mapToGlobal(QPoint(int(qt_x), int(qt_y))), text, self)

    def _camera_state(
        self,
    ) -> tuple[tuple[float, ...], tuple[float, ...], tuple[float, ...]] | None:
        """Position, focal point and up vector — what a click must leave alone."""
        camera = self.camera
        if camera is None:
            return None
        return (
            tuple(float(value) for value in camera.position),
            tuple(float(value) for value in camera.focal_point),
            tuple(float(value) for value in camera.up),
        )

    def _camera_moved_visibly(self) -> bool:
        """True when the view visibly turned or panned since the press.

        The question a click/drag decision is really asking: did the user orbit?
        A rotation smaller than :data:`CAMERA_DRAG_ANGLE_DEG`, or a focal point
        that barely moved, is hand tremor rather than intent.
        """
        before = getattr(self, "_press_camera", None)
        after = self._camera_state()
        if before is None or after is None:
            return False
        position0, focal0, _up0 = before
        position1, focal1, _up1 = after
        direction0 = np.asarray(focal0) - np.asarray(position0)
        direction1 = np.asarray(focal1) - np.asarray(position1)
        distance = float(np.linalg.norm(direction0)) or 1.0
        norm0 = float(np.linalg.norm(direction0))
        norm1 = float(np.linalg.norm(direction1))
        if norm0 > 0.0 and norm1 > 0.0:
            cosine = float(np.dot(direction0, direction1) / (norm0 * norm1))
            angle = float(np.degrees(np.arccos(np.clip(cosine, -1.0, 1.0))))
            if angle > CAMERA_DRAG_ANGLE_DEG:
                return True
        pan = float(np.linalg.norm(np.asarray(focal1) - np.asarray(focal0)))
        return pan > CAMERA_DRAG_PAN_FRACTION * distance

    def _camera_moved_since_press(self) -> bool:
        """True when the camera is not where it was when the button went down."""
        before = getattr(self, "_press_camera", None)
        after = self._camera_state()
        if before is None or after is None:
            return False
        return any(
            not np.allclose(old, new, rtol=1e-9, atol=1e-12)
            for old, new in zip(before, after, strict=True)
        )

    def _restore_camera(
        self,
        state: tuple[tuple[float, ...], tuple[float, ...], tuple[float, ...]] | None,
    ) -> None:
        """Put the camera back where it was when the button went down.

        Only used for a gesture accepted as a click: it removes the
        sub-threshold rotation VTK applied while the pointer drifted inside the
        click budget. A click never zooms, so the scale and angle are untouched.
        """
        if state is None:
            return
        camera = self.camera
        if camera is None:
            return
        position, focal_point, up = state
        if tuple(camera.position) == position and tuple(camera.focal_point) == focal_point:
            return  # nothing moved: leave it alone
        camera.position = position
        camera.focal_point = focal_point
        camera.up = up

    def _show_rubber_band(self, start: QPointF, current: QPointF) -> None:
        """Resize and show the dashes while the drag is in progress."""
        if self._rubber_band is None:
            self._rubber_band = _RubberBand(self)
        rect = QRectF(start, current).normalized().toRect()
        # A zoom window has no window/crossing rule: always the solid frame.
        self._rubber_band.crossing = current.x() < start.x() and not self.zoom_window_armed
        self._rubber_band.setGeometry(rect.adjusted(0, 0, 1, 1))
        self._rubber_band.show()
        self._rubber_band.raise_()
        self._rubber_band.update()

    def _hide_rubber_band(self) -> None:
        if self._rubber_band is not None:
            self._rubber_band.hide()
        if self._rubber_line is not None:
            self._rubber_line.hide()

    def _show_rubber_line(self, start: QPointF, current: QPointF) -> None:
        """Draw the Intersecting Line from the press to the pointer."""
        if self._rubber_line is None:
            self._rubber_line = _RubberLine(self)
        self._hide_rubber_band_only()
        self._rubber_line.setGeometry(self.rect())
        self._rubber_line.ends = (start, current)
        self._rubber_line.show()
        self._rubber_line.raise_()
        self._rubber_line.update()

    def _hide_rubber_band_only(self) -> None:
        if self._rubber_band is not None:
            self._rubber_band.hide()

    def set_line_select(self, armed: bool) -> None:
        """Arm (or cancel) Select → Intersecting Line for the next left drag."""
        was = self.line_select_armed
        self.line_select_armed = armed
        if was and not armed:
            self.lineSelectFinished.emit()

    def set_zoom_window(self, armed: bool) -> None:
        """Arm (or cancel) View → Zoom Window for the next left drag."""
        was = self.zoom_window_armed
        self.zoom_window_armed = armed
        if not armed and self._box_origin is not None:
            self._box_origin = None
            self._hide_rubber_band()
        if was and not armed:
            self.zoomWindowFinished.emit()

    def zoom_to_rect(self, rect: QRectF) -> None:
        """Frame the camera on ``rect`` (Qt logical pixels) as SAP2000's Zoom Window.

        The point under the rectangle's centre, at the depth of the focal point,
        becomes the new focal point, and the camera zooms by how many times the
        rectangle fits in the viewport (the tighter of width and height), so
        everything inside the rectangle stays in view.
        """
        if self.camera is None or self.renderer is None:
            return
        centre_x, centre_y, dpr = self._to_device(rect.center().x(), rect.center().y())
        size = (rect.width() * dpr, rect.height() * dpr)
        camera_zoom.zoom_window(self.camera, self.renderer, (centre_x, centre_y), size)
        self.render()

    def wheelEvent(self, event: QWheelEvent) -> None:
        """One wheel notch zooms one step towards the point under the pointer (``camera_zoom``)."""
        self._wheel_delta += event.angleDelta().y()
        notches = int(self._wheel_delta / camera_zoom.WHEEL_NOTCH)
        if notches:
            self._wheel_delta = 0
            camera_zoom.wheel_zoom(self, event.position().x(), event.position().y(), notches)
        event.accept()

    def _screen_positions(self, project: Project) -> dict[int, tuple[float, float]] | None:
        """Each joint's position on screen, in device pixels from the bottom-left."""
        coords = np.asarray([node.coords for node in project.nodes], dtype=float)
        try:
            display = self._project_to_display(coords)
        except (AttributeError, TypeError, ValueError) as exc:
            # Never fail silently again: a broken projection is a bug, and the
            # console is where the previous one went unnoticed.
            print(f"[box-select] projection failed: {exc!r}")
            return None
        return {
            node.id: (float(point[0]), float(point[1]))
            for node, point in zip(project.nodes, display, strict=True)
        }

    def _device_point(self, point: QPointF) -> tuple[float, float]:
        """A Qt logical position to device pixels from the bottom-left."""
        x, y, _dpr = self._to_device(point.x(), point.y())
        return x, y

    def _select_on_line(self, start: QPointF, end: QPointF) -> None:
        """Select → Intersecting Line: add (Ctrl: remove) the elements the line cuts."""
        project = self._renderer._project
        if project is None or not project.nodes:
            return
        screen = self._screen_positions(project)
        if screen is None:
            return
        picked = line_selection(
            project,
            screen,
            self._device_point(start),
            self._device_point(end),
            hidden_elements=self.hidden[1],
        )
        elements = set(self.selection.elements)
        elements = elements - picked if self._is_additive_modifier() else elements | picked
        self.selection.set_selection(set(self.selection.nodes), elements)

    def _project_to_display(self, coords: np.ndarray) -> np.ndarray:
        """World coordinates to device pixels (origin at the bottom-left).

        ``vtkCoordinate`` does the projection against this viewport's renderer,
        which is the one API that behaves the same across PyVista versions —
        ``Renderer`` here has no ``world_to_display``.
        """
        from vtkmodules.vtkRenderingCore import vtkCoordinate

        coord = vtkCoordinate()
        coord.SetCoordinateSystemToWorld()
        renderer = self.renderer
        out = np.empty((len(coords), 2), dtype=float)
        for row, point in enumerate(coords):
            coord.SetValue(float(point[0]), float(point[1]), float(point[2]))
            display_value = coord.GetComputedDoubleDisplayValue(renderer)
            out[row] = (float(display_value[0]), float(display_value[1]))
        return out

    def _select_in_box(self, rect: QRectF, *, crossing: bool) -> None:
        """Select what the rubber-band rectangle encloses.

        A window (dragged left to right) takes only what is fully inside; a
        crossing box (right to left) also takes what it merely touches, so a
        member that crosses it is picked. The rectangle is in Qt logical pixels;
        the projection is in device pixels with the origin at the bottom-left.
        """
        project = self._renderer._project
        if project is None or not project.nodes:
            return
        left, top = self._device_point(rect.topLeft())
        right, bottom = self._device_point(rect.bottomRight())
        screen = self._screen_positions(project)
        if screen is None:
            return

        box_rect = (
            min(left, right),
            max(left, right),
            min(top, bottom),
            max(top, bottom),
        )
        picked_nodes, picked_elements = box_selection(
            project,
            screen,
            box_rect,
            crossing=crossing,
            hidden_nodes=self.hidden[0],
            hidden_elements=self.hidden[1],
        )
        if self._is_additive_modifier():
            self.selection.set_selection(
                set(self.selection.nodes) - picked_nodes,
                set(self.selection.elements) - picked_elements,
            )
        else:
            self.selection.set_selection(
                set(self.selection.nodes) | picked_nodes,
                set(self.selection.elements) | picked_elements,
            )

    def _surface_under(
        self, cx: float, cy: float, renderer: Any, *, tolerance: float
    ) -> int | None:
        """Id of the shell/quad face under ``(cx, cy)``, or None.

        Faces overlap in a 3D view, so among the polygons containing the click
        the one whose centroid is nearest the camera wins. A click just outside
        a face edge is accepted within ``tolerance`` screen pixels.
        """
        surface_pd = self._renderer._surface_pd
        surface_ids = self._renderer._surface_ids_ordered
        if surface_pd is None or not surface_ids:
            return None
        points = np.asarray(surface_pd.points)
        faces = np.asarray(surface_pd.faces)
        if faces.size == 0 or faces.size % 5:
            return None
        screen = self._project_world_to_screen(points, renderer)
        if screen is None:
            return None
        camera = self.renderer.camera
        if camera is None:
            return None
        camera_position = np.asarray(camera.position, dtype=float)
        click = np.array([cx, cy], dtype=float)
        best: int | None = None
        best_depth = float("inf")
        for row, cell in enumerate(faces.reshape(-1, 5)):
            corners = screen[cell[1:5]]
            if len(corners) != 4:
                continue
            inside = _point_in_polygon(click, corners)
            if not inside:
                distance = min(
                    _point_segment_distance(click, corners[i], corners[(i + 1) % 4])
                    for i in range(4)
                )
                if distance > tolerance:
                    continue
            centroid = points[cell[1:5]].mean(axis=0)
            depth = float(np.linalg.norm(centroid - camera_position))
            if depth < best_depth:
                best_depth = depth
                best = int(surface_ids[row])
        return best

    def _handle_click(self, qt_x: float, qt_y: float) -> None:
        """Run our screen-space picking from Qt-coordinate (top-left origin).

        Qt gives logical pixels, VTK works in device pixels (bottom-up); on a
        scaled display they differ, and ``_to_device`` converts.
        """
        h_logical = self.height()
        cx, cy, dpr = self._to_device(qt_x, qt_y)
        self._last_snap_kind = "plane"
        # Where the click was, in logical pixels, for Select Walls.
        self.last_click_pos = (qt_x, qt_y)

        if _PICK_DEBUG:
            print(
                f"[pick] click qt=({qt_x:.0f},{qt_y:.0f}) → vtk=({cx:.0f},{cy:.0f}) "
                f"viewport_logical=({self.width()}x{h_logical}) dpr={dpr}"
            )

        renderer = self.renderer

        # Tolerances are in *device* pixels — scale them with DPR so the
        # click-target stays the same physical size on screen.
        node_tol_px = 18.0 * dpr
        frame_tol_px = 18.0 * dpr

        # ── Try nodes first (smaller targets). ──
        node_pd = self._renderer._node_pd
        node_ids = self._renderer._node_ids_ordered
        if node_pd is not None and node_ids:
            node_screen = self._project_world_to_screen(np.asarray(node_pd.points), renderer)
            if node_screen is not None and len(node_screen):
                d2 = (node_screen[:, 0] - cx) ** 2 + (node_screen[:, 1] - cy) ** 2
                idx = int(np.argmin(d2))
                if _PICK_DEBUG:
                    print(
                        f"[pick] nearest node id={node_ids[idx]} "
                        f"screen={node_screen[idx]} d={np.sqrt(d2[idx]):.1f}px "
                        f"(threshold {node_tol_px:.1f})"
                    )
                if d2[idx] <= node_tol_px**2:
                    self._dispatch_pick("node", int(node_ids[idx]))
                    return

        # ── A tool that wants the bare point on the working plane (quick draw). ──
        if not self._default_selection_enabled and self.plane_click_handler is not None:
            free = self.world_on_working_plane(cx, cy)
            if free is not None and self.plane_click_handler(free):
                return

        # ── Object snaps on members, while a draw tool is armed. ──
        # A specific point on a member beats the grid / working-plane fallback;
        # the Select tool never reaches this branch (its clicks pick members).
        if not self._default_selection_enabled:
            snap = self.frame_snap_at(qt_x, qt_y, 15.0)
            if snap is not None:
                if _PICK_DEBUG:
                    print(
                        f"[pick] member snap {snap.mode.value} on element "
                        f"{snap.element_id} at {snap.point}"
                    )
                self._last_snap_kind = snap.mode.value
                self.emptyClicked.emit(*snap.point, True)
                return

        # ── Otherwise try frames (point-to-segment distance on screen). ──
        # Only the select tool picks members. While a draw tool is armed a member
        # is not a target — and treating it as one swallowed the click silently,
        # which is what made drawing on a model that already has members (a
        # portal frame, say) look broken: every click near a column or a rafter
        # hit the member and nothing happened. Nodes stay pickable, so an
        # existing node can still be reused.
        frame_pd = self._renderer._frame_pd if self._default_selection_enabled else None
        frame_ids = self._renderer._frame_ids_ordered
        if frame_pd is not None and frame_ids:
            a_world, b_world, owner = self._renderer.frame_segments()
            a_screen = self._project_world_to_screen(a_world, renderer)
            b_screen = self._project_world_to_screen(b_world, renderer)
            if a_screen is not None and b_screen is not None and len(a_screen) and len(b_screen):
                # Point-to-segment distance in 2D. Clicking anywhere along
                # the rendered line (not just near the midpoint) picks it.
                p = np.array([cx, cy], dtype=float)
                ab = b_screen - a_screen
                ab_sq = (ab**2).sum(axis=1)
                ab_sq = np.where(ab_sq == 0, 1.0, ab_sq)  # avoid div/0 on degenerate
                pa = p - a_screen
                t = (pa * ab).sum(axis=1) / ab_sq
                t = np.clip(t, 0.0, 1.0)
                closest = a_screen + t[:, None] * ab
                d2 = ((p - closest) ** 2).sum(axis=1)
                idx = int(np.argmin(d2))
                row = int(owner[idx])
                if _PICK_DEBUG:
                    print(
                        f"[pick] nearest frame id={frame_ids[row]} "
                        f"d={float(np.sqrt(d2[idx])):.1f}px "
                        f"(threshold {frame_tol_px:.1f})"
                    )
                if d2[idx] <= frame_tol_px**2:
                    self._dispatch_pick("element", int(frame_ids[row]))
                    return

        # ── Otherwise try shell/quad faces (inside the projected polygon). ──
        # Frames keep priority: a line at a face's edge is a smaller target.
        if self._default_selection_enabled:
            surface = self._surface_under(cx, cy, renderer, tolerance=6.0 * dpr)
            if surface is not None:
                if _PICK_DEBUG:
                    print(f"[pick] surface id={surface}")
                self._dispatch_pick("element", surface)
                return

        if _PICK_DEBUG:
            print("[pick] no hit within tolerance")

        # ── Empty-click fallback. ──
        # A grid intersection within a small pixel tolerance wins, so the
        # SAP2000 habit of clicking a grid crossing still gives exactly that
        # point. Anywhere else the click lands where the view ray crosses the
        # working plane (Z = 0 when no level is active) — a dead click with no
        # explanation is what made the draw tools feel broken.
        grid_tol_px = 15.0 * dpr
        snapped = self._nearest_grid_intersection_px(cx, cy, grid_tol_px)
        if snapped is not None:
            if _PICK_DEBUG:
                print(f"[pick] empty click snapped to the grid at {snapped}")
            self._last_snap_kind = "grid"
            self.emptyClicked.emit(float(snapped[0]), float(snapped[1]), float(snapped[2]), True)
            return
        free = self.world_on_working_plane(cx, cy)
        if free is not None:
            # A grid exists? Then the click belongs on it: snap to the nearest
            # crossing of a line per in-plane axis. SAP2000 draws on the grid,
            # and a node at (-0.0074, 1.9923) — where the pointer happened to
            # land — reads as broken geometry, not as freedom.
            crossing = self._nearest_grid_crossing(free)
            if crossing is not None:
                if _PICK_DEBUG:
                    print(f"[pick] empty click snapped to the grid crossing {crossing}")
                self._last_snap_kind = "grid"
                self.emptyClicked.emit(
                    float(crossing[0]), float(crossing[1]), float(crossing[2]), True
                )
                return
            if _PICK_DEBUG:
                print(f"[pick] no grid: empty click resolved on the working plane at {free}")
            self._last_snap_kind = "plane"
            self.emptyClicked.emit(float(free[0]), float(free[1]), float(free[2]), False)
        else:
            # Never silent: this is the "I click and nothing happens" case.
            print(
                "[pick] empty click could not be resolved: the view ray is parallel "
                "to the working plane (rotate the view, or clear the level).",
            )

    def _grid_intersections_world(self) -> np.ndarray | None:
        """Return an (N, 3) array of every snappable grid intersection.

        If a working plane is active (via set_working_plane), the result
        is filtered to intersections whose perpendicular-axis coordinate
        matches the plane's offset — so a user drawing in plan view at
        Z=0 never accidentally snaps to a Z=3 grid above them.
        """
        project = self._renderer._project
        if project is None:
            return None
        systems = getattr(project, "coord_systems", None) or []
        rows: list[tuple[float, float, float]] = []
        for cs in systems:
            if cs.grid.shown:
                rows.extend(cs.coord.local_to_world(p) for p in cs.grid.intersections())
        if not rows:
            return None
        pts = np.asarray(rows, dtype=float)

        if self._working_plane is not None:
            plane, offset = self._working_plane
            axis_idx = {"XY": 2, "XZ": 1, "YZ": 0}[plane]
            mask = np.isclose(pts[:, axis_idx], offset, atol=1e-6)
            pts = pts[mask]
            if len(pts) == 0:
                return None
        return pts

    def _nearest_grid_crossing(
        self,
        point: tuple[float, float, float],
    ) -> tuple[float, float, float] | None:
        """Snap a world point to the nearest crossing of the visible grids.

        The in-plane coordinates each move to their closest grid line (in that
        system's own frame), and the perpendicular one stays on the working
        plane. ``None`` when no visible system has any line — a project with no
        grid draws where the pointer is, which is the only thing it can do.
        """
        project = self._renderer._project
        if project is None:
            return None
        plane = self._working_plane[0] if self._working_plane is not None else "XY"
        in_plane = {"XY": (0, 1), "XZ": (0, 2), "YZ": (1, 2)}[plane]
        best: tuple[float, float, float] | None = None
        best_d2 = float("inf")
        for system in getattr(project, "coord_systems", []) or []:
            if not system.grid.shown:
                continue
            local = system.coord.world_to_local(point)
            candidate = system.coord.local_to_world(system.grid.snap_local(local, in_plane))
            d2 = sum((candidate[i] - point[i]) ** 2 for i in range(3))
            if d2 < best_d2:
                best, best_d2 = candidate, d2
        return best

    def _nearest_grid_intersection_px(
        self,
        cx: float,
        cy: float,
        tol_px: float,
    ) -> tuple[float, float, float] | None:
        """Return the world-space intersection closest to the click pixel,
        or ``None`` if every intersection is further than ``tol_px``."""
        world_points = self._grid_intersections_world()
        if world_points is None or len(world_points) == 0:
            return None
        screen = self._project_world_to_screen(world_points, self.renderer)
        if screen is None or len(screen) == 0:
            return None
        d2 = (screen[:, 0] - cx) ** 2 + (screen[:, 1] - cy) ** 2
        idx = int(np.argmin(d2))
        if _PICK_DEBUG:
            print(
                f"[grid-snap] nearest intersection "
                f"world={world_points[idx]} d={float(np.sqrt(d2[idx])):.1f}px "
                f"(threshold {tol_px:.1f})"
            )
        if d2[idx] <= tol_px**2:
            return tuple(float(v) for v in world_points[idx])  # type: ignore[return-value]
        return None

    # ── public API ──────────────────────────────────────────────────
    def show_project(self, project: Project | None) -> None:
        """Render (or clear) the given project. Frames the camera afterward."""
        self._renderer.render(project)
        if project is not None and project.nodes:
            self.reframe()
        else:
            self.render()

    def set_view_filter(self, view_filter: Callable[[Project], Project] | None) -> None:
        """Show only what ``view_filter`` keeps of the project (None: all of it)."""
        self._renderer.set_view_filter(view_filter)
        self.render()

    def _model_bounds(self) -> tuple[float, float, float, float, float, float] | None:
        """Bounds of the model's joints, with a little breathing room.

        ``reset_camera()`` fits every visible actor, including furniture such
        as the origin triad. When a small 3D model follows a long 2D one, the
        triad built for the old model is still in the scene and the camera
        fits that instead of the new model. Reframing against the joints keeps
        the view on the model.
        """
        project = self._renderer._project
        if project is None or not project.nodes:
            return None
        points = np.asarray([node.coords for node in project.nodes], dtype=float)
        low = points.min(axis=0)
        high = points.max(axis=0)
        span = float(np.max(high - low))
        # Joints all at one point (springs between coincident joints, a lone joint)
        # have no size to fit: one unit of length around them, not a box of 1e-10
        # that zooms the camera into the axis triad.
        pad = 0.05 * span if span > 0.0 else 1.0
        return (
            float(low[0] - pad),
            float(high[0] + pad),
            float(low[1] - pad),
            float(high[1] + pad),
            float(low[2] - pad),
            float(high[2] + pad),
        )

    def reframe(self) -> None:
        """Fit the camera to the model (not to old scene furniture)."""
        bounds = self._model_bounds()
        if bounds is None:
            self.renderer.reset_camera()
        else:
            self.reset_camera(bounds=bounds)
        self.render()

    def set_reactions(self, rows: list[ReactionRow], *, show: bool) -> None:
        """Draw the reactions of the shown case, or stop drawing them."""
        self._renderer.set_reactions(rows, show=show)
        self.render()

    def refresh(self, project: Project | None) -> None:
        """Re-render ``project`` without moving the camera (model edits)."""
        self._renderer.render(project)
        self.render()

    def clear_model(self) -> None:
        """Remove the current model but keep the grid/axes furniture."""
        self.selection.clear()
        self._renderer.render(None)
        self.render()

    def set_snap_preview_enabled(self, enabled: bool) -> None:
        """Toggle the hover snap-target preview. Draw tools turn it on;
        the Select tool turns it off (and clears any visible marker)."""
        self._snap_preview_enabled = enabled
        if not enabled:
            self._node_snap_preview_enabled = False
            self._renderer.set_hover_snap(None)
            self.render()

    def set_node_snap_preview_enabled(self, enabled: bool) -> None:
        """Highlight the joint a click would pick (node OSNAP) while a tool asks."""
        self._node_snap_preview_enabled = enabled
        if not enabled:
            self._renderer.set_hover_snap(None)
            self.render()

    # ── Measure Distance's transient graphics ──────────────────────
    def set_measure_anchor(self, world_point: tuple[float, float, float] | None) -> None:
        """Red marker on the first joint of a running measurement."""
        self._renderer.set_measure_anchor(world_point)
        self.render()

    def set_measure_guide(
        self,
        start: tuple[float, float, float] | None,
        end: tuple[float, float, float] | None,
        label: str,
    ) -> None:
        """Dashed guide and length badge between the two measurement joints."""
        self._renderer.set_measure_guide(start, end, label)
        self.render()

    def clear_measure_guide(self) -> None:
        """Remove the dashed guide and its badge, keeping the red anchor."""
        self._renderer.clear_measure_guide()
        self.render()

    def clear_measure_preview(self) -> None:
        """Remove the red anchor, the dashed guide and the length badge."""
        self._renderer.clear_measure_preview()
        self.render()

    # ── the draw tools' dashed preview ─────────────────────────────
    def set_draw_preview(
        self, points: Sequence[tuple[float, float, float]], *, closed: bool = False
    ) -> None:
        """Dashed outline of the element the next click would create."""
        self._renderer.set_draw_preview(points, closed=closed)
        if not self._hover_render_pending:
            self.render()

    def clear_draw_preview(self) -> None:
        """Remove the draw tools' dashed preview."""
        if self._renderer._draw_preview_actor is None:
            return
        self._renderer.clear_draw_preview()
        if not self._hover_render_pending:
            self.render()

    # ── object snaps on frame members ───────────────────────────────
    def set_snap_modes(self, modes: Iterable[SnapMode]) -> None:
        """Enable a set of member object snaps (midpoint / perpendicular / on member)."""
        self._snap_modes = frozenset(modes)
        if not self._snap_modes:
            self._renderer.set_hover_snap(None)
            self.render()

    def snap_modes(self) -> frozenset[SnapMode]:
        """The member object snaps currently enabled in this viewport."""
        return self._snap_modes

    def set_snap_reference(self, point: tuple[float, float, float] | None) -> None:
        """Set the world point a perpendicular snap is measured from.

        Draw tools set it to the first point of the gesture and clear it when
        the gesture ends; ``None`` means perpendicular snaps are not offered.
        """
        self._snap_reference = (
            None if point is None else (float(point[0]), float(point[1]), float(point[2]))
        )

    def snap_reference(self) -> tuple[float, float, float] | None:
        """The reference point currently used by perpendicular snaps."""
        return self._snap_reference

    def last_snap_kind(self) -> str:
        """What the last empty click resolved to.

        ``"grid"`` / ``"plane"`` are the old fallbacks; the rest are
        :class:`SnapMode` values (``"midpoint"``, ``"perpendicular"``,
        ``"on_element"``). Tools use it to say where a point came from.
        """
        return self._last_snap_kind

    def frame_snap_at(
        self, qt_x: float, qt_y: float, tol_logical_px: float = 15.0
    ) -> FrameSnap | None:
        """The best enabled member snap at a Qt-coordinate pointer position.

        Returns ``None`` when no snap mode is enabled, the project has no
        rendered members, or every candidate is farther than the tolerance.
        """
        if not self._snap_modes:
            return None
        frame_pd = self._renderer._frame_pd
        frame_ids = self._renderer._frame_ids_ordered
        if frame_pd is None or not frame_ids:
            return None
        a_world, b_world = self._renderer.frame_chords()
        if len(a_world) != len(frame_ids):
            return None
        a_screen = self._project_world_to_screen(a_world, self.renderer)
        b_screen = self._project_world_to_screen(b_world, self.renderer)
        if a_screen is None or b_screen is None or not len(a_screen) or not len(b_screen):
            return None
        cx, cy, dpr = self._to_device(qt_x, qt_y)
        return frame_snap_candidates(
            frame_ids,
            a_world,
            b_world,
            a_screen,
            b_screen,
            (cx, cy),
            self._snap_modes,
            self._snap_reference,
            tol_logical_px * dpr,
        )

    # ── working-plane state (plan / elevation level) ────────────────
    def set_working_plane(self, plane: str, offset: float) -> None:
        """Set the active plan (XY) / elevation (XZ / YZ) level.

        ``plane`` is ``"XY"``, ``"XZ"``, or ``"YZ"``. ``offset`` is the
        world-space value along the perpendicular axis (z for XY,
        y for XZ, x for YZ). Both the SNAP filter and the grid OVERLAY
        follow this setting: only the current level's grid lines and
        intersections render so the plan view isn't cluttered with
        other floors' geometry. Also reframes the camera on the new
        plane so the user always sees the active grid — without this
        the camera keeps its old bounds and Z=3 can fall out of view.
        """
        if plane not in ("XY", "XZ", "YZ"):
            raise ValueError(f"Unsupported working plane: {plane!r}")
        self._working_plane = (plane, float(offset))
        self._renderer.set_working_plane((plane, float(offset)))
        self.render()

    def clear_working_plane(self) -> None:
        """Return to unfiltered snap (iso / full-3D mode)."""
        self._working_plane = None
        self._renderer.set_working_plane(None)
        self.render()

    def working_plane_type(self) -> str | None:
        """Return the current working-plane axis code, or None if off."""
        return self._working_plane[0] if self._working_plane is not None else None

    def working_plane_offset(self) -> float | None:
        return self._working_plane[1] if self._working_plane is not None else None

    def set_show_section_extrusions(self, enabled: bool) -> None:
        """SAP2000 parity: Show Extruded View — sweep each frame element's
        section bbox along its axis as a semi-transparent box so the user
        can see section orientation and physical footprint."""
        self._renderer.set_show_section_extrusions(enabled)
        self.render()

    def to_logical_pixels(self, points: np.ndarray) -> np.ndarray | None:
        """Nx3 world points to Nx2 logical pixels (Qt's, origin top-left)."""
        screen = self._project_world_to_screen(np.asarray(points, dtype=float), self.renderer)
        if screen is None:
            return None
        dpr = float(self.devicePixelRatioF()) if hasattr(self, "devicePixelRatioF") else 1.0
        return np.column_stack([screen[:, 0], self._device_height(dpr) - screen[:, 1]]) / dpr

    def set_masonry_selection(self, ids: Collection[int]) -> None:
        """Draw the masonry walls in ``ids`` as selected."""
        self._renderer.set_masonry_selection(ids)

    def set_display_options(self, *, show_node_labels: bool, show_element_labels: bool) -> None:
        """Toggle viewport labels such as node and element names."""
        self._renderer.set_display_options(
            show_node_labels=show_node_labels,
            show_element_labels=show_element_labels,
        )
        self._settings = self._renderer.settings
        self.render()

    # ── per-viewport settings, hiding and zoom ──────────────────────
    @property
    def view_settings(self) -> ViewSettings:
        """Visibility toggles and colours of this viewport."""
        return self._settings

    def set_view_settings(self, settings: ViewSettings) -> None:
        """Adopt ``settings``: background, colours and visibility in one go."""
        self._settings = settings
        # QtInteractor.set_background is typed through a descriptor wrapper that
        # mypy cannot resolve; the call itself is the one the scene furniture
        # already makes.
        top, bottom = self._background_for(settings)
        self.set_background(bottom, top=top)  # type: ignore[arg-type]
        self._renderer.set_settings(settings)
        self.render()

    def _background_for(self, settings: ViewSettings) -> tuple[str, str]:
        """(top, bottom): the project's, unless it is the default one.

        Opening a project used to paint its default light gradient over the
        dark theme; a colour the user picked in View → Colors still wins.
        """
        defaults = ViewSettings()
        if (settings.background_top, settings.background_bottom) == (
            defaults.background_top,
            defaults.background_bottom,
        ):
            return self._style.background_top, self._style.background_bottom
        return settings.background_top, settings.background_bottom

    def set_result_label(self, text: str | None) -> None:
        """Name the results on screen in the top-left corner (None: the load pattern drawn)."""
        self._result_caption = (text or "").strip()
        self._update_overlays()

    def set_case_label_visible(self, on: bool) -> None:
        """View → Show Case Label: the case or load pattern in the top-left corner."""
        self._case_label_on = on
        self._case_label.set_on(on)
        self._update_overlays()
        self.render()

    def _on_hidden_patterns(self, hidden: frozenset[int]) -> None:
        """A box of the pattern key changed: remember it and draw the loads again."""
        remember_hidden(self.project_key(), hidden)
        self._renderer.refresh_loads()
        self.render()

    def set_frame_note(self, text: str | None) -> None:
        """One line in the bottom-left corner of the frames of an exported video."""
        self._frame_note.set_lines([[Run(text)]] if text else [])
        self._update_overlays()

    @property
    def case_label_text(self) -> str:
        """The label's whole text, whether or not it is shown or elided."""
        lines = self._case_label.lines
        return lines[0] if lines else ""

    def _update_overlays(self) -> None:
        """Redraw the corner texts for this viewport's size, scaling and style."""
        self._case_label.set_lines([[Run(self._result_caption)]] if self._result_caption else [])
        hidden = hidden_patterns(self.project_key())
        rows = [PatternEntry(i, n, c, i in hidden) for i, n, c in self._renderer.load_key_rows]
        self._pattern_key.set_entries(rows, self._style)
        self._pattern_key.setVisible(bool(rows) and self._case_label_on)
        self._color_key.set_lines([[Run(name, color)] for name, color in self._renderer.color_key])
        dpr = float(self.devicePixelRatioF())
        for overlay in (self._case_label, self._color_key, self._frame_note):
            overlay.update(self._style, float(self.width()), dpr)
        # Loads drawn under a case name (results in memory) keep their key, below the name.
        label_height = self._case_label.size[1] / dpr
        self._pattern_key.place(MARGIN + label_height + MARGIN / 2 if label_height else MARGIN)

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Elide the corner texts to the new width."""
        super().resizeEvent(event)
        if getattr(self, "_frame_note", None) is not None:
            self._update_overlays()
        timer = getattr(self, "_screen_scale_timer", None)
        if timer is not None:
            timer.start()

    def _on_camera_modified(self, *_args: Any) -> None:
        """Debounce camera changes into one screen-scale refresh."""
        timer = getattr(self, "_screen_scale_timer", None)
        if timer is not None:
            timer.start()

    def _refresh_screen_sizes(self) -> None:
        if self._renderer.refresh_screen_sizes():
            self.render()

    def set_hidden(self, *, nodes: set[int], elements: set[int]) -> None:
        """Hide these ids in this viewport only (the project is untouched)."""
        self._renderer.set_hidden(nodes, elements)
        self.render()

    @property
    def hidden(self) -> tuple[frozenset[int], frozenset[int]]:
        """``(nodes, elements)`` hidden in this viewport."""
        return self._renderer.hidden

    #: One step of View → Rotate, in degrees.
    ROTATE_STEP_DEG = 15.0
    #: Spin: degrees per tick and tick interval (ms) — about 50 degrees a second.
    SPIN_STEP_DEG = 2.0
    SPIN_INTERVAL_MS = 40

    def orbit(self, azimuth: float = 0.0, elevation: float = 0.0) -> None:
        """Turn the camera about the focal point: ``azimuth`` about the view-up
        axis (left/right), ``elevation`` about the horizontal screen axis (up/down).
        The model does not move; only the point of view does."""
        camera = self.camera
        if camera is None:
            return
        if azimuth:
            camera.Azimuth(azimuth)
        if elevation:
            camera.Elevation(elevation)
            camera.OrthogonalizeViewUp()
        self.renderer.ResetCameraClippingRange()
        self.render()

    def release(self) -> None:
        """Finalize the render window now, while this widget and its OpenGL context exist.

        A closed window is destroyed later, by Qt's deferred delete. Left to that,
        the render window is torn down in the middle of whatever runs next, and the
        next canvas to render dies with a segmentation fault. Call it when the window
        that holds the canvas closes; the canvas does not render again.
        """
        for name in ("_screen_scale_timer", "_spin_timer"):
            timer = getattr(self, name, None)
            if timer is not None:
                timer.stop()
        self.close()

    def set_spinning(self, on: bool) -> None:
        """Turn the view continuously about the vertical axis until switched off."""
        timer = getattr(self, "_spin_timer", None)
        if timer is None:
            timer = self._spin_timer = QTimer(self)
            timer.setInterval(self.SPIN_INTERVAL_MS)
            timer.timeout.connect(lambda: self.orbit(azimuth=self.SPIN_STEP_DEG))
        if on:
            timer.start()
        else:
            timer.stop()

    @property
    def is_spinning(self) -> bool:
        timer = getattr(self, "_spin_timer", None)
        return bool(timer is not None and timer.isActive())

    def zoom_in(self, factor: float = 1.25) -> None:
        """Dolly the camera towards the model."""
        camera = self.camera
        if camera is None:
            return
        camera.Zoom(factor)
        self.render()

    def zoom_out(self, factor: float = 1.25) -> None:
        """Dolly the camera away from the model."""
        camera = self.camera
        if camera is None:
            return
        camera.Zoom(1.0 / factor)
        self.render()

    def set_default_selection_enabled(self, enabled: bool) -> None:
        """When False, picks fire ``nodePicked``/``elementPicked`` but the
        canvas does NOT auto-update :attr:`selection`. Tools toggle this
        off so they can interpret picks themselves.
        """
        self._default_selection_enabled = enabled

    # ── internals ───────────────────────────────────────────────────
    def _build_scene_furniture(self) -> None:
        # SAP2000 parity: no default bounding-box grid / axis-label furniture.
        # The user's own GridSystem is the only reference overlay shown; the
        # small corner orientation triad is kept because SAP also has one.
        self.set_background(self._style.background_bottom, top=self._style.background_top)
        self.view_isometric()

    def _project_world_to_screen(
        self,
        points: np.ndarray,
        renderer: Any,
    ) -> np.ndarray | None:
        """Project Nx3 world points to Nx2 viewport pixel coordinates.

        Uses VTK's coordinate transform — the same one the renderer uses
        to put pixels on the screen, so it accounts for current camera,
        zoom, pan, viewport size, and HiDPI scaling.
        """
        if points.size == 0:
            return None
        try:
            # The frozen desktop bundle deliberately excludes the flat ``vtk``
            # shim (packaging/opensees-studio.spec); the modules namespace is
            # what ships. Importing ``vtk`` here made every single-click pick
            # fail silently in the bundle while box selection still worked.
            from vtkmodules.vtkRenderingCore import vtkCoordinate

            coord = vtkCoordinate()
            coord.SetCoordinateSystemToWorld()
            out = np.empty((points.shape[0], 2), dtype=float)
            for i, p in enumerate(points):
                coord.SetValue(float(p[0]), float(p[1]), float(p[2]))
                px = coord.GetComputedDoubleDisplayValue(renderer)  # not rounded to a pixel
                out[i, 0] = float(px[0])
                out[i, 1] = float(px[1])
            return out
        except Exception:
            return None

    def world_on_working_plane(self, cx: float, cy: float) -> tuple[float, float, float] | None:
        """Where a click at device pixel ``(cx, cy)`` meets the working plane.

        ``(cx, cy)`` is in VTK display coordinates (origin bottom-left, device
        pixels), the same convention :meth:`_project_world_to_screen` produces.
        The plane is the active level — plan or elevation — or ``Z = 0`` when no
        level is set, which is where a 2D model is drawn from the start.

        Returns ``None`` when the ray is parallel to that plane (a level seen
        edge-on), because then the click has no well-defined point on it.
        """
        try:
            from vtkmodules.vtkRenderingCore import vtkCoordinate

            coord = vtkCoordinate()
            coord.SetCoordinateSystemToDisplay()
            coord.SetValue(float(cx), float(cy), 0.0)
            near = np.asarray(coord.GetComputedWorldValue(self.renderer)[:3], dtype=float)
            coord.SetValue(float(cx), float(cy), 1.0)
            far = np.asarray(coord.GetComputedWorldValue(self.renderer)[:3], dtype=float)
        except Exception:
            return None

        direction = far - near
        if not np.any(np.abs(direction) > 1e-12):
            return None
        if self._working_plane is not None:
            plane, offset = self._working_plane
            axis = {"XY": 2, "XZ": 1, "YZ": 0}[plane]
        else:
            axis, offset = 2, 0.0
        if abs(direction[axis]) < 1e-12:
            return None  # looking along the plane: no single point
        t = (float(offset) - near[axis]) / direction[axis]
        point = near + t * direction
        point[axis] = float(offset)
        return (float(point[0]), float(point[1]), float(point[2]))

    def _dispatch_pick(self, kind: str, entity_id: int) -> None:
        # A click accumulates: the usual gesture is building a selection, not
        # restarting it. Ctrl takes one item out, and Ctrl on something that is
        # not selected does nothing.
        remove = self._is_additive_modifier()
        if kind == "node":
            if self._default_selection_enabled:
                if remove:
                    if entity_id in self.selection.nodes:
                        self.selection.toggle_node(entity_id)
                else:
                    self.selection.select_node(entity_id, additive=True)
            self.nodePicked.emit(entity_id)
        elif kind == "element":
            if self._default_selection_enabled:
                if remove:
                    if entity_id in self.selection.elements:
                        self.selection.toggle_element(entity_id)
                else:
                    self.selection.select_element(entity_id, additive=True)
            self.elementPicked.emit(entity_id)

    def _is_additive_modifier(self) -> bool:
        """True if Ctrl or Shift was held during the most recent left-click."""
        mods = getattr(self, "_press_modifiers", Qt.KeyboardModifier.NoModifier)
        return bool(
            mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        )
