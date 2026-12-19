"""Camera zooms of the model canvas: the mouse wheel and Zoom Window.

The wheel zooms towards the point under the pointer, as SAP2000 and ETABS do,
instead of towards the centre of the view (VTK's trackball style). The point is
taken on the pointer's own ray, so that pixel stays where it is; its depth is
the joint or member under the pointer, else where the ray meets the working
plane, else the focal point's. The camera is then scaled about that point:

* perspective: the position and the focal point move towards it, so the view
  direction, the view angle and the ray through the pointer are unchanged;
* parallel projection: the parallel scale shrinks and the camera slides in its
  own plane only, so nothing moves through the clipping range.

One notch (120 eighths of a degree, accumulated like pyvistaqt does) is one step
of ``1.1 ** (0.2 * MotionFactor * MouseWheelMotionFactor)``, VTK's own wheel
step (1.21 with the defaults), so the speed is the one users had.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import numpy as np

if TYPE_CHECKING:
    from opensees_studio.views.canvas3d.model_canvas import ModelCanvas

#: Qt's angle delta of one wheel notch.
WHEEL_NOTCH = 120

#: How far (logical pixels) a joint or member may be from the pointer to give
#: the zoom its depth: the pick tolerances of the canvas.
JOINT_TOLERANCE_PX = 12.0
MEMBER_TOLERANCE_PX = 18.0


def wheel_factor(style: Any) -> float:
    """VTK's zoom factor of one wheel notch for the interactor ``style``."""
    try:
        motion = float(style.GetMotionFactor()) * float(style.GetMouseWheelMotionFactor())
    except AttributeError:
        motion = 10.0
    return float(1.1 ** (0.2 * motion))


def pointer_ray(renderer: Any, cx: float, cy: float) -> tuple[np.ndarray, np.ndarray] | None:
    """World points of device pixel ``(cx, cy)`` on the near and far clipping planes."""
    from vtkmodules.vtkRenderingCore import vtkCoordinate

    coord = vtkCoordinate()
    coord.SetCoordinateSystemToDisplay()
    coord.SetValue(float(cx), float(cy), 0.0)
    near = np.asarray(coord.GetComputedWorldValue(renderer)[:3], dtype=float)
    coord.SetValue(float(cx), float(cy), 1.0)
    far = np.asarray(coord.GetComputedWorldValue(renderer)[:3], dtype=float)
    if not np.all(np.isfinite(near)) or not np.all(np.isfinite(far)):
        return None
    if float(np.linalg.norm(far - near)) < 1e-300:
        return None
    return near, far


def point_on_ray_at_depth(
    camera: Any, near: np.ndarray, far: np.ndarray, reference: np.ndarray
) -> np.ndarray | None:
    """The point of the ray ``near``-``far`` as deep along the view as ``reference``."""
    position = np.asarray(camera.GetPosition(), dtype=float)
    view = np.asarray(camera.GetDirectionOfProjection(), dtype=float)
    direction = far - near
    along = float(direction @ view)
    if abs(along) < 1e-300:
        return None
    t = float((reference - position) @ view - (near - position) @ view) / along
    point: np.ndarray = near + t * direction
    return point


def zoom_about(camera: Any, anchor: np.ndarray, factor: float) -> None:
    """Zoom ``camera`` by ``factor`` (above 1 is closer) keeping ``anchor`` where it is on screen."""
    if factor <= 0.0 or not np.all(np.isfinite(anchor)):
        return
    position = np.asarray(camera.GetPosition(), dtype=float)
    focal = np.asarray(camera.GetFocalPoint(), dtype=float)
    if camera.GetParallelProjection():
        view = np.asarray(camera.GetDirectionOfProjection(), dtype=float)
        lateral = (anchor - focal) - ((anchor - focal) @ view) * view
        shift = lateral * (1.0 - 1.0 / factor)
        camera.SetFocalPoint(*(focal + shift))
        camera.SetPosition(*(position + shift))
        camera.SetParallelScale(float(camera.GetParallelScale()) / factor)
        return
    if float((anchor - position) @ np.asarray(camera.GetDirectionOfProjection())) <= 0.0:
        return  # behind the camera: no sensible point to move towards
    camera.SetFocalPoint(*(anchor + (focal - anchor) / factor))
    camera.SetPosition(*(anchor + (position - anchor) / factor))


def _depth_reference(canvas: ModelCanvas, qt_x: float, qt_y: float) -> np.ndarray | None:
    """The joint or point of a member under the pointer, if one is close enough."""
    renderer = canvas._renderer
    node = canvas._nearest_node(qt_x, qt_y)
    if node is not None and node[1] <= JOINT_TOLERANCE_PX and renderer._node_pd is not None:
        index = renderer._node_ids_ordered.index(node[0])
        return np.asarray(renderer._node_pd.points[index], dtype=float)
    frame = canvas._nearest_frame(qt_x, qt_y)
    if frame is None or frame[1] > MEMBER_TOLERANCE_PX:
        return None
    a_world, b_world, owner = renderer.frame_segments()
    rows = np.flatnonzero(np.asarray(owner) == renderer._frame_ids_ordered.index(frame[0]))
    if not len(rows):
        return None
    cx, cy, _dpr = canvas._to_device(qt_x, qt_y)
    best: tuple[float, np.ndarray] | None = None
    for row in rows:
        a, b = np.asarray(a_world[row], dtype=float), np.asarray(b_world[row], dtype=float)
        screen = canvas._project_world_to_screen(np.vstack([a, b]), canvas.renderer)
        if screen is None:
            continue
        ab = screen[1] - screen[0]
        length_sq = float(ab @ ab)
        t = (
            0.0
            if length_sq <= 1e-12
            else float(np.clip((np.array([cx, cy]) - screen[0]) @ ab / length_sq, 0.0, 1.0))
        )
        distance = float(np.linalg.norm(np.array([cx, cy]) - (screen[0] + t * ab)))
        if best is None or distance < best[0]:
            best = (distance, a + t * (b - a))
    return None if best is None else best[1]


def anchor_under_pointer(canvas: ModelCanvas, qt_x: float, qt_y: float) -> np.ndarray | None:
    """The world point the wheel zooms towards for the pointer at Qt position ``(qt_x, qt_y)``."""
    camera = canvas.camera
    cx, cy, _dpr = canvas._to_device(qt_x, qt_y)
    ray = pointer_ray(canvas.renderer, cx, cy)
    if camera is None or ray is None:
        return None
    reference = _depth_reference(canvas, qt_x, qt_y)
    if reference is None:
        plane = canvas.world_on_working_plane(cx, cy)
        position = np.asarray(camera.GetPosition(), dtype=float)
        view = np.asarray(camera.GetDirectionOfProjection(), dtype=float)
        if plane is not None and (
            camera.GetParallelProjection() or (np.asarray(plane) - position) @ view > 0.0
        ):
            reference = np.asarray(plane, dtype=float)
        else:
            reference = np.asarray(camera.GetFocalPoint(), dtype=float)
    return point_on_ray_at_depth(camera, ray[0], ray[1], reference)


def wheel_zoom(canvas: ModelCanvas, qt_x: float, qt_y: float, notches: int) -> None:
    """Zoom ``notches`` wheel steps (negative is out) towards the pointer at ``(qt_x, qt_y)``."""
    camera = canvas.camera
    if camera is None or notches == 0:
        return
    factor = wheel_factor(canvas.iren.interactor.GetInteractorStyle()) ** notches
    anchor = anchor_under_pointer(canvas, qt_x, qt_y)
    if anchor is None and camera.GetParallelProjection():
        camera.Zoom(factor)
    elif anchor is None:
        camera.Dolly(factor)
    else:
        zoom_about(camera, anchor, factor)
    canvas.renderer.ResetCameraClippingRange()
    canvas.render()


def zoom_window(
    camera: Any, renderer: Any, centre: tuple[float, float], size: tuple[float, float]
) -> None:
    """Frame ``camera`` on a rectangle of device ``size`` centred at device pixel ``centre``.

    The point under the rectangle's centre, at the depth of the focal point,
    becomes the new focal point, and the camera zooms by how many times the
    rectangle fits in the viewport (the tighter of width and height), so
    everything inside the rectangle stays in view.
    """
    width, height = renderer.GetSize()
    if width <= 0 or height <= 0 or size[0] <= 0 or size[1] <= 0:
        return
    focal = np.asarray(camera.GetFocalPoint(), dtype=float)
    renderer.SetWorldPoint(float(focal[0]), float(focal[1]), float(focal[2]), 1.0)
    renderer.WorldToDisplay()
    depth = float(renderer.GetDisplayPoint()[2])
    renderer.SetDisplayPoint(centre[0], centre[1], depth)
    renderer.DisplayToWorld()
    world = np.asarray(renderer.GetWorldPoint(), dtype=float)
    if abs(world[3]) < 1e-300:
        return
    shift = world[:3] / world[3] - focal
    position = np.asarray(camera.GetPosition(), dtype=float)
    camera.SetFocalPoint(*(focal + shift))
    camera.SetPosition(*(position + shift))
    camera.Zoom(min(width / size[0], height / size[1]))
    renderer.ResetCameraClippingRange()
