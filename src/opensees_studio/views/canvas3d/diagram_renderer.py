"""Force diagram overlay renderer.

Draws N/V/M diagrams as colored polygon ribbons attached perpendicular
to each frame element. This is a separate concern from the main
:class:`ModelRenderer`: diagrams are an overlay layer that gets shown
on top of the existing model rendering, not a replacement for it.

Convention:
- Axial (N) diagrams are drawn along the element's axis as a thin tube
  whose radius scales with |N|. Sign is shown by color: tension is positive
  (red), compression negative (blue), as everywhere an axial force is shown
  (``services.element_forces.AXIAL_SIGN``); the colour bar's title says so.
- Shear/moment diagrams are drawn perpendicular to the element. The
  perpendicular direction depends on the component:
  * V2 / M3 → drawn in local-y direction (in-plane for 2D models).
  * V3 / M2 → drawn in local-z direction (out-of-plane for 2D).
  * T → drawn around the axis as a ribbon (visualised as V2-style for now).
- The diagram polygon goes from the element line out to the value-scaled
  perpendicular offset and back, forming a filled triangle/trapezoid per
  element. A member with no span load interpolates linearly between its end
  values; one under span loads carries intermediate stations
  (``DiagramData.stations``) and is drawn as a strip of such trapezoids, so a
  moment diagram is parabolic under a uniform load and piecewise under points.
"""

from __future__ import annotations

import contextlib
import logging
from typing import Any

import numpy as np
import pyvista as pv

from opensees_studio.core import Project, UnitConverter
from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.core.number_format import format_number
from opensees_studio.services.element_forces import DiagramData, ForceComponent

_LOG = logging.getLogger("opensees_studio.diagram")

# Components that draw perpendicular to the element axis vs along it.
_PERPENDICULAR = {
    ForceComponent.V2,
    ForceComponent.V3,
    ForceComponent.M2,
    ForceComponent.M3,
    ForceComponent.T,
}

# Which local axis the value is plotted along (2 = local y, 3 = local z).
_LOCAL_AXIS = {
    ForceComponent.V2: 2,
    ForceComponent.M3: 2,
    ForceComponent.V3: 3,
    ForceComponent.M2: 3,
    ForceComponent.T: 2,
}


class DiagramRenderer:
    """Renders a single :class:`DiagramData` overlay on a PyVista plotter.

    Lifecycle:
    - ``render(project, data, scale)`` paints the diagram. Replaces any
      previously rendered overlay.
    - ``clear()`` removes the overlay.
    """

    def __init__(self, plotter: Any) -> None:
        self._plotter = plotter
        self._actor: Any = None
        self._label_actor: Any = None

    # ── public ──────────────────────────────────────────────────────
    @property
    def is_drawn(self) -> bool:
        """True while a diagram overlay is on the plotter."""
        return self._actor is not None

    def render(self, project: Project, data: DiagramData, scale: float) -> None:
        """Build and display the diagram for ``data`` at ``scale``."""
        self.clear()
        if data.element_ids.size == 0:
            return
        if data.abs_max <= 0.0:
            # All values are zero → no diagram to draw. This is normal —
            # e.g. asking for "torsion" on a planar bending model. Log
            # a hint so the user understands the empty viewport.
            _LOG.info(
                "All '%s' values are zero for this analysis step — nothing to draw.",
                data.component.name,
            )
            return

        node_pos = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
        elem_lookup = {e.id: e for e in project.elements}

        is_perpendicular = data.component in _PERPENDICULAR
        axis_id = _LOCAL_AXIS.get(data.component, 2)

        polys: list[np.ndarray] = []  # vertex arrays for each polygon
        # One value per vertex: the value at its station, so the colour follows the
        # diagram along the member (an average per polygon put a member in double
        # curvature, +M at one end and -M at the other, at the neutral colour).
        scalars: list[float] = []
        for k, eid in enumerate(data.element_ids):
            elem = elem_lookup.get(int(eid))
            if elem is None:
                continue
            if len(elem.nodes) != 2:
                # A face element has no i/j ends to draw a station plot
                # between. `extract_diagram_data` already leaves them out;
                # this keeps a stale or hand-built `DiagramData` from raising
                # `ValueError: too many values to unpack` inside a Qt slot,
                # which takes the whole application down.
                continue
            n_i, n_j = elem.nodes
            angle = float(getattr(elem, "local_axis_angle", 0.0) or 0.0)
            pi, pj = data.ends.get(int(eid)) or (node_pos.get(n_i), node_pos.get(n_j))
            if pi is None or pj is None:
                continue
            v_i = data.values_i[k] * scale
            v_j = data.values_j[k] * scale

            if is_perpendicular:
                perp = self._local_perp(pi, pj, axis_id, project.ndm, angle)
                if perp is None:
                    continue
                station = data.stations.get(int(eid))
                if station is not None:
                    # A strip of trapezoids along the member, one per pair of stations.
                    s_arr, v_arr = station
                    for n in range(len(s_arr) - 1):
                        if s_arr[n + 1] - s_arr[n] <= 0.0:
                            continue  # a jump under a point load: no area
                        p0 = pi + (pj - pi) * s_arr[n]
                        p1 = pi + (pj - pi) * s_arr[n + 1]
                        polys.append(
                            np.vstack(
                                [
                                    p0,
                                    p1,
                                    p1 + perp * v_arr[n + 1] * scale,
                                    p0 + perp * v_arr[n] * scale,
                                ]
                            )
                        )
                        v0, v1 = float(v_arr[n]), float(v_arr[n + 1])
                        scalars += [v0, v1, v1, v0]
                    continue
                # Trapezoid: i, j, j+perp*v_j, i+perp*v_i
                quad = np.vstack([pi, pj, pj + perp * v_j, pi + perp * v_i])
                polys.append(quad)
                ends = (float(data.values_i[k]), float(data.values_j[k]))
                scalars += [ends[0], ends[1], ends[1], ends[0]]
            else:
                # Axial: thin perpendicular rectangle (constant width visualises
                # sign via color); use local-y axis for the perpendicular.
                perp = self._local_perp(pi, pj, 2, project.ndm, angle)
                if perp is None:
                    continue
                width = abs(v_i) * 0.5  # half-width fall-off
                if width == 0.0:
                    width = abs(v_j) * 0.5
                if width == 0.0:
                    continue
                quad = np.vstack(
                    [
                        pi - perp * width,
                        pj - perp * width,
                        pj + perp * width,
                        pi + perp * width,
                    ]
                )
                polys.append(quad)
                ends = (float(data.values_i[k]), float(data.values_j[k]))
                scalars += [ends[0], ends[1], ends[1], ends[0]]

        if not polys:
            return

        # Values reach the colour bar and the point labels in *display* units:
        # the geometry above is a visual multiplier on the raw model values, so
        # converting the drawn offsets too would resize the ribbon every time
        # the user switched units. Only what is read off the diagram converts.
        converter = UnitConverter.of(project.meta)
        kind = data.component.quantity_kind
        factor = converter.factor(kind)
        unit = converter.labels.moment if kind == "moment" else converter.labels.force
        scaled = [value * factor for value in scalars]

        # Assemble all polygons into a single PolyData (one quad per element).
        all_pts = np.vstack(polys)
        # vtkPolyData face encoding: [n_pts_in_face, p0, p1, p2, p3, ...]
        faces = []
        offset = 0
        for q in polys:
            n = len(q)
            faces.append(n)
            faces.extend(range(offset, offset + n))
            offset += n
        faces_arr = np.asarray(faces, dtype=np.int64)
        mesh = pv.PolyData(all_pts, faces_arr)
        mesh.point_data["value"] = np.asarray(scaled, dtype=float)

        # Symmetric color range so zero stays at the colormap mid-point, reaching
        # the largest end or station value (what the labels show).
        vmax = max(float(np.max(np.abs(scaled))), abs(data.abs_max * factor)) or 1.0
        # Defensive: accept either ForceComponent enum or its name string.
        comp_label = (
            data.component.value if hasattr(data.component, "value") else str(data.component)
        )
        self._actor = self._plotter.add_mesh(
            mesh,
            scalars="value",
            cmap="coolwarm",
            clim=(-vmax, vmax),
            show_scalar_bar=True,
            scalar_bar_args={"title": _legend_title(comp_label, unit), "n_labels": 5},
            opacity=0.85,
            edge_color="#222222",
            show_edges=True,
            line_width=0.5,
            pickable=False,
            render=False,
        )

        # ── Numerical labels at the global min and max element ends. ──
        self._label_actor = self._add_value_labels(project, data, scale)

    def _add_value_labels(self, project: Project, data: DiagramData, scale: float) -> Any:
        """Annotate the diagram's extreme ends with their numerical values.

        Avoids visual clutter by labelling only the two ends carrying the
        global maximum and minimum values. Skips if there's no
        non-zero value to highlight.
        """
        # Pair each end value with the world-space label position
        # (element end + perpendicular offset, if applicable).
        node_pos = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
        elem_lookup = {e.id: e for e in project.elements}
        is_perp = data.component in _PERPENDICULAR
        axis_id = _LOCAL_AXIS.get(data.component, 2)

        candidates: list[tuple[float, np.ndarray]] = []  # (value, position)
        for k, eid in enumerate(data.element_ids):
            elem = elem_lookup.get(int(eid))
            if elem is None or len(elem.nodes) != 2:
                continue  # same reason as in `render`: faces have no two ends
            n_i, n_j = elem.nodes
            angle = float(getattr(elem, "local_axis_angle", 0.0) or 0.0)
            pi, pj = data.ends.get(int(eid)) or (node_pos.get(n_i), node_pos.get(n_j))
            if pi is None or pj is None:
                continue
            points = [(pi, data.values_i[k]), (pj, data.values_j[k])]
            station = data.stations.get(int(eid))
            if station is not None and is_perp:
                # The peak between the ends (mid-span moment) is what a reader looks for.
                s_arr, v_arr = station
                for n in (int(np.argmax(v_arr)), int(np.argmin(v_arr))):
                    points.append((pi + (pj - pi) * s_arr[n], v_arr[n]))
            for end_pt, val in points:
                if is_perp:
                    perp = self._local_perp(pi, pj, axis_id, project.ndm, angle)
                    label_pos = end_pt + (perp * val * scale if perp is not None else 0)
                else:
                    label_pos = end_pt
                candidates.append((float(val), np.asarray(label_pos)))

        if not candidates:
            return None

        # Pick the global max and min by value.
        vals = np.array([c[0] for c in candidates])
        idx_max = int(np.argmax(vals))
        idx_min = int(np.argmin(vals))
        # If max == min (all equal) just one label; skip the dup.
        unique_indices = [idx_max] if idx_max == idx_min else [idx_max, idx_min]
        positions = np.vstack([candidates[i][1] for i in unique_indices])
        # Positions stay in model units (they belong to the geometry); the text
        # reads in display units, like the colour bar above it. Ordering is
        # unaffected: a unit change is a positive factor on every value.
        factor = UnitConverter.of(project.meta).factor(data.component.quantity_kind)
        labels = [self._format_value(candidates[i][0] * factor) for i in unique_indices]

        try:
            return self._plotter.add_point_labels(
                positions,
                labels,
                font_size=14,
                point_size=0,  # don't draw the underlying points
                shape=None,
                always_visible=True,
                pickable=False,
                render=False,
            )
        except Exception:
            return None

    @staticmethod
    def _format_value(v: float) -> str:
        """Engineering-style formatting: 1.23e3 N → '1.23k', 4.5e6 → '4.50M'."""
        absv = abs(v)
        if absv == 0.0:
            return "0"
        if absv >= 1e9:
            return f"{v / 1e9:.2f}G"
        if absv >= 1e6:
            return f"{v / 1e6:.2f}M"
        if absv >= 1e3:
            return f"{v / 1e3:.2f}k"
        if absv >= 1.0:
            return f"{v:.2f}"
        return f"{format_number(v)}"

    def clear(self) -> None:
        if self._actor is not None:
            try:
                self._plotter.remove_actor(self._actor, render=False)
                self._plotter.remove_scalar_bar()
            except Exception:
                pass
            self._actor = None
        if self._label_actor is not None:
            with contextlib.suppress(Exception):
                self._plotter.remove_actor(self._label_actor, render=False)
            self._label_actor = None

    # ── helpers ─────────────────────────────────────────────────────
    @staticmethod
    def _local_perp(
        pi: np.ndarray, pj: np.ndarray, axis: int, ndm: int = 3, angle: float = 0.0
    ) -> np.ndarray | None:
        """Unit vector perpendicular to the element axis.

        ``axis`` selects which local perpendicular axis (2 = local y, 3 = local z).
        The axes are the same ones the runner emits, including the member's
        local-axis rotation.
        """
        axes = frame_local_axes(ndm, pi.tolist(), pj.tolist(), angle)
        if axes is None:
            return None
        return axes[1 if axis == 2 else 2]


def _legend_title(component: str, unit: str) -> str:
    """The colour bar's title: the component and its unit, and for the axial force the
    sign convention (tension positive)."""
    if component == "N":
        return f"N [{unit}], tension +"
    return f"{component} [{unit}]"
