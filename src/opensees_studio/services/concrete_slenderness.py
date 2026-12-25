"""Slenderness of the RC columns of a solved frame (ACI 318-19 6.6.4), for the check and the design.

:class:`FrameSway` magnifies the moments and shears of the loads that move a storey
sideways by ``δs = 1 / (1 - Q)``; the check and the design read them through
``LoadSetDemands.values``, so beams get the magnified end moments of the columns too
(6.6.4.6.3). :class:`ColumnSlenderness` then magnifies each column along its length.

* The **storey** of a column is every column between the same two elevations. ``ΣPu`` and
  ``Vus`` are what the members cut just above its foot carry: the storey forces of the
  results when the project defines that storey (walls included), else the frames and
  trusses of the cut. ``Δo / Vus`` comes from the static case with the largest shear in
  the direction.
* A case **sways** the storey when its drift passes ``lc / 1500``; a response spectrum
  case always does. A case that carries P-Delta is already second order: its moments
  are left as they are.
* A column cut in pieces by joints that nothing else reaches is one column.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from opensees_studio.core.design import aci318_slenderness as slenderness
from opensees_studio.core.design.aci318 import Check, RcSection
from opensees_studio.core.design.rc_shapes import CircGeometry
from opensees_studio.core.design.second_order import carries_p_delta
from opensees_studio.core.design.settings import ConcreteDesign
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.core.sections.concrete import concrete_modulus
from opensees_studio.core.storeys import storey_levels
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.services.rc_frame_geometry import DIRECTIONS, RcFrame, RcMember
from opensees_studio.services.results import ResponseSpectrumResults, StaticResults

Alternative = Mapping[int, float]

#: A drift over the storey height that counts as appreciable sidesway.
SWAY_DRIFT = 1.0 / 1500.0
#: The components each local axis of a member bends with.
_PLANE = {"y": ("M3", "V2"), "z": ("M2", "V3")}


@dataclass
class ColumnRun:
    """The elements of one column between the joints that hold it, foot first."""

    elements: list[int]
    foot: int
    head: int
    bottom: float
    top: float

    @property
    def height(self) -> float:
        return self.top - self.bottom


@dataclass
class _Storey:
    bottom: float
    top: float
    runs: list[ColumnRun]
    drift: dict[int, np.ndarray] = field(default_factory=dict)
    """Case id → mean relative displacement of the heads, X and Y."""
    force: dict[int, np.ndarray] = field(default_factory=dict)
    """Case id → what the storey carries: shear X, shear Y and compression."""
    flexibility: np.ndarray = field(default_factory=lambda: np.zeros(2))
    """``Δo / Vus`` in X and Y."""


def _last(values: Any) -> np.ndarray:
    row: np.ndarray = np.atleast_2d(np.asarray(values, dtype=float))[-1]
    return row


def column_runs(project: Any, frame: RcFrame) -> list[ColumnRun]:
    """The columns of ``frame``, pieces joined where only two of them meet."""
    reach: dict[int, int] = {}
    for element in project.elements:
        for node in element.nodes:
            reach[node] = reach.get(node, 0) + 1
    heads = {
        joint.below[0]: joint.above[0]
        for joint in frame.joints.values()
        if len(joint.below) == len(joint.above) == 1 and reach.get(joint.node_id) == 2
        if not any(project.node(joint.node_id).restraint)
    }
    held = {n for d in getattr(project, "diaphragms", []) for n in d.constrained_nodes}
    heads = {k: v for k, v in heads.items() if frame.column_ends(k)[1] not in held}
    runs = []
    for eid, member in frame.members.items():
        if member.kind != "column" or eid in heads.values():
            continue
        chain = [eid]
        while chain[-1] in heads:
            chain.append(heads[chain[-1]])
        foot, head = frame.column_ends(chain[0])[0], frame.column_ends(chain[-1])[1]
        z = [float(project.node(n).coords[2]) for n in (foot, head)]
        runs.append(ColumnRun(chain, foot, head, z[0], z[1]))
    return runs


class FrameSway:
    """``δs`` of every storey, for each combination and direction."""

    def __init__(self, project: Any, results: Mapping[int, Any], frame: RcFrame) -> None:
        self.frame = frame
        self.runs = column_runs(project, frame)
        cases = {c.id: c for c in project.analyses}
        self.second_order = {
            cid for cid in results if cid in cases and carries_p_delta(project, cases[cid])
        }
        self.spectra = {
            cid for cid, found in results.items() if isinstance(found, ResponseSpectrumResults)
        }
        self.storeys = self._storeys(project, results)
        self._of_column = {
            eid: k for k, s in enumerate(self.storeys) for run in s.runs for eid in run.elements
        }
        self._planes = {eid: self._plane(m) for eid, m in frame.members.items()}
        self._cache: dict[tuple[int, int, int], float] = {}
        self._alternatives: dict[int, Alternative] = {}

    # ── the storeys ──────────────────────────────────────────────────
    def _storeys(self, project: Any, results: Mapping[int, Any]) -> list[_Storey]:
        tolerance = 1e-3 * max((r.height for r in self.runs), default=1.0)
        storeys: list[_Storey] = []
        for run in sorted(self.runs, key=lambda r: (r.bottom, r.top)):
            for storey in storeys:
                if max(abs(storey.bottom - run.bottom), abs(storey.top - run.top)) <= tolerance:
                    storey.runs.append(run)
                    break
            else:
                storeys.append(_Storey(run.bottom, run.top, [run]))
        lateral = 1 if project.ndm == 2 else 2
        levels = storey_levels(project) if project.storeys else []
        axes = _frame_axes(project)
        for storey in storeys:
            level = next(
                (
                    lv
                    for lv in levels
                    if abs(lv.below - storey.bottom) <= tolerance
                    and abs(lv.storey.elevation - storey.top) <= tolerance
                ),
                None,
            )
            limit = storey.bottom + tolerance
            for cid, found in results.items():
                if not isinstance(found, StaticResults):
                    continue
                storey.drift[cid] = _drift(storey, found, lateral)
                shear = found.storey_shear.get(level.storey.id) if level is not None else None
                if shear is not None:
                    row = _last(shear)
                    force = np.array([row[0], row[1] if lateral == 2 else 0.0, -row[-1]])
                else:
                    force = _frame_cut(project, axes, found, limit)
                storey.force[cid] = force
            for k in range(2):
                driven = [
                    cid
                    for cid, force in storey.force.items()
                    if cid not in self.second_order and abs(force[k]) > 0.0
                ]
                if driven:
                    cid = max(driven, key=lambda c: abs(storey.force[c][k]))
                    storey.flexibility[k] = abs(storey.drift[cid][k] / storey.force[cid][k])
        return storeys

    def sways(self, storey: _Storey, cid: int, k: int) -> bool:
        if cid in self.second_order:
            return False
        if cid in self.spectra:
            return True
        drift = storey.drift.get(cid)
        return drift is not None and abs(drift[k]) > SWAY_DRIFT * (storey.top - storey.bottom)

    def index(self, alternative: Alternative, storey: _Storey, k: int) -> float:
        """``Q`` of the storey under the combination: 0 when no load of it sways the storey."""
        if not any(f != 0.0 and self.sways(storey, c, k) for c, f in alternative.items()):
            return 0.0
        pu = sum(f * storey.force[c][2] for c, f in alternative.items() if c in storey.force)
        return slenderness.stability_index(
            pu, storey.flexibility[k], 1.0, storey.top - storey.bottom
        )

    def magnifier(self, alternative: Alternative, storey: int, k: int) -> float:
        """``δs`` in direction ``k`` (0: X, 1: Y), not capped."""
        key = (id(alternative), storey, k)
        if key not in self._cache:
            self._alternatives[id(alternative)] = alternative  # keeps the id from being reused
            self._cache[key] = slenderness.sway_magnifier(
                self.index(alternative, self.storeys[storey], k)
            )
        return self._cache[key]

    # ── the members ──────────────────────────────────────────────────
    def _plane(self, member: RcMember) -> dict[str, tuple[int, list[int]]]:
        """Component → (direction, storeys) of the bending that the sway drives."""
        if member.kind == "column":
            storeys = [self._of_column[member.element.id]]
            return {
                component: (self.direction(member, axis), storeys)
                for axis, components in _PLANE.items()
                for component in components
            }
        k = 0 if member.direction == "X" else 1
        axis = "y" if abs(member.local_y[2]) >= abs(member.local_z[2]) else "z"
        columns = {
            eid
            for node in member.element.nodes[:2]
            if (joint := self.frame.joints.get(node)) is not None
            for eid in joint.below + joint.above
        }
        storeys = sorted({self._of_column[c] for c in columns})
        return {component: (k, storeys) for component in _PLANE[axis]} if storeys else {}

    @staticmethod
    def direction(member: RcMember, axis: str) -> int:
        """The plan direction (0: X, 1: Y) a column bends towards about curve ``axis``."""
        local = member.local_y if axis == "y" else member.local_z
        return (
            0 if abs(float(local @ DIRECTIONS["X"])) >= abs(float(local @ DIRECTIONS["Y"])) else 1
        )

    def factor(self, alternative: Alternative, eid: int, cid: int, component: str) -> float:
        """What multiplies ``component`` of case ``cid``: ``δs`` (up to 1.5) or 1."""
        plane = self._planes.get(eid, {}).get(component)
        if plane is None:
            return 1.0
        k, storeys = plane
        return max(
            (
                min(self.magnifier(alternative, s, k), slenderness.SWAY_LIMIT)
                for s in storeys
                if self.sways(self.storeys[s], cid, k)
            ),
            default=1.0,
        )


def _drift(storey: _Storey, found: StaticResults, lateral: int) -> np.ndarray:
    rows = [
        _last(found.node_disp[run.head])[:lateral] - _last(found.node_disp[run.foot])[:lateral]
        if run.foot in found.node_disp
        else _last(found.node_disp[run.head])[:lateral]
        for run in storey.runs
        if run.head in found.node_disp
    ]
    out = np.zeros(2)
    if rows:
        out[:lateral] = np.mean(rows, axis=0)
    return out


def _frame_axes(project: Any) -> dict[int, tuple[np.ndarray, float, float]]:
    """Element id → (local axes as rows, elevation of node i, of node j) of every frame."""
    out = {}
    for element in project.elements:
        if not isinstance(element, FRAME_ELEMENT_CLASSES):
            continue
        i, j = (project.node(n).coords for n in element.nodes[:2])
        axes = frame_local_axes(project.ndm, i, j, float(getattr(element, "local_axis_angle", 0.0)))
        if axes is not None:
            out[element.id] = (np.asarray(axes, dtype=float), float(i[2]), float(j[2]))
    return out


def _frame_cut(
    project: Any,
    axes: Mapping[int, tuple[np.ndarray, float, float]],
    found: StaticResults,
    limit: float,
) -> np.ndarray:
    """Shear X, shear Y and compression that the frames crossing ``limit`` carry."""
    total = np.zeros(3)
    size = 2 if project.ndm == 2 else 3
    for eid, (local, zi, zj) in axes.items():
        if (zi <= limit) == (zj <= limit) or eid not in found.element_forces:
            continue
        row = _last(found.element_forces[eid])
        end = 0 if zi <= limit else row.size // 2
        # What the lower node does to the element; the part above passes down its opposite.
        total -= row[end : end + size] @ local[:size]
    return np.array([total[0], total[1], -total[2]])


# ─────────────────────────── along the length ───────────────────────────
@dataclass
class SlenderDemand:
    """The demands of a column with its own second-order effect in them."""

    values: dict[str, np.ndarray]
    extra: list[tuple[float, float, float]]
    """Rows (N, M3, M2) of the minimum moments of 6.6.4.5.4, one axis at a time; N is
    tension positive, as in the diagrams."""
    checks: list[Check]
    notes: list[str]


class ColumnSlenderness:
    """Magnifies the moments of each column along its length, besides the sway of the frame."""

    def __init__(
        self,
        project: Any,
        concrete: ConcreteDesign,
        frame: RcFrame,
        sway: FrameSway,
    ) -> None:
        self.frame, self.sway = frame, sway
        self.beta = concrete.sustained_ratio
        self.units = project.meta.units
        self.mm = length_scale(UnitSystem.SI_MM_N, self.units)
        self._run = {eid: run for run in sway.runs for eid in run.elements}

    def covers(self, eid: int) -> bool:
        """Whether ``eid`` is one of the columns of the frame."""
        return eid in self._run

    def _inertia(self, member: RcMember, rc: RcSection, axis: str) -> tuple[float, float]:
        """``(Ig, Ise)`` of the bending of curve ``axis`` about the centroid."""
        column = 0 if axis == "y" else 1
        lever, area = rc.concrete[:, column], rc.concrete[:, 2]
        centre = float((lever * area).sum() / area.sum())
        ise = float((rc.bars[:, 2] * (rc.bars[:, column] - centre) ** 2).sum())
        geometry = member.geometry
        if isinstance(geometry, CircGeometry):
            return math.pi * geometry.diameter**4 / 64.0, ise
        if not geometry.flanged:
            h, b = (geometry.h, geometry.b) if axis == "y" else (geometry.b, geometry.h)
            return b * h**3 / 12.0, ise
        return float((area * (lever - centre) ** 2).sum()), ise

    def length(self, eid: int) -> float:
        """``lu``: the height of the column less the deepest beam at its head."""
        run = self._run[eid]
        last = run.elements[-1]
        beams = self.frame.members[last].length - self.frame.column_clear_height(last)
        return max(sum(self.frame.members[e].length for e in run.elements) - beams, 1e-9)

    def _ends(self, demands: Any, alternative: Alternative, eid: int, component: str) -> Any:
        """Moments at the foot, at mid-height and at the head of the whole column."""
        run = self._run[eid]
        rows = []
        for e in run.elements:
            values = demands.values(alternative, e)[component]
            rows.append(values if self.frame.members[e].axis[2] > 0 else values[::-1])
        foot, head = float(rows[0][0]), float(rows[-1][-1])
        whole = np.concatenate(rows)
        if len({self.frame.members[e].axis[2] > 0 for e in run.elements}) > 1:
            return abs(foot), abs(head), max(abs(foot), abs(head))  # signs do not compare
        return foot, head, float(whole[len(whole) // 2])

    def demand(
        self,
        demands: Any,
        alternative: Alternative,
        eid: int,
        rc: RcSection,
        *,
        bars: bool = True,
    ) -> SlenderDemand:
        """The combination's diagrams with ``δ``; ``bars`` counts the section's bars in ``EI``."""
        values = dict(demands.values(alternative, eid))
        member = self.frame.members[eid]
        out = SlenderDemand(values, [], [], [])
        pu = float(max(-values["N"]))  # the diagrams' N is tension positive
        found: dict[str, slenderness.AxisMagnifier] = {}
        ec = concrete_modulus(rc.fc, self.units)
        for axis, component in (("y", "M3"), ("z", "M2")):
            foot, head, middle = self._ends(demands, alternative, eid, component)
            ig, ise = self._inertia(member, rc, axis)
            ei = slenderness.effective_stiffness(ec, ig, self.beta, rc.es, ise if bars else 0.0)
            depth = member.geometry.h if axis == "y" else member.geometry.b
            m = slenderness.magnify_along_length(
                pu=pu,
                ends=(foot, head),
                middle=middle,
                h=depth,
                ig=ig,
                area=member.geometry.gross_area,
                length=self.length(eid),
                ei=ei,
                mm=self.mm,
            )
            self._sway_check(out, alternative, member, axis)
            if m.slender:
                out.checks.append(
                    Check(
                        f"Slenderness {component}: critical load",
                        pu / (0.75 * m.pc),
                        "6.6.4.5.2",
                        "Pu / 0.75 Pc",
                    )
                )
                if math.isfinite(m.delta):
                    out.checks.append(
                        Check(
                            f"Slenderness {component}: second-order moment",
                            self._second_order(demands, alternative, eid, component, m),
                            "6.2.5.3",
                            "second-order over 1.4 first-order moment",
                        )
                    )
                else:
                    m = replace(m, delta=1.0)  # the critical load already fails
            found[component] = m
            values[component] = values[component] * m.delta
        for component, other in (("M3", "M2"), ("M2", "M3")):
            m = found[component]
            if m.slender and m.m2_min > m.m2:
                row = {
                    component: m.design_moment * _sign(values[component]),
                    other: float(max(values[other], key=abs)),
                }
                out.extra.append((-pu, row["M3"], row["M2"]))
        return out

    def _sway_check(
        self, out: SlenderDemand, alternative: Alternative, member: RcMember, axis: str
    ) -> None:
        k = FrameSway.direction(member, axis)
        storey = self.sway._of_column[member.element.id]
        delta = self.sway.magnifier(alternative, storey, k)
        if delta > 1.0:
            out.checks.append(
                Check(
                    f"Storey sway {'XY'[k]}",
                    delta / slenderness.SWAY_LIMIT,
                    "6.6.4.6.2",
                    "δs / 1.5 (over it, run the cases with P-Delta)",
                )
            )

    def _second_order(
        self,
        demands: Any,
        alternative: Alternative,
        eid: int,
        component: str,
        m: slenderness.AxisMagnifier,
    ) -> float:
        raw = demands.first_order(alternative, eid)[component]
        first = max(float(np.abs(raw[[0, -1]]).max()), m.m2_min)
        return m.design_moment / first / slenderness.SECOND_ORDER_LIMIT if first > 0.0 else 0.0


def _sign(values: np.ndarray) -> float:
    return -1.0 if float(max(values, key=abs)) < 0.0 else 1.0


__all__ = ["ColumnRun", "ColumnSlenderness", "FrameSway", "SlenderDemand", "column_runs"]
