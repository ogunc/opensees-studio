"""What the canvas draws of a result is the stored result (slice 26 audit).

Examples covering every kind of drawing (2D and 3D frames, a truss, quads, a rigid
diaphragm, a pushover and modes) are solved here, and what the renderers hand the
plotter is compared with the stored results, read independently:

- deformed shape: every joint at its position plus the scale times its displacement
  (global components, ``core.plane``), each bent member's polyline starting and
  ending on its moved joints; a mode shape likewise;
- force diagrams: each ordinate is the diagram value times the scale, drawn along the
  member's local axis the component bends about (positive towards +y or +z), the
  axial force as a band as wide as it at each end; the colour bar reaches the
  largest magnitude drawn (symmetric about zero, so the middle colour is zero); the
  two labels are the true maximum and minimum, in the display units;
- shell contours: the colour bar covers the smallest and largest value drawn and
  reaches the extreme;
- reactions: one arrow per support that carries a force, along the stored reaction.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvista")
pytest.importorskip("openseespy.opensees")

import pyvista as pv

from opensees_studio.core.diaphragms import constrained_node_ids
from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.core.number_format import format_number
from opensees_studio.core.plane import dof_indices
from opensees_studio.core.reactions import reaction_rows, support_node_ids
from opensees_studio.core.units import UnitConverter, UnitSystem
from opensees_studio.core.view_settings import ViewSettings
from opensees_studio.services import load_project
from opensees_studio.services.deformation import modal_to_deformation, static_to_deformation
from opensees_studio.services.element_forces import ForceComponent, extract_diagram_data
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.results import ModalResults, PushoverResults, StaticResults
from opensees_studio.services.shell_fields import SHELL_FIELDS as FIELDS
from opensees_studio.views.canvas3d.diagram_renderer import (
    _LOCAL_AXIS,
    _PERPENDICULAR,
    DiagramRenderer,
)
from opensees_studio.views.canvas3d.model_renderer import ModelRenderer, RendererMode
from opensees_studio.views.canvas3d.shell_contour_renderer import ShellContourRenderer
from tests.gui.test_canvas_audit import LABELS, MESHES, _arrows, _record_labels

pytestmark = pytest.mark.gui

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
SOLVED = (
    "basic_truss",
    "beam_quad_2d",
    "building_3storey_diaphragm",
    "elastic_frame",
    "portal_pushover",
    "space_frame_3d",
    "steel_frame_design",
)
COMPONENTS = tuple(ForceComponent)


@pytest.fixture(scope="module")
def plotter():  # type: ignore[no-untyped-def]
    plot = pv.Plotter(off_screen=True, window_size=(400, 300))
    yield plot
    plot.close()


@pytest.fixture(scope="module", params=SOLVED)
def solved(request):  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / f"{request.param}.osmodel")
    results = {}
    for case in project.analyses:
        if case.type in ("Static", "Pushover", "Modal"):
            results[case.id] = OpenSeesRunner(project).run(case)
    return project, results


def _global(project: Any, row: np.ndarray) -> np.ndarray:
    """The six global components of a stored row (OpenSees' DOF order)."""
    full = np.zeros(6)
    full[list(dof_indices(project.ndm, project.ndf))] = row[: project.ndf]
    return full


def _check_shape(plotter: Any, project: Any, source: Any, translations: dict) -> None:
    renderer = ModelRenderer(plotter, settings=ViewSettings(show_grids=False))
    renderer.render(project)
    renderer.set_mode(RendererMode.DEFORMED, source)
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    points = np.asarray(renderer._node_pd.points)
    for row, nid in enumerate(renderer._node_ids_ordered):
        expected = coords[nid] + source.scale * translations[nid]
        assert np.allclose(points[row], expected, atol=1e-5 * (1 + np.abs(expected).max())), nid
    pd = renderer._frame_pd
    if pd is None:
        return
    moved = dict(zip(renderer._node_ids_ordered, points, strict=True))
    cells, k = np.asarray(pd.lines), 0
    elements = {e.id: e for e in project.elements}
    for eid in renderer._frame_ids_ordered:
        n = int(cells[k])
        first, last = pd.points[cells[k + 1]], pd.points[cells[k + n]]
        i, j = elements[eid].nodes
        tol = 1e-5 * (1 + np.abs(moved[i]).max() + np.abs(moved[j]).max())
        assert np.allclose(first, moved[i], atol=tol) and np.allclose(last, moved[j], atol=tol), eid
        k += n + 1


def test_the_deformed_shape_is_the_stored_displacement(plotter: Any, solved: Any) -> None:
    project, results = solved
    for res in results.values():
        if not isinstance(res, StaticResults | PushoverResults):
            continue
        scale = 37.0
        source = static_to_deformation(project, res, scale=scale)
        translations = {
            nid: _global(project, np.atleast_2d(disp)[-1])[:3]
            for nid, disp in res.node_disp.items()
        }
        _check_shape(plotter, project, source, translations)


def test_a_mode_shape_is_the_stored_mode(plotter: Any, solved: Any) -> None:
    project, results = solved
    for res in results.values():
        if not isinstance(res, ModalResults):
            continue
        for mode in sorted(res.mode_shapes)[:3]:
            source = modal_to_deformation(project, res, mode=mode - 1, scale=2.0)
            shapes = {
                nid: _global(project, np.asarray(v))[:3] for nid, v in res.mode_shapes[mode].items()
            }
            # The mode is normalised to the model's size: the source's own factor.
            peak = max(float(np.abs(v).max()) for v in shapes.values())
            if peak == 0.0:
                continue
            factor = float(np.abs(source.displacements).max()) / peak
            _check_shape(plotter, project, source, {nid: factor * v for nid, v in shapes.items()})


def _expected_polygons(project: Any, data: Any, scale: float) -> list[np.ndarray]:
    nodes = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    elements = {e.id: e for e in project.elements}
    out = []
    perpendicular = data.component in _PERPENDICULAR
    axis = 1 if _LOCAL_AXIS.get(data.component, 2) == 2 else 2
    for k, eid in enumerate(data.element_ids):
        element = elements[int(eid)]
        pi, pj = data.ends.get(int(eid)) or (nodes[element.nodes[0]], nodes[element.nodes[1]])
        angle = float(getattr(element, "local_axis_angle", 0.0) or 0.0)
        axes = frame_local_axes(project.ndm, tuple(pi), tuple(pj), angle)
        if axes is None:
            continue
        vi, vj = data.values_i[k] * scale, data.values_j[k] * scale
        if perpendicular:
            perp = axes[axis]
            station = data.stations.get(int(eid))
            if station is not None:
                s, v = station
                for n in range(len(s) - 1):
                    if s[n + 1] - s[n] <= 0.0:
                        continue
                    p0, p1 = pi + (pj - pi) * s[n], pi + (pj - pi) * s[n + 1]
                    out.append(
                        np.vstack([p0, p1, p1 + perp * v[n + 1] * scale, p0 + perp * v[n] * scale])
                    )
                continue
            out.append(np.vstack([pi, pj, pj + perp * vj, pi + perp * vi]))
        else:
            perp = axes[1]
            wi, wj = abs(vi) / 2, abs(vj) / 2
            if wi == 0.0 and wj == 0.0:
                continue
            out.append(np.vstack([pi - perp * wi, pj - perp * wj, pj + perp * wj, pi + perp * wi]))
    return out


@pytest.mark.parametrize("units", [None, UnitSystem.US_FT_KIP])
def test_force_diagrams_are_the_stored_forces(plotter: Any, solved: Any, units: Any) -> None:
    project, results = solved
    project = project.model_copy(deep=True)
    project.meta.display_units = units
    converter = UnitConverter.of(project.meta)
    for res in results.values():
        if not isinstance(res, StaticResults):
            continue
        for component in COMPONENTS:
            data = extract_diagram_data(project, res, component, stations=True)
            if data.element_ids.size == 0 or data.abs_max <= 0.0:
                continue
            plotter.clear()
            _record_labels(plotter)
            diagram = DiagramRenderer(plotter)
            scale = 0.123 / data.abs_max
            diagram.render(project, data, scale)
            mesh = MESHES[id(diagram._actor)]
            expected = _expected_polygons(project, data, scale)
            assert mesh.n_cells == len(expected), component
            drawn = np.asarray(mesh.points).reshape(-1, 3)
            assert np.allclose(drawn, np.vstack(expected), atol=1e-5), component
            # The colour bar: symmetric about zero, reaching the largest magnitude.
            factor = converter.factor(component.quantity_kind)
            values = [*data.values_i, *data.values_j]
            for _s, v in data.stations.values():
                values += list(v)
            values = np.asarray(values) * factor
            low, high = diagram._actor.mapper.scalar_range  # the clim given
            assert high == pytest.approx(-low) and high == pytest.approx(np.abs(values).max())
            # The labels: the largest and the smallest value, as every number is shown.
            ends = np.asarray([*data.values_i, *data.values_j]) * factor
            candidates = values if component in _PERPENDICULAR else ends
            texts = LABELS["None"][1]
            want = {format_number(float(candidates.max())), format_number(float(candidates.min()))}
            assert set(texts) == want, (component, texts, want)


def test_shell_contours_cover_what_is_drawn(plotter: Any, solved: Any) -> None:
    project, results = solved
    for res in results.values():
        if not isinstance(res, StaticResults) or not res.element_stresses:
            continue
        for field in FIELDS:
            plotter.clear()
            _record_labels(plotter)
            contour = ShellContourRenderer(plotter)
            contour.render(project, res, field.key)
            if contour.range is None:
                continue
            values = np.asarray(MESHES[id(contour._actor)].point_data["value"])
            low, high = contour.range
            assert low <= values.min() + 1e-12 and values.max() <= high + 1e-12, field.key
            extreme = np.abs(values).max()
            if values.min() < 0.0 < values.max():
                assert high == pytest.approx(extreme) and low == pytest.approx(-extreme), field.key
            elif values.min() != values.max():
                assert (low, high) == pytest.approx((values.min(), values.max())), field.key


def test_the_supports_reactions_are_the_stored_ones(plotter: Any, solved: Any) -> None:
    project, results = solved
    for res in results.values():
        if not isinstance(res, StaticResults):
            continue
        plotter.clear()
        renderer = ModelRenderer(plotter, settings=ViewSettings(show_grids=False))
        renderer.render(project)
        renderer.set_reactions(reaction_rows(project, res.node_reaction), show=True)
        coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
        forces = {
            nid: _global(project, np.atleast_2d(values)[-1])[:3]
            for nid, values in res.node_reaction.items()
            if nid in coords
        }
        supports = support_node_ids(project)
        largest = max(np.linalg.norm(f) for f in forces.values())
        tied = {n for d in project.diaphragms for n in constrained_node_ids(project, d)}
        for tie in (*project.diaphragms, *project.mp_constraints, *project.rigid_links):
            tied |= {tie.retained_node, getattr(tie, "constrained_node", tie.retained_node)}
        # What is left out is a tie's force, or what the solve leaves at a free joint: up to
        # 0.2 % of a reaction for a P-Delta case solved in one Linear step.
        for nid, force in forces.items():
            assert nid in supports | tied or np.linalg.norm(force) <= 1e-2 * largest, nid
        expected = [
            (coords[nid], force / np.linalg.norm(force))
            for nid, force in forces.items()
            if nid in supports and np.linalg.norm(force) > 0.0
        ]
        tips, dirs = _arrows(plotter, "reactions_forces")
        assert len(tips) == len(expected)
        for tip, direction in zip(tips, dirs, strict=True):
            assert any(
                np.allclose(tip, p, atol=1e-5) and np.allclose(direction, d, atol=1e-5)
                for p, d in expected
            ), (tip, direction)
