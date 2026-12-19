"""Global equilibrium of stored results: what the supports report against what is applied.

The applied load is computed here from the model's own load definitions, not
from what the runner sends to OpenSees: a nodal load acts at its joint; a
member load (uniform, point, trapezoidal, floor panel, self weight) is
integrated along the member in the member's local axes
(``core.geometry.local_axes``), its resultant placed at its centroid. Each
pattern gives a 6-vector, the force and the moment about the global origin,
in global X, Y, Z. The time series' factors are evaluated by OpenSees itself
(``getLoadFactor`` on the series the runner defines).

The formulas, per case type, in each global direction (forces) and about each
global axis (moments, about the origin):

- static and staged step k: ``sum R + sum_p f_p(t_k) P_p = 0``, with ``f_p``
  the case's factor of pattern ``p`` times its series at the step's pseudo-time
  (and a preload's pattern held at its value when the preload ended);
- influence line, stop k: ``sum R + P_k = 0``, ``P_k`` the unit load at the stop;
- pushover step k: ``V_k = -sum_base R . e`` is ``sum_p f_p(lambda_k) P_p . e``
  plus the preload's ``P . e``, ``e`` the control direction (the stored base
  shear and the stored load factor);
- response spectrum: the reactions are peak magnitudes per component (SRSS or
  CQC of each mode's static reaction), so the sum is not a balance; each mode's
  static solve balances its own equivalent load (checked through the runner);
- transient step k, forces only: ``sum R + sum_p f_p(t_k) P_p
  = sum_j m_j (a_j + alpha_M v_j) + a_g(t_k) sum_{j free} m_j``, with ``R`` the
  stored reaction (``reactionIncInertia``: static reaction, member damping and
  member inertia at the support), ``m_j`` the joint's lumped mass in that
  direction (nodal and element mass, which a lumped or a consistent truss mass
  sums to), ``a``, ``v`` the stored relative acceleration and velocity, and
  ``a_g`` the uniform excitation's ground acceleration (zero for imposed
  support motion, whose stored histories are absolute).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import numpy as np

from opensees_studio.core import (
    ConstantTimeSeries,
    LinearTimeSeries,
    PlainLoadPattern,
    Project,
)
from opensees_studio.core.area_loads import pattern_distributed_loads, surface_nodal_loads
from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.core.self_weight import nodal_self_weight_loads, self_weight_loads


def _member(project: Project, element_id: int) -> tuple[np.ndarray, np.ndarray, float]:
    element = next(e for e in project.elements if e.id == element_id)
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    ci, cj = coords[element.nodes[0]], coords[element.nodes[-1]]
    axes = frame_local_axes(
        project.ndm, ci, cj, float(getattr(element, "local_axis_angle", 0.0) or 0.0)
    )
    assert axes is not None, element_id
    return ci, np.array(axes), float(np.linalg.norm(cj - ci))


def _wrench(force: np.ndarray, point: np.ndarray) -> np.ndarray:
    return np.concatenate([force, np.cross(point, force)])


def pattern_resultant(
    project: Project,
    pattern: Any,
    displaced: dict[int, np.ndarray] | None = None,
    weighed: set[int] | None = None,
) -> np.ndarray:
    """``(Fx, Fy, Fz, Mx, My, Mz)`` of a plain pattern at factor 1, moments about the origin.

    ``displaced`` (node id -> translation) puts each load where the deformed
    structure carries it, for the moments of a model in its deformed state: a
    nodal load at its moved joint, a member load along the moved chord.
    ``weighed`` limits the self weight to those elements (a construction stage
    weighs what it builds), None weighs every element.
    """
    total = np.zeros(6)
    if not isinstance(pattern, PlainLoadPattern):
        raise NotImplementedError(type(pattern).__name__)
    for unsupported in ("tendon_loads",):
        if getattr(pattern, unsupported, None):
            raise NotImplementedError(f"pattern {pattern.id}: {unsupported}")
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    if displaced is not None:
        coords = {nid: c + displaced[nid] for nid, c in coords.items()}

    def _axes(element_id: int) -> tuple[np.ndarray, np.ndarray, float, np.ndarray]:
        # The load keeps the undeformed member's axes; its point moves along the chord.
        _ci, axes, length = _member(project, element_id)
        element = next(e for e in project.elements if e.id == element_id)
        moved_i, moved_j = coords[element.nodes[0]], coords[element.nodes[-1]]
        return moved_i, axes, length, (moved_j - moved_i) / length

    for load in pattern.nodal_loads:
        f = np.asarray(load.forces, dtype=float)
        total += _wrench(f[:3], coords[load.node_id])
        total[3:] += f[3:]
    for load in [*pattern.element_loads, *self_weight_loads(project, pattern.self_weight, weighed)]:
        ci, axes, length, chord = _axes(load.element_id)
        f = length * (load.wx * axes[0] + load.wy * axes[1] + load.wz * axes[2])
        total += _wrench(f, ci + 0.5 * length * chord)
    for nid, force in nodal_self_weight_loads(project, pattern.self_weight, weighed).items():
        total += _wrench(np.asarray(force, dtype=float), coords[nid])
    for load in pattern.point_loads:
        ci, axes, length, chord = _axes(load.element_id)
        f = load.px * axes[0] + load.py * axes[1] + load.pz * axes[2]
        total += _wrench(f, ci + load.x * length * chord)
    for load in pattern_distributed_loads(project, pattern):
        ci, axes, length, chord = _axes(load.element_id)
        a, b = load.x_start * length, load.x_end * length
        for k, (w1, w2) in enumerate(zip(load.start(), load.end(), strict=True)):
            if w1 == 0.0 and w2 == 0.0:
                continue
            # The trapezoid as a uniform part w1 and a triangle (w2 - w1).
            for value, centroid in (
                (w1 * (b - a), 0.5 * (a + b)),
                (0.5 * (w2 - w1) * (b - a), a + 2.0 * (b - a) / 3.0),
            ):
                total += _wrench(value * axes[k], ci + centroid * chord)
    for nid, force in surface_nodal_loads(project, list(pattern.surface_loads)).items():
        total += _wrench(np.asarray(force, dtype=float)[:3], coords[nid])
    return total


def reaction_resultant(
    project: Project, reactions: dict[int, np.ndarray], row: int, deformed: dict | None = None
) -> np.ndarray:
    """``(Fx, Fy, Fz, Mx, My, Mz)`` of the stored reactions at one row, about the origin.

    ``deformed`` (node id -> displacement 6-vector) moves each joint to its deformed
    position for the moment arm.
    """
    total = np.zeros(6)
    for node in project.nodes:
        values = reactions.get(node.id)
        if values is None:
            continue
        r = to_global6(project, np.atleast_2d(np.asarray(values, dtype=float))[row])
        point = np.asarray(node.coords, dtype=float)
        if deformed is not None:
            point = point + deformed[node.id][:3]
        total += _wrench(r[:3], point)
        total[3:] += r[3:]
    return total


def to_global6(project: Project, vector: np.ndarray) -> np.ndarray:
    """A stored nodal vector (OpenSees DOF order, global signs) as ``(X, Y, Z, RX, RY, RZ)``."""
    out = np.zeros(6)
    v = np.asarray(vector, dtype=float)
    if project.ndm == 3:
        out[: v.size] = v
    else:
        slots = (0, 2, 4)[: v.size]
        out[list(slots)] = v
    return out


def active_components(project: Project) -> list[int]:
    """The components a model can carry: X, Z and RY in 2D, the DOF of a 3D model."""
    if project.ndm == 2:
        return [0, 2] + ([4] if project.ndf == 3 else [])
    return list(range(6)) if project.ndf == 6 else [0, 1, 2, 3, 4, 5]


class SeriesFactors:
    """Each pattern's load factor at a pseudo-time, from OpenSees' own time series."""

    def __init__(self, project: Project, ops: Any) -> None:
        self.project = project
        self.ops = ops
        self._cache: dict[tuple[int, float], float] = {}

    def series_of(self, pattern_id: int) -> Any:
        pattern = next(p for p in self.project.load_patterns if p.id == pattern_id)
        series_id = getattr(pattern, "time_series_id", None)
        return next((ts for ts in self.project.time_series if ts.id == series_id), None)

    def __call__(self, pattern_id: int, t: float) -> float:
        series = self.series_of(pattern_id)
        if series is None:
            return 1.0
        return self.series_value(series, t)

    def value(self, series_id: int, t: float) -> float:
        """The value of time series ``series_id`` at ``t``."""
        return self.series_value(next(s for s in self.project.time_series if s.id == series_id), t)

    def series_value(self, series: Any, t: float) -> float:
        """``series`` at ``t``, as OpenSees evaluates it."""
        return float(self.series_values(series, [t])[0])

    def series_values(self, series: Any, times: Any) -> np.ndarray:
        """``series`` at each of ``times``, as OpenSees evaluates it (one domain for all)."""
        times = np.atleast_1d(np.asarray(times, dtype=float))
        if isinstance(series, ConstantTimeSeries):
            return np.full(times.shape, float(series.factor))
        if isinstance(series, LinearTimeSeries):
            return float(series.factor) * times
        missing = [t for t in times.tolist() if (series.id, t) not in self._cache]
        if missing:
            from opensees_studio.services.opensees_runner import OpenSeesRunner

            ops = self.ops
            ops.wipe()
            # A one-spring model whose only pattern runs on the series: a zero load
            # increment at time t makes OpenSees evaluate the pattern at t.
            ops.model("basic", "-ndm", 1, "-ndf", 1)
            ops.node(1, 0.0)
            ops.node(2, 0.0)
            ops.fix(1, 1)
            ops.uniaxialMaterial("Elastic", 1, 1.0)
            ops.element("zeroLength", 1, 1, 2, "-mat", 1, "-dir", 1)
            OpenSeesRunner(self.project, ops_module=ops)._emit_time_series(series)
            ops.pattern("Plain", 1, series.id)
            ops.load(2, 1.0)
            ops.system("FullGeneral")
            ops.numberer("Plain")
            ops.constraints("Plain")
            ops.algorithm("Linear")
            ops.integrator("LoadControl", 0.0)
            ops.analysis("Static")
            for t in missing:
                ops.setTime(t)
                ops.analyze(1)
                self._cache[(series.id, t)] = float(ops.getLoadFactor(1))
            ops.wipe()
        return np.array([self._cache[(series.id, t)] for t in times.tolist()])


def applied(
    project: Project,
    factors: Iterable[tuple[int, float]],
    resultants: dict[int, np.ndarray],
) -> np.ndarray:
    """``sum f_p P_p`` over ``(pattern id, factor)`` pairs."""
    total = np.zeros(6)
    for pid, factor in factors:
        if factor:
            total += factor * resultants[pid]
    return total
