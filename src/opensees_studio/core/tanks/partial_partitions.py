"""Partition walls of a rectangular concrete tank that do not run the whole way across.

A partial partition (a baffle, a flow-guiding wall) stands on the plane
``x = position`` (``axis "x"``, parallel to Y) or ``y = position`` (``axis
"y"``, parallel to X), from ``start`` to ``end`` along that plane, the full
height of the walls. It is the same shells as a full partition (group
"partitions", same section) on the joints of the walls, the slabs and the roof
it meets.

It does not divide the tank: the liquid passes round it, so both of its faces
see the same level and the hydrostatic pressures on them cancel; it takes no
liquid load. The cells (one liquid each, filled one by one) are still those of
the full-length partitions. With the earthquake it takes its own inertia
(``Ci I ε / Ri`` times its weight), not the hydrodynamic pressure of a cell's
end wall.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from opensees_studio.core.tanks.concrete import ConcreteTankSpec

_TOL = 1e-9


@dataclass(frozen=True)
class PartialPartition:
    """One partial partition: on the plane ``axis = position``, from ``start`` to ``end``."""

    axis: str
    """``"x"``: on a plane x = position (parallel to Y); ``"y"``: y = position."""
    position: float
    start: float
    end: float

    @property
    def length(self) -> float:
        return self.end - self.start


def parse_partial_partitions(text: str) -> tuple[PartialPartition, ...]:
    """``"x=4: 0-5; y=3,5: 2-8"``: entries separated by ``;``, each the plane, a
    colon and the range along it; a comma is the decimal point."""
    from opensees_studio.core.tanks.concrete import ConcreteTankError

    out = []
    for entry in text.split(";"):
        entry = entry.strip()
        if not entry:
            continue
        try:
            plane, span = entry.split(":")
            axis, position = plane.split("=")
            start, end = span.split("-")
            axis = axis.strip().lower()
            if axis not in ("x", "y"):
                raise ValueError(axis)
            numbers = [float(v.strip().replace(",", ".")) for v in (position, start, end)]
        except ValueError:
            raise ConcreteTankError(
                f"'{entry}' is not a partial partition: write it as x=4: 0-5 (the plane, "
                "then from where to where along it)."
            ) from None
        out.append(PartialPartition(axis, *numbers))
    return tuple(out)


def check_partial_partitions(spec: ConcreteTankSpec) -> str | None:
    """Why the partial partitions cannot be built, or None."""
    seen: dict[tuple[str, float], list[tuple[float, float]]] = {}
    for p in spec.partial_partitions:
        if p.axis not in ("x", "y"):
            return "A partial partition stands on a plane x = … or y = …."
        across, along = (spec.length, spec.width) if p.axis == "x" else (spec.width, spec.length)
        walls = spec.wall_lines_x() if p.axis == "x" else spec.wall_lines_y()
        if not _TOL < p.position < across - _TOL:
            return "A partial partition must stand inside the tank."
        if not (-_TOL <= p.start < p.end - _TOL and p.end <= along + _TOL):
            return (
                "A partial partition runs from a smaller to a larger coordinate, inside the tank."
            )
        if any(abs(p.position - w) < _TOL for w in walls):
            return "A partial partition cannot stand on a full-length partition."
        key = (p.axis, round(p.position, 9))
        for a, b in seen.get(key, []):
            if p.start < b - _TOL and a < p.end - _TOL:
                return "Two partial partitions overlap."
        seen.setdefault(key, []).append((p.start, p.end))
    return None


def partial_lines(spec: ConcreteTankSpec, axis: str) -> list[float]:
    """Mesh lines the partial partitions need along ``axis`` (``"x"`` or ``"y"``)."""
    out: list[float] = []
    for p in spec.partial_partitions:
        if p.axis == axis:
            out.append(p.position)
        else:
            out += [p.start, p.end]
    return out


def partial_area(spec: ConcreteTankSpec) -> float:
    """Area of all the partial partitions, project units²."""
    return sum(p.length for p in spec.partial_partitions) * spec.wall_height


__all__ = [
    "PartialPartition",
    "check_partial_partitions",
    "parse_partial_partitions",
    "partial_area",
    "partial_lines",
]
