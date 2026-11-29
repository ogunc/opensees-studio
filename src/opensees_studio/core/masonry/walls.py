"""Masonry walls and their openings: the objects the masonry workflow starts from.

A :class:`MasonryWall` is a design object, not an element: a straight wall in
plan from ``start`` to ``end`` (global X, Y), standing on ``base`` (global Z,
the elevation axis) to ``base + height``, ``thickness`` thick. Its doors and
windows are :class:`Opening` rectangles in the wall's own coordinates: ``x``
along the wall from ``start``, ``sill`` up from ``base``.

Everything else of the workflow is derived from the walls, never edited by
hand: where the confining columns (castillos) and bond beams (dalas) go
(:mod:`.layout`), the piers between the openings, and later the analysis model,
its groups and section cuts. Moving a window regenerates all of it.

A wall is ``"confined"`` (confined masonry: reinforced concrete columns and
beams cast against the wall around every panel) or ``"reinforced"``
(reinforced masonry: bars in the cells and the joints, no confining elements).

Lengths are in the project's units. No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, model_validator

from opensees_studio.core._base import Entity, omit_when_default

WallKind = Literal["confined", "reinforced"]
OpeningKind = Literal["door", "window"]


class Opening(BaseModel):
    """A door or a window: a rectangle in the wall's own coordinates."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    kind: OpeningKind = "window"
    x: float = Field(
        ..., ge=0.0, description="Distance along the wall from its start to the opening."
    )
    width: PositiveFloat
    height: PositiveFloat
    sill: float = Field(
        default=0.0, ge=0.0, description="Height of the bottom over the wall's base."
    )
    name: str = ""

    serialize_without_defaults = omit_when_default("sill", "name")

    @model_validator(mode="after")
    def _door_on_the_floor(self) -> Opening:
        if self.kind == "door" and self.sill != 0.0:
            raise ValueError("A door starts at the wall's base (sill 0).")
        return self

    @property
    def end(self) -> float:
        """Distance along the wall to the opening's far edge."""
        return self.x + self.width

    @property
    def top(self) -> float:
        """Height of the opening's top over the wall's base."""
        return self.sill + self.height


class MasonryWall(Entity):
    """A straight masonry wall of one storey, with its openings."""

    start: tuple[float, float]
    """Plan position (global X, Y) of the wall's start, on its axis."""
    end: tuple[float, float]
    base: float = 0.0
    """Elevation (global Z) of the wall's bottom."""
    height: PositiveFloat
    thickness: PositiveFloat
    kind: WallKind = "confined"
    load_bearing: bool = True
    """False for a partition: it weighs but does not resist the lateral load."""
    top_braced: bool = True
    """False when nothing holds the top of the wall (a fence, a parapet): its
    effective height is twice its height."""
    openings: list[Opening] = Field(default_factory=list)

    serialize_without_defaults = omit_when_default(
        "base", "kind", "load_bearing", "top_braced", "openings"
    )

    @model_validator(mode="after")
    def _openings_fit(self) -> MasonryWall:
        length = self.length
        if length <= 0.0:
            raise ValueError("A wall needs two different end points.")
        tolerance = 1e-9 * max(length, self.height)
        previous_end = -math.inf
        for opening in sorted(self.openings, key=lambda o: o.x):
            if opening.end > length + tolerance:
                raise ValueError(f"Opening at x = {opening.x:g} runs past the end of the wall.")
            if opening.top > self.height + tolerance:
                raise ValueError(f"Opening at x = {opening.x:g} runs past the top of the wall.")
            if opening.x < previous_end - tolerance:
                raise ValueError(f"Openings overlap at x = {opening.x:g}.")
            previous_end = opening.end
        return self

    @property
    def length(self) -> float:
        """Length of the wall's axis in plan."""
        return math.hypot(self.end[0] - self.start[0], self.end[1] - self.start[1])

    @property
    def top(self) -> float:
        """Elevation of the wall's top."""
        return self.base + self.height

    @property
    def direction(self) -> tuple[float, float]:
        """Unit vector in plan from ``start`` to ``end``."""
        length = self.length
        return ((self.end[0] - self.start[0]) / length, (self.end[1] - self.start[1]) / length)

    def point_at(self, s: float) -> tuple[float, float]:
        """Plan position of the point ``s`` along the wall from its start."""
        ux, uy = self.direction
        return (self.start[0] + s * ux, self.start[1] + s * uy)

    def sorted_openings(self) -> list[Opening]:
        """The openings in order along the wall."""
        return sorted(self.openings, key=lambda o: o.x)


__all__ = ["MasonryWall", "Opening", "OpeningKind", "WallKind"]
