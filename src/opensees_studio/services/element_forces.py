"""Element force diagram data extraction.

Translates a :class:`StaticResults`'s raw 12-component local-force vectors
into per-element ``(value_at_i, value_at_j)`` pairs for a chosen force
component. The 3D beam local-force convention (matches OpenSees
``forceBeamColumn``/``elasticBeamColumn`` ``localForce`` response):

    index   component   description
    0       N1          axial force on the member at node i (- = tension)
    1       Vy1         shear in local y at node i
    2       Vz1         shear in local z at node i
    3       T1          torsion at node i
    4       My1         moment about local y at node i
    5       Mz1         moment about local z at node i
    6       N2          axial force on the member at node j (+ = tension)
    7       Vy2         shear in local y at node j
    8       Vz2         shear in local z at node j
    9       T2          torsion at node j
    10      My2         moment about local y at node j
    11      Mz2         moment about local z at node j

For 2D models OpenSees returns only 6 components per element
([N1, Vy1, Mz1, N2, Vy2, Mz2]); we handle both shapes.

Diagram orientation: shear/moment values must be drawn perpendicular
to the element's local axis. The :class:`DiagramData` returned here
includes everything a renderer needs without re-querying OpenSees.

Between the ends a member under span loads is not linear. With
``stations=True`` the diagram also carries intermediate stations for every
frame member that has a span load (uniform, point, trapezoidal, self weight):
the internal forces follow from the end forces and the loads by statics, so
the moment diagram is parabolic under a uniform load and piecewise under point
loads. The values are those of ``values_i`` / ``values_j`` at the two ends.

The span loads are the ones that act at the step drawn: the case's own patterns
and those of its preload cases, which ``loadConst`` holds. ``step`` is a row of the
results: a load step of a static case, a row of a pushover (0 is the preloaded
state before the push) and a recorded time step of a transient. ``-1``, the
default, is the last one; for a transient that is the last recorded time step,
not an envelope over the history.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import numpy as np

from opensees_studio.core import (
    ConstantTimeSeries,
    FrameMember,
    LinearTimeSeries,
    PlainLoadPattern,
    Project,
    PushoverCase,
    StaticCase,
    TransientCase,
)
from opensees_studio.core.area_loads import pattern_distributed_loads
from opensees_studio.core.frame_members import (
    ClearPiece,
    ClearPoint,
    member_layout,
    split_member_loads,
)
from opensees_studio.core.preloads import preload_history
from opensees_studio.core.self_weight import self_weight_loads
from opensees_studio.services.results import (
    PushoverResults,
    StaticResults,
    TransientResults,
)

#: Results whose member forces can be drawn between the ends, step by step.
SpanResults = StaticResults | PushoverResults | TransientResults


class ForceComponent(Enum):
    """Which force component to plot."""

    N = "N"  # axial
    V2 = "V2"  # shear in local y (in-plane shear for 2D)
    V3 = "V3"  # shear in local z
    T = "T"  # torsion
    M2 = "M2"  # moment about local y
    M3 = "M3"  # moment about local z (in-plane moment for 2D)

    @property
    def is_moment(self) -> bool:
        """True for the moment components (M2, M3, torsion), whose unit is force × length."""
        return self in (ForceComponent.T, ForceComponent.M2, ForceComponent.M3)

    @property
    def quantity_kind(self) -> str:
        """The :class:`UnitConverter` quantity this component is measured in."""
        return "moment" if self.is_moment else "force"


# Map (component, end) → index into the local-force vector for 3D and 2D.
_INDEX_3D = {
    (ForceComponent.N, "i"): 0,
    (ForceComponent.N, "j"): 6,
    (ForceComponent.V2, "i"): 1,
    (ForceComponent.V2, "j"): 7,
    (ForceComponent.V3, "i"): 2,
    (ForceComponent.V3, "j"): 8,
    (ForceComponent.T, "i"): 3,
    (ForceComponent.T, "j"): 9,
    (ForceComponent.M2, "i"): 4,
    (ForceComponent.M2, "j"): 10,
    (ForceComponent.M3, "i"): 5,
    (ForceComponent.M3, "j"): 11,
}
_INDEX_2D = {
    (ForceComponent.N, "i"): 0,
    (ForceComponent.N, "j"): 3,
    (ForceComponent.V2, "i"): 1,
    (ForceComponent.V2, "j"): 4,
    (ForceComponent.M3, "i"): 2,
    (ForceComponent.M3, "j"): 5,
}

# Truss elements expose a different localForce layout than frames:
# 2D truss → 4-vector [N_i, 0, N_j, 0]  (only axial; shears are zero-padded)
# 3D truss → 6-vector [N_i, 0, 0, N_j, 0, 0]
# So we map only the N component; other components return None.
_INDEX_TRUSS_2D = {
    (ForceComponent.N, "i"): 0,
    (ForceComponent.N, "j"): 2,
}
_INDEX_TRUSS_3D = {
    (ForceComponent.N, "i"): 0,
    (ForceComponent.N, "j"): 3,
}

#: How every diagram, table and check shows an axial force: **tension positive**, as
#: SAP2000 and ETABS do (the owner's ruling, slice 26). OpenSees reports end i's N
#: negative in tension, so an axial value is ``AXIAL_SIGN`` times end i's force and
#: minus that at end j; shear, torsion and moment keep end i's sign.
AXIAL_SIGN = -1.0


def diagram_sign(component: ForceComponent) -> float:
    """The factor from end i's ``localForce`` to the value shown: :data:`AXIAL_SIGN` for
    the axial force, 1 for the others (end j takes the opposite of it)."""
    return AXIAL_SIGN if component is ForceComponent.N else 1.0


def axial_indices(element: Any, n_components: int) -> tuple[int, int] | None:
    """``localForce`` indices of the axial force at end i and end j of a frame member or a
    truss, None for another element (a link reports global forces)."""
    from opensees_studio.core import CorotTrussElement, TrussElement

    if isinstance(element, (TrussElement, CorotTrussElement)):
        index = _INDEX_TRUSS_3D if n_components >= 6 else _INDEX_TRUSS_2D
    elif isinstance(element, FrameMember) and n_components in (6, 12):
        index = _INDEX_3D if n_components >= 12 else _INDEX_2D
    else:
        return None
    i, j = index[(ForceComponent.N, "i")], index[(ForceComponent.N, "j")]
    return (i, j) if j < n_components else None


@dataclass
class DiagramData:
    """Per-element force values for a chosen component, ready to render.

    Attributes
    ----------
    component:
        Which scalar component these values represent.
    element_ids:
        Length-N array of element IDs (parallel to the value arrays).
    values_i, values_j:
        Length-N arrays of the component's value at each element's i/j end.
        Each value is the force on the member at end i as OpenSees reports it,
        end j's sign flipped so the diagram is continuous, except the axial force,
        which is shown **tension positive** (:data:`AXIAL_SIGN`); positive shear and
        moment along and about the local axes at end i, by the right-hand rule.
    abs_max:
        Largest absolute value across all elements; used to normalize
        diagram heights so the largest force draws at the requested scale.
    ends:
        Element id → the two points the end forces act at, for a member whose
        flexible part does not run joint to joint (rigid end zones, an
        insertion point). The end forces are those of the flexible part, so
        the diagram is drawn there. Every other element runs node to node.
    """

    component: ForceComponent
    element_ids: np.ndarray
    values_i: np.ndarray
    values_j: np.ndarray
    abs_max: float
    ends: dict[int, tuple[np.ndarray, np.ndarray]] = field(default_factory=dict)
    stations: dict[int, tuple[np.ndarray, np.ndarray]] = field(default_factory=dict)
    """Element id → ``(s, values)``: stations along a loaded member's flexible part, ``s`` the
    fraction from end i (ascending, 0 first and 1 last; a repeated ``s`` is a jump under a
    point load), ``values`` in the sign of ``values_i`` / ``values_j``. A member without a
    span load, or a diagram that was not asked for stations, has no entry: it is linear."""


# ──────────────────────────── stations under span loads ────────────────────────────
_STATION_INTERVALS = 24
_EPS = 1e-9

_Segment = tuple[float, float, tuple[float, ...], tuple[float, ...]]
_Point = tuple[float, tuple[float, float, float]]


def _series_scale(project: Project, pattern: Any, time: float) -> float | None:
    """The pattern's series at ``time``, None when it is not a plain ramp or constant."""
    series = next(
        (ts for ts in project.time_series if ts.id == getattr(pattern, "time_series_id", None)),
        None,
    )
    if isinstance(series, LinearTimeSeries):
        return float(series.factor) * time
    if isinstance(series, ConstantTimeSeries):
        return float(series.factor)
    return None


def _preload_scales(project: Project, case: Any) -> list[tuple[int, float | None]] | None:
    """``(pattern id, scale)`` of every pattern ``loadConst`` holds after the preload cases.

    The preloads run as the runner runs them (``OpenSeesRunner._run_preload_sequence``):
    the whole chain, oldest first, each frozen with ``loadConst -time 0`` before the
    next one starts, so a linear series is held at the pseudo-time of its own
    preload's last step. None when the preloads cannot run (a cycle, a missing case).
    """
    patterns = {p.id: p for p in project.load_patterns}
    try:
        preloads = preload_history(project.analyses, case)
    except (TypeError, ValueError):
        return None
    out: list[tuple[int, float | None]] = []
    for preload in preloads:
        time = preload.n_steps * preload.load_factor_increment
        for position, pid in enumerate(preload.pattern_ids):
            scale = _series_scale(project, patterns.get(pid), time)
            out.append((pid, None if scale is None else scale * preload.factor_of(position)))
    return out


def _own_scales(
    project: Project,
    case: StaticCase | PushoverCase | TransientCase,
    row: int,
    load_factor: np.ndarray | None = None,
) -> list[tuple[int, float | None]]:
    """``(pattern id, scale)`` of the case's own patterns at a row of its results.

    A pushover's reference pattern acts with its series at the pseudo-time of the
    displacement control, ``load_factor[row]`` of the results. A result stored
    before that was recorded has none: None, except at row 0 where it is 0.
    """
    patterns = {p.id: p for p in project.load_patterns}
    out: list[tuple[int, float | None]] = []
    for position, pid in enumerate(case.pattern_ids):
        pattern = patterns.get(pid)
        scale: float | None
        if isinstance(case, StaticCase):
            time = (row + 1) * case.load_factor_increment
            scale = _series_scale(project, pattern, time)
            scale = None if scale is None else scale * case.factor_of(position)
        elif isinstance(case, TransientCase):
            scale = _series_scale(project, pattern, (row + 1) * case.dt)
        else:
            # A constant pattern without preload cases is the legacy gravity step: it is
            # on before row 0. Everything else starts with the push.
            at_start = _series_scale(project, pattern, 0.0)
            constant = at_start is not None and at_start == _series_scale(project, pattern, 1.0)
            if constant and (row > 0 or not case.preload_case_ids):
                scale = at_start
            elif load_factor is not None and row < len(load_factor):
                scale = _series_scale(project, pattern, float(load_factor[row]))
            else:
                scale = 0.0 if row == 0 else None
        out.append((pid, scale))
    return out


def _acting_scales(
    project: Project, results: SpanResults, step: int
) -> list[tuple[int, float | None]] | None:
    """``(pattern id, scale)`` of every pattern acting at ``step``; None for an unknown case."""
    case = next((c for c in project.analyses if c.id == results.case_id), None)
    if not isinstance(case, (StaticCase, PushoverCase, TransientCase)):
        return None
    rows = results.n_steps + (1 if isinstance(case, PushoverCase) else 0)
    held = _preload_scales(project, case)
    if held is None:
        return None
    if isinstance(case, TransientCase):
        held = [(pid, scale) for pid, scale in held if pid not in case.remove_patterns]
    load_factor = getattr(results, "load_factor", None)
    return [*held, *_own_scales(project, case, step % max(rows, 1), load_factor)]


def _staged_scales(
    project: Project, results: SpanResults, step: int
) -> list[tuple[int, float | None, set[int] | None]] | None:
    """``(pattern id, scale, weighed elements)`` acting at the end of stage ``step``.

    None when ``results`` is not a staged case's. A stage applies the patterns
    no earlier stage applied, ramped to the end of their series (``n_steps`` of
    ``1 / n_steps``, then ``loadConst``; at once on a constant series when the
    case is time-dependent), so at stage ``k`` every pattern of stages ``0..k``
    acts in full. Its self weight weighs only the elements the stage builds (the
    initial ones with the first stage), as the runner does: a member built later
    carries none of an earlier stage's self weight. Loads on a member that is not
    there when they are applied are refused by the stage plan.
    """
    from opensees_studio.core import StagedCase
    from opensees_studio.core.staging import stage_plan

    case = next((c for c in project.analyses if c.id == results.case_id), None)
    if not isinstance(case, StagedCase):
        return None
    plan = stage_plan(project, case)
    patterns = {p.id: p for p in project.load_patterns}
    last = step % max(len(case.stages), 1)
    out: list[tuple[int, float | None, set[int] | None]] = []
    done: set[int] = set()
    for k, stage in enumerate(case.stages[: last + 1]):
        built = set(plan.added[k]) | (set(plan.initial) if k == 0 else set())
        for pid in stage.pattern_ids:
            if pid in done:
                continue
            done.add(pid)
            scale = 1.0 if case.time_dependent else _series_scale(project, patterns.get(pid), 1.0)
            out.append((pid, scale, built))
    return out


def _case_member_loads(
    project: Project, results: SpanResults, step: int
) -> dict[int, tuple[list[_Segment], list[_Point]]] | None:
    """Span loads each member carries at ``step`` of the case behind ``results``.

    ``{element id: (segments, points)}`` as :func:`split_member_loads` takes
    them, scaled by each pattern's time series at that step and by its factor in
    the case, the patterns of the preload cases included. None when the case is
    unknown or a pattern with span loads uses a time series that is not a plain
    ramp or constant, so the caller falls back to straight lines.
    """
    staged = _staged_scales(project, results, step)
    scales = staged if staged is not None else _acting_scales(project, results, step)
    if scales is None:
        return None
    patterns = {p.id: p for p in project.load_patterns}
    out: dict[int, tuple[list[_Segment], list[_Point]]] = {}

    def add(eid: int) -> tuple[list[_Segment], list[_Point]]:
        return out.setdefault(eid, ([], []))

    for entry in scales:
        pid, factor = entry[0], entry[1]
        weighed = entry[2] if len(entry) > 2 else None
        pattern = patterns.get(pid)
        if not isinstance(pattern, PlainLoadPattern):
            continue
        uniform = [
            *pattern.element_loads,
            *self_weight_loads(project, pattern.self_weight, weighed),
            *_tendon_span_loads(project, pattern),
        ]
        distributed = pattern_distributed_loads(project, pattern)
        if not (uniform or distributed or pattern.point_loads):
            continue
        if factor is None:
            return None
        scale = factor
        for ul in uniform:
            w = (scale * ul.wx, scale * ul.wy, scale * ul.wz)
            add(ul.element_id)[0].append((0.0, 1.0, w, w))
        for dl in distributed:
            w0 = tuple(scale * v for v in dl.start())
            w1 = tuple(scale * v for v in dl.end())
            add(dl.element_id)[0].append((dl.x_start, dl.x_end, w0, w1))
        for pl in pattern.point_loads:
            p = (scale * pl.px, scale * pl.py, scale * pl.pz)
            add(pl.element_id)[1].append((pl.x, p))
    return out


def _tendon_span_loads(project: Project, pattern: PlainLoadPattern) -> list[Any]:
    """The pressure and friction of the pattern's tendons along their members (local).

    A tendon reaches OpenSees as its anchorage forces at the member's joints and
    this uniform load along it (``core.prestress``); the joints' forces are in
    the end forces already, the uniform load is a span load like any other.
    """
    from opensees_studio.core.prestress import PrestressError, tendon_equivalent_loads

    out = []
    for tendon in pattern.tendon_loads:
        try:
            out.append(tendon_equivalent_loads(project, tendon)[4])
        except PrestressError:
            continue  # the runner refuses the case: nothing was solved with it
    return out


def case_member_loads(
    project: Project, results: SpanResults, step: int = -1
) -> dict[int, tuple[list[_Segment], list[_Point]]]:
    """Public view of :func:`_case_member_loads`: the span loads a case carries.

    The element diagram window reads the same scaled loads the force diagram
    uses, so a self-weight or a time-series factor cannot be counted twice.
    Empty when they are not known (:func:`span_loads_known`).
    """
    return _case_member_loads(project, results, step) or {}


def span_loads_known(project: Project, results: SpanResults, step: int = -1) -> bool:
    """False when the case, or the scale of one of its span loads, cannot be read back."""
    return _case_member_loads(project, results, step) is not None


STALE_PUSHOVER_NOTE = (
    "This pushover result was stored before version 0.0.84, without the load factor of "
    "each step: the forces along members with span loads are not known and are drawn "
    "as straight lines between their ends. Run the case again for correct span forces."
)
"""What the results view and the force diagram say about an old pushover result."""


def stale_pushover_note(project: Project | None, results: object) -> str:
    """:data:`STALE_PUSHOVER_NOTE` for a pushover result stored without its load factor.

    Only when it matters: the result has no per-step load factor (a file written
    before 0.0.84) and a reference pattern of the case puts a span load on a
    member, so its span forces cannot be read back. "" otherwise.
    """
    if project is None or not isinstance(results, PushoverResults):
        return ""
    if results.load_factor is not None or span_loads_known(project, results, -1):
        return ""
    return STALE_PUSHOVER_NOTE


def _force_rows(results: SpanResults, step: int) -> dict[int, np.ndarray]:
    """Element id → its ``localForce`` vector at ``step``."""
    if isinstance(results, TransientResults):
        return results.element_forces_at(step)
    return {
        eid: np.asarray(forces[step], dtype=float)
        for eid, forces in results.element_forces.items()
        if forces.size
    }


def _load_sums(
    pieces: Sequence[ClearPiece],
    points: Sequence[ClearPoint],
    clear: float,
    x: float,
    inclusive: bool,
) -> tuple[np.ndarray, np.ndarray]:
    """``(F, M1)``: the resultant of the loads between 0 and ``x`` and its first moment about 0.

    Both are local ``(x, y, z)`` vectors; ``x`` is a distance along the flexible
    part and a point load at exactly ``x`` counts when ``inclusive``.
    """
    force = np.zeros(3)
    moment = np.zeros(3)
    for piece in pieces:
        d_a, d_b = piece.a * clear, piece.b * clear
        if x <= d_a or d_b <= d_a:
            continue
        e = min(x, d_b)
        n = e - d_a
        slope = (np.asarray(piece.w_b) - np.asarray(piece.w_a)) / (d_b - d_a)
        w0 = np.asarray(piece.w_a)
        force += w0 * n + slope * n * n / 2.0
        moment += w0 * (e * e - d_a * d_a) / 2.0 + slope * (
            (e**3 - d_a**3) / 3.0 - d_a * (e * e - d_a * d_a) / 2.0
        )
    for point in points:
        p = point.x * clear
        if p < x - _EPS * clear or (inclusive and p <= x + _EPS * clear):
            force += point.p
            moment += p * point.p
    return force, moment


def _station_value(
    component: ForceComponent,
    end_i: np.ndarray,
    loads: tuple[np.ndarray, np.ndarray],
    x: float,
) -> float:
    """Internal force at distance ``x`` from end i: the end force plus the loads before ``x``.

    ``end_i`` is ``(N, Vy, Vz, T, My, Mz)`` at end i and ``loads`` the
    ``(F, M1)`` sums of the span loads before ``x``; every force acts on the
    member, as OpenSees reports its end forces. The moment of a force at
    distance ``p`` about the section at ``x`` is ``(p - x)`` times it.
    """
    f, m1 = loads
    if component is ForceComponent.N:
        return float(end_i[0] + f[0])
    if component is ForceComponent.V2:
        return float(end_i[1] + f[1])
    if component is ForceComponent.V3:
        return float(end_i[2] + f[2])
    if component is ForceComponent.T:
        return float(end_i[3])
    if component is ForceComponent.M3:
        return float(end_i[5] - x * end_i[1] + (m1[1] - x * f[1]))
    return float(end_i[4] + x * end_i[2] - (m1[2] - x * f[2]))


def internal_force_stations(
    component: ForceComponent,
    end_i: Sequence[float],
    value_j: float,
    segments: Sequence[_Segment],
    points: Sequence[_Point],
    layout: Any,
) -> tuple[np.ndarray, np.ndarray] | None:
    """``(s, values)`` of ``component`` along a member's flexible part, None if it stays linear.

    ``end_i`` is ``(N, Vy, Vz, T, My, Mz)`` as OpenSees reports it at end i;
    ``value_j`` the diagram value at end j, which pins the last station. The
    loads are given along the joint-to-joint length, as everywhere else.
    """
    if component is ForceComponent.N:
        return None
    sums = _station_load_sums(segments, points, layout)
    if sums is None:
        return None
    return _stations_from_sums(component, np.asarray(end_i, dtype=float), value_j, sums)


_StationSums = tuple[list[float], list[float], list[tuple[np.ndarray, np.ndarray]]]
"""``(s, x, (F, M1))`` of every station of a loaded member: what every component shares."""


def _station_load_sums(
    segments: Sequence[_Segment],
    points: Sequence[_Point],
    layout: Any,
) -> _StationSums | None:
    """The stations of a member under span loads and the load sums before each, None unloaded.

    They do not depend on the component, so the diagrams of one member share them.
    """
    if not (segments or points):
        return None
    clear = layout.clear_length
    split = split_member_loads(layout, segments, points)
    if not split.pieces and not split.points:
        return None
    abscissae = {k / _STATION_INTERVALS for k in range(_STATION_INTERVALS + 1)}
    jumps = {pt.x for pt in split.points if 0.0 < pt.x < 1.0}
    for piece in split.pieces:
        abscissae.update((piece.a, piece.b))
    abscissae.update(jumps)
    ordered = sorted(a for a in abscissae if 0.0 <= a <= 1.0)
    s: list[float] = []
    xs: list[float] = []
    sums: list[tuple[np.ndarray, np.ndarray]] = []
    for a in ordered:
        sides = (False, True) if any(abs(a - j) < _EPS for j in jumps) else (True,)
        for inclusive in sides:
            x = a * clear
            s.append(a)
            xs.append(x)
            sums.append(_load_sums(split.pieces, split.points, clear, x, inclusive))
    return s, xs, sums


def _stations_from_sums(
    component: ForceComponent,
    ends: np.ndarray,
    value_j: float,
    sums: _StationSums,
) -> tuple[np.ndarray, np.ndarray]:
    s, xs, loads = sums
    values = [_station_value(component, ends, load, x) for x, load in zip(xs, loads, strict=True)]
    values[0] = _station_value(component, ends, (np.zeros(3), np.zeros(3)), 0.0)
    values[-1] = value_j
    return np.asarray(s, dtype=float), np.asarray(values, dtype=float)


def internal_forces_at(
    component: ForceComponent,
    end_i: Sequence[float],
    value_j: float,
    segments: Sequence[_Segment],
    points: Sequence[_Point],
    layout: Any,
    fractions: Sequence[float],
) -> np.ndarray:
    """``component`` at each fraction of a member's flexible part, by the statics of the stations.

    The same sums :func:`internal_force_stations` draws, at the positions asked
    for; a point load exactly at a fraction counts as passed. End i is the
    reported end force and end j ``value_j``, as on the diagram. Axial force and
    torsion are those of end i (no distributed axial force or torque is drawn).
    """
    ends = np.asarray(end_i, dtype=float)
    clear = layout.clear_length
    split = split_member_loads(layout, segments, points)
    out = []
    for a in fractions:
        if a <= 0.0:
            out.append(_station_value(component, ends, (np.zeros(3), np.zeros(3)), 0.0))
        elif a >= 1.0:
            out.append(value_j)
        else:
            x = float(a) * clear
            loads = _load_sums(split.pieces, split.points, clear, x, True)
            out.append(_station_value(component, ends, loads, x))
    return np.asarray(out, dtype=float)


def _local_end_i(row: np.ndarray, n_components: int) -> list[float]:
    """``(N, Vy, Vz, T, My, Mz)`` at end i from a 6- or 12-component ``localForce`` row."""
    if n_components >= 12:
        return [float(v) for v in row[:6]]
    return [float(row[0]), float(row[1]), 0.0, 0.0, 0.0, float(row[2])]


def extract_diagram_data(
    project: Project,
    results: SpanResults,
    component: ForceComponent,
    *,
    step: int = -1,
    stations: bool = False,
) -> DiagramData:
    """Build a :class:`DiagramData` for a given component and analysis step.

    ``stations`` adds the intermediate stations of loaded members (see the
    module docstring). It needs ``results`` to be the results of a static, pushover
    or transient case of ``project`` (not a combination), whose loads it reads back.

    Skips elements that:
    - Have no entry in ``results.element_forces`` (e.g. didn't return forces).
    - Don't expose the requested component in their force vector
      (e.g. asking for V3 on a 2D element with only 6 components).
    """
    return extract_diagram_set(project, results, (component,), step=step, stations=stations)[
        component
    ]


def extract_diagram_set(
    project: Project,
    results: SpanResults,
    components: Sequence[ForceComponent],
    *,
    step: int = -1,
    stations: bool = False,
) -> dict[ForceComponent, DiagramData]:
    """:func:`extract_diagram_data` of several components, sharing each member's work.

    The layout of a member, the loads it carries and the load sums at its
    stations are the same for every component, so a caller that needs every
    diagram of a case (the design check) reads them once instead of once per
    component.
    """
    ids: dict[ForceComponent, list[int]] = {c: [] for c in components}
    vi: dict[ForceComponent, list[float]] = {c: [] for c in components}
    vj: dict[ForceComponent, list[float]] = {c: [] for c in components}
    ends: dict[ForceComponent, dict[int, tuple[np.ndarray, np.ndarray]]] = {
        c: {} for c in components
    }
    station_data: dict[ForceComponent, dict[int, tuple[np.ndarray, np.ndarray]]] = {
        c: {} for c in components
    }
    member_loads = case_member_loads(project, results, step) if stations else {}
    rows = _force_rows(results, step)

    # Local import to avoid a cycle (element classes live in core.geometry).
    from opensees_studio.core import CorotTrussElement, TrussElement

    truss_types = (TrussElement, CorotTrussElement)
    coords = {node.id: node.coords for node in project.nodes}

    for el in project.elements:
        # A diagram is drawn between two ends: a quad or a shell returns a
        # 24-component element force vector, but it has no i/j stations to plot
        # along. Reading its components through the beam index map produced
        # nonsense magnitudes and then killed the renderer, which unpacked
        # `n_i, n_j = el.nodes`.
        if len(el.nodes) != 2:
            continue
        row = rows.get(el.id)
        if row is None or row.size == 0:
            continue
        n_components = row.size

        if isinstance(el, truss_types):
            # Truss elements only carry axial — shears/moments not defined.
            idx_map = _INDEX_TRUSS_3D if n_components >= 6 else _INDEX_TRUSS_2D
        else:
            idx_map = _INDEX_3D if n_components >= 12 else _INDEX_2D
        # What every component of a frame member shares, worked out on first need.
        prepared = False
        layout: Any = None
        sums: _StationSums | None = None
        end_i: np.ndarray | None = None
        for component in components:
            idx_i = idx_map.get((component, "i"))
            idx_j = idx_map.get((component, "j"))
            if idx_i is None or idx_j is None or idx_j >= n_components:
                continue
            ids[component].append(el.id)
            if isinstance(el, FrameMember):
                if not prepared:
                    prepared = True
                    try:
                        layout = member_layout(project, el, coords)
                    except ValueError:
                        layout = None
                    loads = member_loads.get(el.id)
                    if layout is not None and loads is not None:
                        sums = _station_load_sums(loads[0], loads[1], layout)
                        end_i = np.asarray(_local_end_i(row, n_components), dtype=float)
                if layout is not None and (layout.has_offset("i") or layout.has_offset("j")):
                    ends[component][el.id] = (layout.face_i, layout.face_j)
                if sums is not None and end_i is not None and component is not ForceComponent.N:
                    station_data[component][el.id] = _stations_from_sums(
                        component, end_i, -float(row[idx_j]), sums
                    )
            # OpenSees localForce returns dual-sign end forces: at end-j the
            # "internal" force is reported with the sign that points opposite
            # to end-i (equilibrium convention). For drawing continuous
            # shear/moment/axial diagrams we need a single sign convention
            # along the element — so flip end-j's sign. This is the same
            # transformation every FE post-processor does.
            sign = diagram_sign(component)
            vi[component].append(sign * float(row[idx_i]))
            vj[component].append(-sign * float(row[idx_j]))

    out: dict[ForceComponent, DiagramData] = {}
    for component in components:
        ids_arr = np.asarray(ids[component], dtype=int)
        vi_arr = np.asarray(vi[component], dtype=float)
        vj_arr = np.asarray(vj[component], dtype=float)
        abs_max = float(np.max(np.abs(np.concatenate([vi_arr, vj_arr])))) if ids[component] else 0.0
        for _, values in station_data[component].values():
            abs_max = max(abs_max, float(np.max(np.abs(values))))
        out[component] = DiagramData(
            component=component,
            element_ids=ids_arr,
            values_i=vi_arr,
            values_j=vj_arr,
            abs_max=abs_max,
            ends=ends[component],
            stations=station_data[component],
        )
    return out


def element_force_curve(
    project: Project,
    results: SpanResults,
    element_id: int,
    component: ForceComponent,
    *,
    step: int = -1,
    stations: bool = True,
) -> tuple[np.ndarray, np.ndarray] | None:
    """``(s, values)`` of one component along one element, or None when not reported.

    ``s`` is the fraction from end i (0 first, 1 last, a repeated value is a
    jump under a point load) and ``values`` uses the same sign as
    :class:`DiagramData`'s ``values_i`` / ``values_j``. ``stations`` adds the
    intermediate stations of a loaded member exactly as
    :func:`extract_diagram_data` does; it needs the results of a static, pushover
    or transient case, whose loads are read back.

    This is the single-element path of the force diagram: the element window
    asks for one member instead of rebuilding every diagram.
    """
    element = next((el for el in project.elements if el.id == element_id), None)
    if element is None or len(element.nodes) != 2:
        return None
    row = _force_rows(results, step).get(element_id)
    if row is None or row.size == 0:
        return None
    n_components = row.size

    # Local import to avoid a cycle (element classes live in core.geometry).
    from opensees_studio.core import CorotTrussElement, TrussElement

    if isinstance(element, (TrussElement, CorotTrussElement)):
        idx_map = _INDEX_TRUSS_3D if n_components >= 6 else _INDEX_TRUSS_2D
    else:
        idx_map = _INDEX_3D if n_components >= 12 else _INDEX_2D
    idx_i = idx_map.get((component, "i"))
    idx_j = idx_map.get((component, "j"))
    if idx_i is None or idx_j is None or idx_j >= n_components:
        return None

    sign = diagram_sign(component)
    value_i = sign * float(row[idx_i])
    value_j = -sign * float(row[idx_j])
    if stations and isinstance(element, FrameMember):
        try:
            layout = member_layout(project, element)
        except ValueError:
            layout = None
        if layout is not None:
            loads = case_member_loads(project, results, step).get(element_id)
            if loads is not None:
                found = internal_force_stations(
                    component,
                    _local_end_i(row, n_components),
                    value_j,
                    loads[0],
                    loads[1],
                    layout,
                )
                if found is not None:
                    return found
    return np.array([0.0, 1.0]), np.array([value_i, value_j])


def element_force_at(
    project: Project,
    results: SpanResults,
    element_id: int,
    component: ForceComponent,
    fractions: Sequence[float],
    *,
    step: int = -1,
) -> np.ndarray | None:
    """``component`` of one frame member at ``fractions`` of its span, None when not reported.

    The values a force diagram draws through (:func:`element_force_curve`), at
    the positions asked for: the end forces and the span loads acting at
    ``step``. A member without span loads is linear between its ends.
    """
    element = next((el for el in project.elements if el.id == element_id), None)
    if not isinstance(element, FrameMember):
        return None
    row = _force_rows(results, step).get(element_id)
    if row is None or row.size == 0:
        return None
    n_components = row.size
    idx_map = _INDEX_3D if n_components >= 12 else _INDEX_2D
    idx_i = idx_map.get((component, "i"))
    idx_j = idx_map.get((component, "j"))
    if idx_i is None or idx_j is None or idx_j >= n_components:
        return None
    sign = diagram_sign(component)
    value_i, value_j = sign * float(row[idx_i]), -sign * float(row[idx_j])
    loads = case_member_loads(project, results, step).get(element_id)
    if loads is None or component is ForceComponent.N:
        s = np.asarray(fractions, dtype=float)
        return value_i + (value_j - value_i) * s
    layout = member_layout(project, element)
    return internal_forces_at(
        component,
        _local_end_i(row, n_components),
        value_j,
        loads[0],
        loads[1],
        layout,
        fractions,
    )


def envelope_diagram_data(
    project: Project,
    upper: StaticResults,
    lower: StaticResults,
    component: ForceComponent,
) -> DiagramData:
    """The max and the min diagram of an envelope, as one :class:`DiagramData`.

    Each element appears twice, once per bound, so a renderer draws both
    ribbons and labels the largest value of the max diagram and the smallest of
    the min one. ``upper`` and ``lower`` are the bounds of a
    :class:`~opensees_studio.services.results.CombinationResults`, whose forces
    are bounded in the diagram's sign convention.
    """
    a = extract_diagram_data(project, upper, component)
    b = extract_diagram_data(project, lower, component)
    return DiagramData(
        component=component,
        element_ids=np.concatenate([a.element_ids, b.element_ids]),
        values_i=np.concatenate([a.values_i, b.values_i]),
        values_j=np.concatenate([a.values_j, b.values_j]),
        abs_max=max(a.abs_max, b.abs_max),
        # Both bounds act on the same flexible parts.
        ends={**a.ends, **b.ends},
    )


def auto_scale(project: Project, data: DiagramData, target_fraction: float = 0.08) -> float:
    """Suggested geometric scale so the max diagram draws at ``target_fraction``
    of the model's bounding box diagonal.

    Returns 1.0 for empty data or zero-magnitude force fields.
    """
    if data.abs_max <= 0.0 or not project.nodes:
        return 1.0
    coords = np.array([n.coords for n in project.nodes], dtype=float)
    bbox = float(np.linalg.norm(coords.max(axis=0) - coords.min(axis=0)))
    if bbox <= 0.0:
        return 1.0
    return (bbox * target_fraction) / data.abs_max
