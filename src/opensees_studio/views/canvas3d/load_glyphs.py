"""Line geometry the model renderer draws: dashed lines and distributed-load glyphs.

Plain numpy (no VTK), split from :mod:`views.canvas3d.model_renderer`.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np


def dashed_line_geometry(
    start: Sequence[float],
    end: Sequence[float],
    *,
    dashes: int = 32,
    fill: float = 0.55,
) -> tuple[np.ndarray, np.ndarray]:
    """Points and line cells of a dashed segment, with a gap between each dash.

    A line stipple pattern is not dependable on every VTK backend, so the
    measurement guide is built as real short segments. ``fill`` is the share of
    each slot the dash occupies (0.55 = slightly more ink than gap).
    """
    if dashes < 1:
        raise ValueError("a dashed line needs at least one dash")
    if not 0.0 < fill <= 1.0:
        raise ValueError("fill must be in (0, 1]")
    a = np.asarray(start, dtype=float)
    b = np.asarray(end, dtype=float)
    if a.shape != (3,) or b.shape != (3,):
        raise ValueError("start and end must be 3D points")
    direction = b - a
    if float(np.linalg.norm(direction)) <= 1e-12:
        return np.empty((0, 3), dtype=float), np.empty(0, dtype=np.int64)
    points = np.empty((dashes * 2, 3), dtype=float)
    cells = np.empty(dashes * 3, dtype=np.int64)
    for index in range(dashes):
        t0 = index / dashes
        t1 = min(t0 + fill / dashes, 1.0)
        points[2 * index] = a + direction * t0
        points[2 * index + 1] = a + direction * t1
        cells[3 * index : 3 * index + 3] = (2, 2 * index, 2 * index + 1)
    return points, cells


def distributed_load_glyphs(
    bases: Sequence[np.ndarray],
    directions: Sequence[np.ndarray],
    lengths: Sequence[float],
    axis: np.ndarray,
) -> tuple[np.ndarray, list[list[int]]]:
    """Line geometry for one distributed load: shafts, arrowheads and top line.

    The members' display already has enough solid geometry; a distributed load
    reads better as a 2D-style diagram: one short line from the member to the
    load line at every station, a V-shaped head on each, and a polyline joining
    the tails (the "top line"). Everything is returned as one point array plus
    polylines of indices, so the caller can draw the whole family in one actor.

    ``bases`` lie on the member, ``directions`` are unit load vectors (the way
    the load acts) and ``lengths`` scale each arrow. The load line is offset
    **against** the direction, so the arrows point from the line onto the
    member, as a load diagram should. A zero length keeps the tail on the
    member (a triangular load that starts at zero) and contributes to the top
    line without drawing a shaft or head. ``axis`` is the member's direction,
    used to put the arrowheads in the member/load plane.
    """
    base_array = np.asarray(bases, dtype=float)
    direction_array = np.asarray(directions, dtype=float)
    length_array = np.maximum(np.asarray(lengths, dtype=float), 0.0)
    if base_array.ndim != 2 or base_array.shape[1] != 3:
        raise ValueError("bases must be an N x 3 array")
    if direction_array.shape != base_array.shape or length_array.shape != (len(base_array),):
        raise ValueError("bases, directions and lengths must have one row per station")
    axis = np.asarray(axis, dtype=float)
    if axis.shape != (3,):
        raise ValueError("axis must be a 3-vector")

    count = len(base_array)
    if count == 0:
        return np.empty((0, 3), dtype=float), []

    tails = base_array - direction_array * length_array[:, None]
    dots = direction_array @ axis
    sides = axis[None, :] - direction_array * dots[:, None]
    norms = np.linalg.norm(sides, axis=1)
    bad = norms <= 1e-12
    if np.any(bad):
        fallback = np.zeros_like(sides)
        fallback[:, 2] = 1.0
        along_z = np.abs(direction_array[:, 2]) > 0.9
        fallback[along_z] = (1.0, 0.0, 0.0)
        fallback_dots = np.einsum("ij,ij->i", fallback, direction_array)
        fallback_sides = fallback - direction_array * fallback_dots[:, None]
        fallback_norms = np.linalg.norm(fallback_sides, axis=1)
        sides[bad] = fallback_sides[bad]
        norms[bad] = fallback_norms[bad]
    safe = norms > 1e-12
    sides[safe] /= norms[safe, None]
    sides[~safe] = 0.0

    head_lengths = 0.45 * length_array
    head_widths = 0.6 * head_lengths
    heads = base_array - direction_array * head_lengths[:, None]
    head_minus = heads - sides * head_widths[:, None]
    head_plus = heads + sides * head_widths[:, None]

    points = np.empty((count * 4, 3), dtype=float)
    points[0::4] = base_array
    points[1::4] = tails
    points[2::4] = head_minus
    points[3::4] = head_plus

    polylines: list[list[int]] = []
    for index, length in enumerate(length_array):
        if length <= 0.0:
            continue
        base = index * 4
        polylines.append([base, base + 1])
        polylines.append([base, base + 2])
        polylines.append([base, base + 3])
    if count > 1:
        polylines.append([index * 4 + 1 for index in range(count)])
    return points, polylines


def uniform_load_glyphs(
    bases: np.ndarray,
    directions: np.ndarray,
    lengths: np.ndarray,
    axes: np.ndarray,
    stations: int,
) -> tuple[np.ndarray, list[list[int]]]:
    """Line geometry for a batch of uniform member loads, one top line per member.

    This is the batched form of :func:`distributed_load_glyphs` for the dense
    case (one uniform load on every member of a grid): the per-call numpy
    overhead of a few hundred small arrays is what pushed the loaded benchmark
    over its render budget. ``bases``/``directions``/``axes`` are ``N x 3``,
    ``lengths`` is ``N``; each member gets ``stations`` stations along its axis.
    """
    if stations < 2:
        raise ValueError("A load diagram needs at least two stations.")
    bases = np.asarray(bases, dtype=float)
    directions = np.asarray(directions, dtype=float)
    axes = np.asarray(axes, dtype=float)
    lengths = np.maximum(np.asarray(lengths, dtype=float), 0.0)
    if bases.ndim != 2 or bases.shape[1] != 3:
        raise ValueError("bases must be an N x 3 array")
    if directions.shape != bases.shape or axes.shape != bases.shape:
        raise ValueError("directions and axes must be N x 3 arrays")
    if lengths.shape != (len(bases),):
        raise ValueError("lengths must have one entry per member")
    if len(bases) == 0:
        return np.empty((0, 3), dtype=float), []

    count = len(bases)
    t = np.linspace(0.0, 1.0, stations)
    base_points = bases[:, None, :] + t[None, :, None] * axes[:, None, :]
    directions_b = np.broadcast_to(directions[:, None, :], base_points.shape)
    lengths_b = np.broadcast_to(lengths[:, None], (count, stations))
    tails = base_points - directions_b * lengths_b[..., None]

    dots = np.einsum("nj,nj->n", directions, axes)
    sides = axes - directions * dots[:, None]
    norms = np.linalg.norm(sides, axis=1)
    bad = norms <= 1e-12
    if np.any(bad):
        fallback = np.zeros_like(sides)
        fallback[:, 2] = 1.0
        along_z = np.abs(directions[:, 2]) > 0.9
        fallback[along_z] = (1.0, 0.0, 0.0)
        fallback_dots = np.einsum("nj,nj->n", fallback, directions)
        fallback_sides = fallback - directions * fallback_dots[:, None]
        fallback_norms = np.linalg.norm(fallback_sides, axis=1)
        sides[bad] = fallback_sides[bad]
        norms[bad] = fallback_norms[bad]
    safe = norms > 1e-12
    sides[safe] /= norms[safe, None]
    sides[~safe] = 0.0

    head_lengths = 0.45 * lengths_b
    head_widths = 0.6 * head_lengths
    heads = base_points - directions_b * head_lengths[..., None]
    head_minus = heads - sides[:, None, :] * head_widths[..., None]
    head_plus = heads + sides[:, None, :] * head_widths[..., None]
    points = np.stack((base_points, tails, head_minus, head_plus), axis=2).reshape(-1, 3)

    polylines: list[list[int]] = []
    for index in range(count):
        offset = index * stations * 4
        for station in range(stations):
            base = offset + station * 4
            polylines.append([base, base + 1])
            polylines.append([base, base + 2])
            polylines.append([base, base + 3])
        polylines.append([offset + station * 4 + 1 for station in range(stations)])
    return points, polylines


__all__ = ["dashed_line_geometry", "distributed_load_glyphs", "uniform_load_glyphs"]
