"""Design → Bridge Live Load (AASHTO LRFD): HL-93 lanes on a deck, with DC and DW.

The Truss Bridge wizard writes one influence-line case per stringer line (a
unit load walking along that line of the deck). With those lines run, the
axial force of every member under a load anywhere on the deck follows by the
lever rule (:mod:`core.bridges.lanes`), and the design lanes of AASHTO LRFD
are placed across the roadway where they are worst. That HL-93 envelope (IM
and ``m`` included) is added to the static DC and DW cases:

* Strength I: ``γp DC + γp DW + 1.75 (LL + IM)``, ``γp`` 1.25 / 0.90 for DC
  and 1.50 / 0.65 for DW (Tables 3.4.1-1 and -2), each taken where it is worst;
* Service I: ``DC + DW + 1.00 (LL + IM)``.

With ``vehicle`` (``"H5"`` or ``"H10"``) the live load is instead the single
maintenance truck of the AASHTO pedestrian bridge Guide, Art. 3.2
(:mod:`core.bridges.maintenance`): no IM, no ``m``, in Strength I only, so
Service I is DC and DW alone (the pedestrian load is a static case of its own,
never added to the truck).

The force is the axial force at end i, tension positive. The deck is taken to
run along X: a stringer line is where it sits in Y. No Qt, no OpenSees.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.analysis import InfluenceLineCase
from opensees_studio.core.bridges import aashto_lrfd as lrfd
from opensees_studio.core.bridges import pedestrian as ped
from opensees_studio.core.bridges.lanes import DeckLanes
from opensees_studio.core.bridges.maintenance import MaintenanceDeck
from opensees_studio.core.units import metres_per_unit, newtons_per_unit
from opensees_studio.services.results import InfluenceLineResults

#: Load factors of Strength I and Service I (Table 3.4.1-1) and γp (Table 3.4.1-2).
STRENGTH_LL = lrfd.limit_state("Strength I").ll or 1.75
SERVICE_LL = lrfd.limit_state("Service I").ll or 1.0
DC_FACTORS = lrfd.PERMANENT_FACTORS["DC"]
DW_FACTORS = lrfd.PERMANENT_FACTORS["DW"]


class BridgeLiveLoadError(ValueError):
    """The model or its results cannot give the lanes their lines."""


@dataclass(frozen=True)
class MemberLiveLoad:
    """One member's axial force (tension positive, the project's force units)."""

    element_id: int
    group: str
    ll_max: float
    ll_min: float
    lanes_max: int
    lanes_min: int
    vehicle_max: str
    vehicle_min: str
    dc: float
    dw: float
    in_service: bool = True
    """The live load enters Service I (not the maintenance vehicle)."""

    @staticmethod
    def _permanent(value: float, factors: tuple[float, float], larger: bool) -> float:
        high, low = factors
        if larger:
            return value * (high if value > 0.0 else low)
        return value * (low if value > 0.0 else high)

    @property
    def strength_max(self) -> float:
        return (
            self._permanent(self.dc, DC_FACTORS, True)
            + self._permanent(self.dw, DW_FACTORS, True)
            + STRENGTH_LL * self.ll_max
        )

    @property
    def strength_min(self) -> float:
        return (
            self._permanent(self.dc, DC_FACTORS, False)
            + self._permanent(self.dw, DW_FACTORS, False)
            + STRENGTH_LL * self.ll_min
        )

    @property
    def service_max(self) -> float:
        return self.dc + self.dw + (SERVICE_LL * self.ll_max if self.in_service else 0.0)

    @property
    def service_min(self) -> float:
        return self.dc + self.dw + (SERVICE_LL * self.ll_min if self.in_service else 0.0)


@dataclass
class BridgeLiveLoadReport:
    members: list[MemberLiveLoad] = field(default_factory=list)
    lanes: int = 0
    lane_width: float = 0.0
    """Project length units."""
    roadway: tuple[float, float] = (0.0, 0.0)
    offsets: list[float] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    vehicle: str = ""
    """H5 or H10 when the live load is the maintenance vehicle; empty for HL-93."""


def stringer_cases(project: Any) -> list[tuple[float, InfluenceLineCase]]:
    """``(y, case)`` of every influence-line case whose path runs along X at one ``y``, in order of ``y``."""
    nodes = {n.id: n.coords for n in project.nodes}
    elements = {e.id: e for e in project.elements}
    out: list[tuple[float, InfluenceLineCase]] = []
    for case in project.analyses:
        if not isinstance(case, InfluenceLineCase) or case.direction != "Z":
            continue
        ys = [nodes[n][1] for eid in case.path if eid in elements for n in elements[eid].nodes]
        if not ys or max(ys) - min(ys) > 1e-6 * max(1.0, abs(max(ys))):
            continue
        out.append((float(np.mean(ys)), case))
    out.sort(key=lambda pair: pair[0])
    return out


def roadway_edges(offsets: Sequence[float]) -> tuple[float, float]:
    """The roadway the wizard spaces its stringers over: half a spacing past the outer ones."""
    if len(offsets) < 2:
        raise BridgeLiveLoadError("Give the roadway's edges: one stringer line does not set them.")
    half = (offsets[-1] - offsets[0]) / (len(offsets) - 1) / 2.0
    return offsets[0] - half, offsets[-1] + half


def _axial(forces: np.ndarray) -> np.ndarray:
    """Axial force at end i, tension positive, every row."""
    arr = np.asarray(forces, dtype=float)
    return -(arr[:, 0] if arr.ndim > 1 else arr[:1])


def _member_groups(project: Any) -> dict[int, str]:
    out: dict[int, str] = {}
    for group in project.groups:
        for element_id in group.element_ids:
            out.setdefault(element_id, group.name)
    return out


def bridge_live_load(
    project: Any,
    results: Mapping[int, Any],
    *,
    dc_case: int | None,
    dw_case: int | None,
    im: float = 0.33,
    negative_moment: bool = False,
    roadway: tuple[float, float] | None = None,
    vehicle: str | None = None,
) -> BridgeLiveLoadReport:
    """The HL-93 lanes (or the maintenance ``vehicle``), DC and DW of every member with an end force in the lines.

    ``results`` maps case ids to results (the influence lines and the static
    cases). ``roadway`` is ``(left, right)`` in Y, in the project's length
    units; by default :func:`roadway_edges`. ``vehicle`` is ``"H5"`` or
    ``"H10"`` for the maintenance truck of a pedestrian bridge (``im`` and
    ``negative_moment`` are then not used).

    Raises:
        BridgeLiveLoadError: no stringer line has run, their stops differ, or
            the roadway holds no design lane.
    """
    lines = [
        (y, results[case.id])
        for y, case in stringer_cases(project)
        if isinstance(results.get(case.id), InfluenceLineResults)
    ]
    if not lines:
        raise BridgeLiveLoadError(
            "No influence line of a stringer line has run: run the 'Influence stringer' cases."
        )
    offsets = [y for y, _ in lines]
    if len(set(np.round(offsets, 9))) != len(offsets):
        raise BridgeLiveLoadError("Two influence lines run along the same line of the deck.")
    distances = np.asarray(lines[0][1].distances, dtype=float)
    for _, res in lines[1:]:
        other = np.asarray(res.distances, dtype=float)
        if other.shape != distances.shape or not np.allclose(other, distances, atol=1e-9):
            raise BridgeLiveLoadError(
                "The stringer lines' influence cases must have the same stops (span and stations)."
            )
    left, right = roadway if roadway is not None else roadway_edges(offsets)
    metres = metres_per_unit(project.meta.units)
    newtons = newtons_per_unit(project.meta.units)
    deck: DeckLanes | None = None
    truck: MaintenanceDeck | None = None
    try:
        if vehicle:
            truck = MaintenanceDeck(
                [y * metres for y in offsets],
                left * metres,
                right * metres,
                distances * metres,
                ped.vehicle_named(vehicle),
            )
        else:
            deck = DeckLanes(
                [y * metres for y in offsets],
                left * metres,
                right * metres,
                distances * metres,
                im=im,
                negative_moment=negative_moment,
            )
    except (lrfd.AashtoError, KeyError) as exc:
        raise BridgeLiveLoadError(str(exc.args[0] if exc.args else exc)) from exc

    statics = {}
    for name, case_id in (("DC", dc_case), ("DW", dw_case)):
        res = results.get(case_id) if case_id is not None else None
        statics[name] = getattr(res, "element_forces", {}) if res is not None else {}
    groups = _member_groups(project)
    report = BridgeLiveLoadReport(
        lanes=deck.lanes if deck is not None else 1,
        lane_width=deck.lane_width / metres if deck is not None else 0.0,
        roadway=(left, right),
        offsets=offsets,
        vehicle=vehicle or "",
    )
    common = set(lines[0][1].element_forces)
    for _, res in lines[1:]:
        common &= set(res.element_forces)
    for element_id in sorted(common):
        rows = np.array(
            [_axial(res.element_forces[element_id]) / abs(res.load) for _, res in lines]
        )
        dc = statics["DC"].get(element_id)
        dw = statics["DW"].get(element_id)
        dc_force = float(_axial(dc)[-1]) if dc is not None else 0.0
        dw_force = float(_axial(dw)[-1]) if dw is not None else 0.0
        if truck is not None:
            found = truck.envelope(rows)
            report.members.append(
                MemberLiveLoad(
                    element_id=element_id,
                    group=groups.get(element_id, ""),
                    ll_max=found.maximum / newtons,
                    ll_min=found.minimum / newtons,
                    lanes_max=1 if found.maximum > 0.0 else 0,
                    lanes_min=1 if found.minimum < 0.0 else 0,
                    vehicle_max=truck.vehicle.name,
                    vehicle_min=truck.vehicle.name,
                    in_service=False,
                    dc=dc_force,
                    dw=dw_force,
                )
            )
            continue
        assert deck is not None
        env = deck.envelope(rows)
        report.members.append(
            MemberLiveLoad(
                element_id=element_id,
                group=groups.get(element_id, ""),
                ll_max=env.maximum / newtons,
                ll_min=env.minimum / newtons,
                lanes_max=len(env.lanes_at_maximum),
                lanes_min=len(env.lanes_at_minimum),
                vehicle_max=env.vehicle_at_maximum,
                vehicle_min=env.vehicle_at_minimum,
                dc=dc_force,
                dw=dw_force,
            )
        )
    if truck is not None:
        report.notes.append(
            "Maintenance vehicle (pedestrian Guide Art. 3.2): one truck, no IM, no m; "
            "Strength I only, never with the pedestrian load, so Service I is DC + DW."
        )
    if dc_case is None or not statics["DC"]:
        report.notes.append("No DC results: the DC column is zero. Run the dead load case.")
    if dw_case is None or not statics["DW"]:
        report.notes.append("No DW results: the DW column is zero. Run the DW case.")
    return report


def default_cases(project: Any) -> tuple[int | None, int | None]:
    """The DC and DW static cases the wizard writes: ``DEAD`` and ``DW`` by name."""
    by_name = {c.name: c.id for c in project.analyses if not isinstance(c, InfluenceLineCase)}
    return by_name.get("DEAD"), by_name.get("DW")
