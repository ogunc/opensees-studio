"""The maintenance vehicle of a pedestrian bridge placed across its deck.

AASHTO Guide Specifications for the Design of Pedestrian Bridges, Art. 3.2:
where vehicles are not kept off by permanent physical means, **a single**
H5 or H10 truck (Table 3.2-1, Fig. 3.2-1: axles 0.2 W and 0.8 W 14 ft apart,
wheels 6 ft apart) is placed to produce the maximum load effects, for the
Strength I load combination only, never together with the pedestrian load,
and with no dynamic load allowance.

:class:`MaintenanceDeck` does for that truck what :class:`core.bridges.lanes.DeckLanes`
does for HL-93: the stringer lines' influence lines are shared between two
wheel lines by the lever rule (:func:`core.bridges.lanes.lever_weights`),
and the truck is moved along the bridge both ways and across the clear deck.
The Guide gives no least distance from a wheel to the edge of the deck, so a
wheel may stand anywhere on it, edge included. The lever weights are linear in
the truck's position across between the points where a wheel stands over a
stringer line or at an edge, so those are the positions tried. Every axle
counts with its sign: the Guide does not drop the axles that relieve an
effect, as the HL-93 rule of AASHTO LRFD 3.6.1.3.1 does. No multiple presence
factor: the Guide asks for one truck and names none.

Pure: no Qt, no OpenSees.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from opensees_studio.core.bridges import aashto_lrfd as lrfd
from opensees_studio.core.bridges import pedestrian as ped
from opensees_studio.core.bridges.lanes import lever_weights, place_vehicle


@dataclass(frozen=True)
class VehicleEnvelope:
    """Extremes of one response under the maintenance vehicle (N per unit of the lines)."""

    maximum: float
    minimum: float
    wheel_at_maximum: float
    """Position across (``y``) of the left wheel line when the maximum occurs."""
    wheel_at_minimum: float


class MaintenanceDeck:
    """The truck ``vehicle`` on a clear deck from ``left`` to ``right`` over stringer lines at ``offsets``.

    ``distances`` are the stops of the stringer lines' influence lines (all
    the same). Lengths in metres, forces in newtons per unit of the lines.
    """

    def __init__(
        self,
        offsets: Sequence[float],
        left: float,
        right: float,
        distances: Sequence[float] | np.ndarray,
        vehicle: ped.MaintenanceVehicle,
    ) -> None:
        o = np.asarray(offsets, dtype=float)
        if o.size < 1 or np.any(np.diff(o) <= 0.0):
            raise lrfd.AashtoError("the stringer lines must be in order across the deck")
        d = np.asarray(distances, dtype=float)
        if d.size < 2 or np.any(np.diff(d) <= 0.0):
            raise lrfd.AashtoError("an influence line needs two or more stops, in order")
        gauge = vehicle.wheel_spacing
        last = float(right) - gauge
        if last < float(left) - 1e-9:
            raise lrfd.AashtoError("the deck is narrower than the vehicle's wheels (6 ft)")
        candidates = np.concatenate([[left, last], o, o - gauge])
        keep = (candidates >= left - 1e-9) & (candidates <= last + 1e-9)
        self.positions = np.unique(np.round(np.clip(candidates[keep], left, last), 12))
        self.vehicle = vehicle
        self.distances = d
        self.offsets = o
        self._wheels = np.array(
            [
                (lever_weights(o, float(y)) + lever_weights(o, float(y) + gauge)) / 2.0
                for y in self.positions
            ]
        )
        self._placement = place_vehicle(d, vehicle.name, 1.0, vehicle.axles)

    def envelope(self, stringer_lines: np.ndarray) -> VehicleEnvelope:
        """The worst place for a response whose line under stringer line ``j`` is row ``j``."""
        lines = np.asarray(stringer_lines, dtype=float)
        if lines.shape != (self.offsets.size, self.distances.size):
            raise lrfd.AashtoError("one influence line per stringer line, one value per stop")
        v = self._wheels @ lines  # (positions across, stops)
        p = self._placement
        eta = (1.0 - p.t) * v[:, p.index] + p.t * v[:, p.index + 1]
        totals = (eta * p.inside) @ p.loads  # (positions across, positions along)
        high = totals.max(axis=1)
        low = totals.min(axis=1)
        k_high, k_low = int(np.argmax(high)), int(np.argmin(low))
        return VehicleEnvelope(
            maximum=max(float(high[k_high]), 0.0),
            minimum=min(float(low[k_low]), 0.0),
            wheel_at_maximum=float(self.positions[k_high]),
            wheel_at_minimum=float(self.positions[k_low]),
        )


__all__ = ["MaintenanceDeck", "VehicleEnvelope"]
