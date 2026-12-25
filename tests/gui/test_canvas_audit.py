"""What the canvas draws is what the model holds (slice 26 audit).

The scene is read, not its pixels: the polydata and glyphs the renderer hands the
plotter, by actor name, for every project in ``examples/`` (a new example is covered
by being there). Compared with the model:

- joints, members and shells: one point or cell each, at the joint coordinates,
  and none for a hidden object;
- supports and masses: one glyph per object at its joint, a support's glyph the
  one for the degrees of freedom it holds;
- loads: one arrow per joint or member point load of each visible pattern, along
  the load as defined (a member load in the member's local axes, the axes the
  analysis uses), with the value beside it equal to the load in the display units;
- local axes: the triad of each member is the analysis's local axes;
- every visibility switch hides exactly its own actors.

The solved half (deformed shapes, force diagrams, contours, reactions and mode
shapes against the stored results) is ``test_canvas_results_audit.py``.
"""

from __future__ import annotations

import itertools
from pathlib import Path
from typing import Any

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvista")

import pyvista as pv

from opensees_studio.core import PlainLoadPattern
from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.core.load_display import format_force
from opensees_studio.core.units import UnitConverter, UnitSystem
from opensees_studio.core.view_settings import ViewSettings
from opensees_studio.services import load_project
from opensees_studio.views.canvas3d.model_renderer import (
    _FRAME_CLASSES,
    ModelRenderer,
    _support_flags,
)
from opensees_studio.views.canvas3d.support_glyphs import support_glyph

pytestmark = pytest.mark.gui

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
STEMS = sorted(p.stem for p in EXAMPLES.glob("*.osmodel"))
TOL = 1e-9
#: Every switch of ViewSettings that adds an overlay, with the actors it owns.
SWITCHES: dict[str, tuple[str, ...]] = {
    "show_supports": ("supports_", "support_springs", "bed_springs"),
    "show_masses": ("joint_masses",),
    "show_local_axes": ("local_axes",),
    "show_loads": ("loads_",),
}
ALL_ON = {
    "show_local_axes": True,
    "show_masses": True,
    "show_load_values": True,
    "show_grids": False,
}


@pytest.fixture(scope="module")
def plotter():  # type: ignore[no-untyped-def]
    plot = pv.Plotter(off_screen=True, window_size=(400, 300))
    yield plot
    plot.close()


#: The point labels of the last render, by actor name: ``(points, texts)``.
LABELS: dict[str, tuple[np.ndarray, list[str]]] = {}


def _render(plotter: Any, project: Any, **settings: Any) -> ModelRenderer:
    plotter.clear()
    _record_labels(plotter)
    renderer = ModelRenderer(plotter, settings=ViewSettings(**{**ALL_ON, **settings}))
    renderer.render(project)
    return renderer


#: The mesh each actor of the last render was given, by ``id(actor)``: a mapper's input
#: is only filled when the scene is drawn.
MESHES: dict[int, Any] = {}


def _record_labels(plotter: Any) -> None:
    LABELS.clear()
    MESHES.clear()
    if getattr(plotter, "_audit_wrapped", False):
        return
    add = plotter.add_point_labels
    add_mesh = plotter.add_mesh

    def recorded(points: Any, labels: Any, *args: Any, **kwargs: Any) -> Any:
        LABELS[str(kwargs.get("name"))] = (
            np.asarray(points, dtype=float),
            [str(t) for t in labels],
        )
        return add(points, labels, *args, **kwargs)

    def recorded_mesh(mesh: Any, *args: Any, **kwargs: Any) -> Any:
        actor = add_mesh(mesh, *args, **kwargs)
        MESHES[id(actor)] = mesh
        return actor

    plotter.add_point_labels = recorded
    plotter.add_mesh = recorded_mesh
    plotter._audit_wrapped = True


def _mesh(plotter: Any, name: str) -> Any:
    actor = plotter.actors.get(name)
    return None if actor is None else actor.mapper.dataset


def _names(plotter: Any) -> tuple[set[str], int]:
    """The named actors, and how many carry a generated name (``PolyData(Addr=…)``)."""
    names = [str(name) for name in plotter.actors]
    generated = [n for n in names if n.startswith("PolyData(")]
    return set(names) - set(generated), len(generated)


def _coords(project: Any) -> dict[int, np.ndarray]:
    return {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}


def _rows_equal(a: np.ndarray, b: np.ndarray) -> bool:
    """The same set of points, whatever their order, to the float32 the glyphs keep."""
    a, b = np.asarray(a, dtype=float).reshape(-1, 3), np.asarray(b, dtype=float).reshape(-1, 3)
    if a.shape != b.shape:
        return False
    scale = max(1.0, float(np.abs(b).max(initial=0.0)))
    left = list(range(len(b)))
    for p in a:
        hit = next((k for k in left if np.allclose(p, b[k], atol=1e-6 * scale, rtol=0)), None)
        if hit is None:
            return False
        left.remove(hit)
    return True


@pytest.mark.parametrize("stem", STEMS)
def test_joints_members_and_shells(plotter: Any, stem: str) -> None:
    project = load_project(EXAMPLES / f"{stem}.osmodel")
    renderer = _render(plotter, project)
    coords = _coords(project)
    if not project.nodes:
        return
    assert renderer._node_ids_ordered == [n.id for n in project.nodes]
    assert np.allclose(renderer._node_pd.points, [coords[i] for i in renderer._node_ids_ordered])
    frames = [e for e in project.elements if isinstance(e, _FRAME_CLASSES)]
    assert sorted(renderer._frame_ids_ordered) == sorted(e.id for e in frames)
    if frames:
        lines = renderer._frame_pd.lines.reshape(-1, 3)
        points = renderer._frame_pd.points
        by_id = {e.id: e for e in frames}
        for row, eid in zip(lines, renderer._frame_ids_ordered, strict=True):
            i, j = by_id[eid].nodes
            assert np.allclose(points[row[1]], coords[i]) and np.allclose(points[row[2]], coords[j])
    surfaces = [e for e in project.elements if len(e.nodes) >= 3]
    assert len(renderer._surface_ids_ordered) == len(surfaces)


def _one_model_per_element_class() -> dict[str, str]:
    """Element class -> a model of ``test_every_command_form`` that has it: no example holds
    a brick, a triangle, a wall element or most of the bearings."""
    from tests.integration.test_every_command_form import _MODELS

    out: dict[str, str] = {}
    for name in sorted(_MODELS):
        for element in _MODELS[name]().elements:
            out.setdefault(type(element).__name__, name)
    return out


@pytest.mark.parametrize(("cls", "name"), sorted(_one_model_per_element_class().items()))
def test_every_element_class_is_drawn(plotter: Any, cls: str, name: str) -> None:
    """The elements of the class appear and disappear with the element: hiding them all
    leaves fewer actors, or fewer cells, than showing them."""
    from tests.integration.test_every_command_form import _MODELS

    project = _MODELS[name]()

    def cells() -> int:
        return sum(int(mesh.n_cells) for mesh in MESHES.values() if hasattr(mesh, "n_cells"))

    _render(plotter, project)
    shown = cells()
    project.elements = [e for e in project.elements if type(e).__name__ != cls]
    _render(plotter, project)
    assert shown > cells(), f"{cls} is not drawn"


def _support_anchors(plotter: Any, project: Any, renderer: ModelRenderer) -> dict[tuple, list]:
    """The joints each support actor draws a glyph at, by restraint pattern."""
    size = renderer._screen_size(renderer.settings.support_size_percent, minimum=1e-9)
    out: dict[tuple, list] = {}
    labels = ("ux", "uy", "uz", "rx", "ry", "rz")
    for pattern in itertools.product((False, True), repeat=6):
        if not any(pattern):
            continue
        name = "supports_" + "_".join(lab for lab, on in zip(labels, pattern, strict=True) if on)
        mesh = _mesh(plotter, name)
        if mesh is None:
            continue
        glyph = support_glyph(pattern[:3], pattern[3:], size, planar=project.ndm == 2)
        n = len(glyph.points)
        assert mesh.n_points % n == 0, name
        blocks = np.asarray(mesh.points).reshape(-1, n, 3) - glyph.points[None, :, :]
        anchors = blocks[:, 0, :]
        assert np.allclose(blocks, anchors[:, None, :], atol=1e-9 * max(size, 1.0)), name
        out[pattern] = list(anchors)
    return out


@pytest.mark.parametrize("stem", STEMS)
def test_supports_and_masses(plotter: Any, stem: str) -> None:
    project = load_project(EXAMPLES / f"{stem}.osmodel")
    renderer = _render(plotter, project)
    from opensees_studio.core.plane import dof_indices

    dof_idx = dof_indices(project.ndm, project.ndf)
    expected: dict[tuple, list] = {}
    for node in project.nodes:
        flags = _support_flags(node.restraint, dof_idx)
        if any(flags):
            expected.setdefault(flags, []).append(np.asarray(node.coords, dtype=float))
    drawn = _support_anchors(plotter, project, renderer)
    assert set(drawn) == set(expected)
    for pattern, points in expected.items():
        assert _rows_equal(np.asarray(drawn[pattern]), np.asarray(points)), pattern
    massed = [n for n in project.nodes if any(abs(v) > 0.0 for v in n.mass)]
    mesh = _mesh(plotter, "joint_masses")
    if not massed:
        assert mesh is None
        return
    assert mesh is not None and mesh.n_points == 6 * len(massed)  # an octahedron each
    centres = np.asarray(mesh.points).reshape(-1, 6, 3).mean(axis=1)
    assert _rows_equal(centres, np.asarray([n.coords for n in massed], dtype=float))


def _arrows(plotter: Any, name: str) -> tuple[np.ndarray, np.ndarray]:
    """``(tips, unit directions)`` of an arrow family (``_add_arrow_batch``)."""
    mesh = _mesh(plotter, name)
    if mesh is None:
        return np.zeros((0, 3)), np.zeros((0, 3))
    template = pv.Arrow(
        start=(-1.0, 0.0, 0.0), direction=(1.0, 0.0, 0.0), scale=1.0,
        tip_resolution=8, shaft_resolution=8,
    )  # fmt: skip
    n = template.n_points
    assert mesh.n_points % n == 0, name
    vectors = np.asarray(mesh.point_data["GlyphVector"]).reshape(-1, n, 3)[:, 0, :]
    points = np.asarray(mesh.points).reshape(-1, n, 3)
    # The template's tip is its point farthest along +x: the joint end of the arrow.
    tip_index = int(np.argmax(template.points[:, 0]))
    return points[:, tip_index, :], vectors / np.linalg.norm(vectors, axis=1)[:, None]


def _expected_loads(project: Any) -> tuple[list, list]:
    joint, point = [], []
    nodes = _coords(project)
    elements = {e.id: e for e in project.elements}
    for pattern in project.load_patterns:
        if not isinstance(pattern, PlainLoadPattern):
            continue
        for load in pattern.nodal_loads:
            force = np.asarray(load.forces[:3], dtype=float)
            if np.linalg.norm(force) >= 1e-12 and load.node_id in nodes:
                joint.append((nodes[load.node_id], force / np.linalg.norm(force), force))
        for load in pattern.point_loads:
            element = elements.get(load.element_id)
            if element is None:
                continue
            ci, cj = nodes[element.nodes[0]], nodes[element.nodes[1]]
            angle = float(getattr(element, "local_axis_angle", 0.0) or 0.0)
            axes = frame_local_axes(project.ndm, tuple(ci), tuple(cj), angle)
            vector = load.px * axes[0] + load.py * axes[1] + load.pz * axes[2]
            if np.linalg.norm(vector) >= 1e-12:
                place = ci + load.x * (cj - ci)
                point.append((place, vector / np.linalg.norm(vector), vector))
    return joint, point


def _matched(tips: np.ndarray, dirs: np.ndarray, expected: list) -> bool:
    """Every expected load has its own arrow: same direction, its tip on the load's line
    of action behind the point (stacked arrows start further back)."""
    if len(tips) != len(expected):
        return False
    free = list(range(len(tips)))
    for place, direction, _force in expected:
        found = None
        for k in free:
            if not np.allclose(dirs[k], direction, atol=1e-6):
                continue
            back = place - tips[k]
            along = float(back @ direction)
            tol = 1e-5 * (1.0 + float(np.abs(place).max()))  # the glyphs are float32
            if along >= -tol and np.allclose(back, along * direction, atol=tol):
                found = k
                break
        if found is None:
            return False
        free.remove(found)
    return True


@pytest.mark.parametrize("stem", STEMS)
def test_load_arrows_follow_the_loads(plotter: Any, stem: str) -> None:
    project = load_project(EXAMPLES / f"{stem}.osmodel")
    _render(plotter, project, load_pattern_id=None)
    joint, point = _expected_loads(project)
    tips, dirs = _arrows(plotter, "loads_nodal")
    assert _matched(tips, dirs, joint), f"{len(tips)} joint arrows for {len(joint)} loads"
    tips, dirs = _arrows(plotter, "loads_point")
    assert _matched(tips, dirs, point), f"{len(tips)} point arrows for {len(point)} loads"


@pytest.mark.parametrize("units", [UnitSystem.SI_M_KN, UnitSystem.US_FT_KIP])
@pytest.mark.parametrize("stem", ["elastic_frame", "simply_supported_load_patterns"])
def test_load_values_follow_the_display_units(plotter: Any, stem: str, units: UnitSystem) -> None:
    project = load_project(EXAMPLES / f"{stem}.osmodel")
    project.meta.display_units = units
    _render(plotter, project, load_pattern_id=None)
    converter = UnitConverter.of(project.meta)
    joint, point = _expected_loads(project)
    expected = sorted(
        format_force(float(np.linalg.norm(f)), converter) for _p, _d, f in joint + point
    )
    labels = sorted(LABELS.get("loads_values", (None, []))[1])
    assert all(text in labels for text in expected), (expected, labels)


@pytest.mark.parametrize("stem", STEMS)
def test_local_axes_are_the_analysis_axes(plotter: Any, stem: str) -> None:
    project = load_project(EXAMPLES / f"{stem}.osmodel")
    _render(plotter, project)
    nodes = _coords(project)
    frames = [
        e
        for e in project.elements
        if isinstance(e, _FRAME_CLASSES)
        and e.type != "TwoNodeLink"  # its axes are its own
        and np.linalg.norm(nodes[e.nodes[1]] - nodes[e.nodes[0]]) > 1e-9  # no axes
    ]
    mesh = _mesh(plotter, "local_axes")
    if not frames:
        assert mesh is None
        return
    nodes = _coords(project)
    lines = np.asarray(mesh.lines).reshape(-1, 3)
    points = np.asarray(mesh.points)
    drawn = [points[b] - points[a] for _n, a, b in lines]
    k = 0
    for element in frames:
        ci, cj = nodes[element.nodes[0]], nodes[element.nodes[1]]
        angle = float(getattr(element, "local_axis_angle", 0.0) or 0.0)
        axes = frame_local_axes(project.ndm, tuple(ci), tuple(cj), angle)
        for axis in axes:
            vector = drawn[k]
            assert np.allclose(vector / np.linalg.norm(vector), axis, atol=1e-9), element.id
            k += 1
    assert k == len(drawn)


def _hidden_set(project: Any) -> tuple[set[int], set[int]]:
    """Every other joint and every element touching one of them."""
    nodes = {n.id for n in project.nodes[::2]}
    elements = {e.id for e in project.elements if set(e.nodes) & nodes}
    return nodes, elements


@pytest.mark.parametrize("stem", STEMS)
def test_a_hidden_object_has_no_actor(plotter: Any, stem: str) -> None:
    project = load_project(EXAMPLES / f"{stem}.osmodel")
    hidden_nodes, hidden_elements = _hidden_set(project)
    plotter.clear()
    renderer = ModelRenderer(plotter, settings=ViewSettings(**ALL_ON))
    renderer.set_hidden(hidden_nodes, hidden_elements)
    renderer.render(project)
    assert not set(renderer._node_ids_ordered) & hidden_nodes
    assert not set(renderer._frame_ids_ordered) & hidden_elements
    assert not set(renderer._surface_ids_ordered) & hidden_elements
    shown = [np.asarray(n.coords, dtype=float) for n in project.nodes if n.id not in hidden_nodes]
    gone = [np.asarray(n.coords, dtype=float) for n in project.nodes if n.id in hidden_nodes]
    gone = [p for p in gone if not any(np.allclose(p, q) for q in shown)]
    for anchors in _support_anchors(plotter, project, renderer).values():
        for p in anchors:
            assert not any(np.allclose(p, q, atol=1e-5) for q in gone), (
                "a hidden joint keeps its support"
            )
    mesh = _mesh(plotter, "joint_masses")
    if mesh is not None:
        for p in np.asarray(mesh.points).reshape(-1, 6, 3).mean(axis=1):
            assert not any(np.allclose(p, q, atol=1e-5) for q in gone), (
                "a hidden joint keeps its mass"
            )
    tips, _dirs = _arrows(plotter, "loads_nodal")
    for p in tips:
        assert not any(np.allclose(p, q, atol=1e-5) for q in gone), "a hidden joint keeps its load"
    nodes = _coords(project)
    frames = [
        e
        for e in project.elements
        if isinstance(e, _FRAME_CLASSES)
        and e.type != "TwoNodeLink"
        and np.linalg.norm(nodes[e.nodes[1]] - nodes[e.nodes[0]]) > 1e-9
    ]
    mesh = _mesh(plotter, "local_axes")
    shown_frames = [e for e in frames if e.id not in hidden_elements]
    assert (0 if mesh is None else mesh.n_cells) == 3 * len(shown_frames)


@pytest.mark.parametrize("stem", STEMS)
def test_each_switch_hides_exactly_its_actors(plotter: Any, stem: str) -> None:
    project = load_project(EXAMPLES / f"{stem}.osmodel")
    _render(plotter, project)
    everything, generated = _names(plotter)
    for switch, prefixes in SWITCHES.items():
        _render(plotter, project, **{switch: False})
        names, count = _names(plotter)
        owned = {n for n in everything if n.startswith(prefixes)}
        assert names == everything - owned, (switch, sorted(everything ^ names))
        assert count == generated, switch  # the joints, members, labels: untouched
