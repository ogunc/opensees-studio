"""Adapt analysis results to the renderer's deformation API.

These functions know how OpenSees stores results and how the renderer
expects per-node displacement vectors. They live here (services/) to
keep both core/ and views/ ignorant of each other.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from opensees_studio.core import Project
from opensees_studio.core.plane import dof_indices, translation_from_dofs
from opensees_studio.services.frame_curves import (
    FrameBasis,
    FrameCurves,
    frame_basis,
    frame_curves_from_dofs,
    static_frame_curves,
)
from opensees_studio.services.results import BucklingResults, ModalResults, StaticResults

#: The last unit-phase curves of an animated shape, so an animation frame only
#: rescales them: ``(key, objects, curves)``. Keys hold ``id()`` values; the
#: objects behind them are kept so an id cannot be reused while cached.
_CURVES_CACHE: dict[str, tuple[tuple[Any, ...], tuple[Any, ...], FrameCurves]] = {}


def _cached_curves(key: tuple[Any, ...], keep: tuple[Any, ...], build: Any) -> FrameCurves:
    hit = _CURVES_CACHE.get("last")
    if hit is not None and hit[0] == key:
        return hit[2]
    curves: FrameCurves = build()
    _CURVES_CACHE["last"] = (key, keep, curves)
    return curves


#: The member basis of the last time-history animation: ``(key, basis)``.
_BASIS_CACHE: dict[str, tuple[tuple[Any, ...], tuple[Any, ...], FrameBasis]] = {}


def _with_phase(curves: FrameCurves, phase: float) -> FrameCurves:
    return replace(curves, offsets=curves.offsets * float(phase))


@dataclass
class DeformationSource:
    """Per-node displacement vectors used to draw deformed shapes.

    Pure computation — no Qt or PyVista dependency. Consumed by
    ``views.canvas3d.model_renderer.ModelRenderer`` to apply
    displacements to PyVista point arrays.
    """

    displacements: np.ndarray  # shape (n_nodes, 3) — x, y, z components
    node_id_to_row: dict[int, int]
    scale: float = 1.0
    frame_curves: FrameCurves | None = None
    """The bent shape of each beam-column (see :mod:`services.frame_curves`),
    in the units of ``displacements``: the renderer multiplies it by ``scale``.
    None draws every member as the straight chord between its moved joints."""

    def shifted(self, original_points: np.ndarray, node_ids: list[int]) -> np.ndarray:
        out = original_points.copy()
        for i, nid in enumerate(node_ids):
            row = self.node_id_to_row.get(nid)
            if row is not None:
                out[i] += self.scale * self.displacements[row]
        return out


def static_to_deformation(
    project: Project,
    results: StaticResults,
    *,
    step: int = -1,
    scale: float = 1.0,
    span_loads: bool = True,
) -> DeformationSource:
    """Build a DeformationSource from a static analysis's nodal displacements.

    The members bend along their length (:func:`static_frame_curves`);
    ``span_loads`` adds the deflection of an elastic member's span loads and
    needs ``results`` to be a static case's own (a combination's bound is not).

    Only the translation DOFs are used (a 2D model's Ux and Uz, see
    ``core.plane``) — rotational DOFs don't move the joint itself. Missing nodes (no displacement recorded) are
    treated as zero displacement.
    """
    n_nodes = len(project.nodes)
    disp = np.zeros((n_nodes, 3), dtype=float)
    node_id_to_row = {n.id: i for i, n in enumerate(project.nodes)}
    for nid, history in results.node_disp.items():
        if nid not in node_id_to_row:
            continue
        snapshot = np.asarray(history[step])
        # Only the translation DOFs move the joint (core.plane maps them).
        disp[node_id_to_row[nid]] = translation_from_dofs(snapshot, project.ndm, project.ndf)
    curves = static_frame_curves(project, results, step=step, span_loads=span_loads)
    return DeformationSource(
        displacements=disp, node_id_to_row=node_id_to_row, scale=scale, frame_curves=curves
    )


def modal_to_deformation(
    project: Project,
    results: ModalResults | BucklingResults,
    *,
    mode: int = 0,
    scale: float = 1.0,
    phase: float = 1.0,
) -> DeformationSource:
    """Build a DeformationSource from a modal analysis's mode shape.

    ``mode`` is 0-indexed (0 = first mode). Internally OpenSees uses
    1-indexed mode numbers. ``phase`` should be in [-1, 1] and is
    multiplied through the eigenvector amplitude — typically a
    sin(2π t / T) loop drives this for animation.
    """
    n_nodes = len(project.nodes)
    disp = np.zeros((n_nodes, 3), dtype=float)
    node_id_to_row = {n.id: i for i, n in enumerate(project.nodes)}

    mode_number = mode + 1  # mode_shapes is 1-indexed
    if mode_number not in results.mode_shapes:
        return DeformationSource(displacements=disp, node_id_to_row=node_id_to_row, scale=scale)

    eigvec = results.mode_shapes[mode_number]  # dict: nid → np.ndarray of DOF values
    for nid, vec in eigvec.items():
        if nid not in node_id_to_row:
            continue
        v = np.asarray(vec)
        disp[node_id_to_row[nid]] = translation_from_dofs(v, project.ndm, project.ndf) * phase

    # Normalize the eigenvector to a fraction of the model's bounding box
    # so the user-supplied scale is meaningful (e.g. scale=1.0 → 5% of bbox).
    coords = np.array([n.coords for n in project.nodes], dtype=float)
    if len(coords) >= 2:
        bbox = float(np.linalg.norm(coords.max(axis=0) - coords.min(axis=0)))
    else:
        bbox = 1.0
    max_amp = float(np.max(np.abs(disp)))
    norm_factor = 1.0
    if max_amp > 0 and bbox > 0:
        norm_factor = (bbox * 0.05) / max_amp
        disp *= norm_factor
    # The member curves of the raw eigenvector, cached for the animation, take
    # the same factor as the joints.
    unit = _cached_curves(
        ("mode", id(results), id(project), mode_number),
        (results, project),
        lambda: frame_curves_from_dofs(project, eigvec),
    )
    curves = _with_phase(unit, phase * norm_factor)
    return DeformationSource(
        displacements=disp, node_id_to_row=node_id_to_row, scale=scale, frame_curves=curves
    )


def motion_to_deformation(
    project: Project,
    motion: dict[int, tuple[float, ...]],
    *,
    scale: float = 1.0,
    phase: float = 1.0,
) -> DeformationSource:
    """A deformation from a motion in global stored slots (``Ux, Uy, Uz, ...``).

    Used for the mechanisms of :mod:`core.model_check`, which are not results of
    a run. Normalised like a mode shape: the largest translation is 5 % of the
    model's bounding box at ``scale`` 1. A motion with no translation (a joint
    that only rotates) draws nothing.
    """
    node_id_to_row = {n.id: i for i, n in enumerate(project.nodes)}
    disp = np.zeros((len(project.nodes), 3), dtype=float)
    for nid, vector in motion.items():
        if nid in node_id_to_row:
            disp[node_id_to_row[nid]] = np.asarray(vector[:3], dtype=float) * phase
    coords = np.array([n.coords for n in project.nodes], dtype=float)
    bbox = (
        float(np.linalg.norm(coords.max(axis=0) - coords.min(axis=0))) if len(coords) > 1 else 1.0
    )
    max_amp = float(np.max(np.abs(disp))) if disp.size else 0.0
    factor = 0.0
    if max_amp > 0 and bbox > 0:
        factor = (bbox * 0.05) / max_amp
        disp *= factor
    unit = _cached_curves(
        ("motion", id(motion), id(project)),
        (motion, project),
        lambda: frame_curves_from_dofs(project, motion, global_slots=True),
    )
    return DeformationSource(
        displacements=disp,
        node_id_to_row=node_id_to_row,
        scale=scale,
        frame_curves=_with_phase(unit, phase * factor),
    )


def transient_norm_factor(project: Project, results: Any) -> float:
    """The factor that makes the largest displacement of the whole history 10 % of the model.

    An animation takes one factor for every frame, so a quiet step shows small
    and the peak shows the peak; 1.0 when nothing moves or the model has no extent.
    """
    peak = 0.0
    for node in project.nodes:
        try:
            history = np.asarray(results.node_disp_history(node.id), dtype=float)
        except Exception:
            continue
        if history.size == 0:
            continue
        slots = [k for k, slot in enumerate(dof_indices(project.ndm, project.ndf)) if slot < 3]
        slots = [k for k in slots if k < history.shape[1]]
        if slots:
            peak = max(peak, float(np.max(np.abs(history[:, slots]))))
    bbox = _bounding_diagonal(project)
    if peak > 0.0 and bbox > 0.0:
        return (bbox * 0.10) / peak
    return 1.0


def _bounding_diagonal(project: Project) -> float:
    coords = np.array([nd.coords for nd in project.nodes], dtype=float)
    if len(coords) < 2:
        return 1.0
    return float(np.linalg.norm(coords.max(axis=0) - coords.min(axis=0)))


def transient_to_deformation_at_step(
    project: Project,
    results,
    *,
    step: int = 0,
    scale: float = 1.0,
    norm_factor: float | None = None,
) -> DeformationSource:
    """Build a DeformationSource from a transient analysis at one step.

    Reads `node_disp_history` for every node and takes the row at `step` (the
    last row of a node whose history is shorter). The displacements are
    multiplied by ``norm_factor``; without one, the step is auto-scaled on its
    own like the modal helper. An animation passes
    :func:`transient_norm_factor` so every frame keeps the same scale.
    """
    n_nodes = len(project.nodes)
    disp = np.zeros((n_nodes, 3), dtype=float)
    node_id_to_row = {n.id: i for i, n in enumerate(project.nodes)}
    snapshots: dict[int, np.ndarray] = {}

    for n in project.nodes:
        try:
            history = results.node_disp_history(n.id)
        except Exception:
            continue
        if history.shape[0] == 0:
            continue
        snapshot = history[min(step, history.shape[0] - 1)]
        snapshots[n.id] = np.asarray(snapshot, dtype=float)
        disp[node_id_to_row[n.id]] = translation_from_dofs(snapshot, project.ndm, project.ndf)

    if norm_factor is None:
        # Normalize like modal so scale=1.0 is visible.
        bbox = _bounding_diagonal(project)
        max_amp = float(np.max(np.abs(disp))) if disp.size else 0.0
        norm_factor = 1.0
        if max_amp > 0 and bbox > 0:
            norm_factor = (bbox * 0.10) / max_amp
    disp *= norm_factor
    # An animation asks for every step of the same result: reuse the member axes.
    key = (id(results), id(project))
    hit = _BASIS_CACHE.get("last")
    if hit is None or hit[0] != key:
        hit = (key, (results, project), frame_basis(project))
        _BASIS_CACHE["last"] = hit
    curves = frame_curves_from_dofs(project, snapshots, basis=hit[2])
    return DeformationSource(
        displacements=disp,
        node_id_to_row=node_id_to_row,
        scale=scale,
        frame_curves=_with_phase(curves, norm_factor),
    )


def linear_static_auto_scale(project: Project, results: StaticResults) -> float:
    """Suggest a scale factor that makes the displacement visible.

    Returns a multiplier such that the largest absolute disp ~ 5% of the
    model's bounding box diagonal. Falls back to 1.0 if results are empty
    or geometry is degenerate.
    """
    coords = np.array([n.coords for n in project.nodes], dtype=float)
    if len(coords) < 2:
        return 1.0
    bbox = float(np.linalg.norm(coords.max(axis=0) - coords.min(axis=0)))
    if bbox <= 0:
        return 1.0

    max_disp = 0.0
    for history in results.node_disp.values():
        snapshot = np.asarray(history[-1])
        max_disp = max(max_disp, float(np.max(np.abs(snapshot[:3]))))
    if max_disp <= 0:
        return 1.0
    return (bbox * 0.05) / max_disp


def peak_static_displacement(project: Project, results: StaticResults) -> float:
    """Largest nodal translation magnitude of the final step, in model length units.

    Translations only: a rotation is not a length, and the magnitude of the
    translation vector is what the deformed-shape panel reports. The value is
    in the units of ``project.meta.units``; a view converts it for display.
    """
    ndm = max(1, min(3, int(project.ndm)))
    peak = 0.0
    for history in results.node_disp.values():
        vector = np.asarray(history[-1], dtype=float)[:ndm]
        peak = max(peak, float(np.linalg.norm(vector)))
    return peak
