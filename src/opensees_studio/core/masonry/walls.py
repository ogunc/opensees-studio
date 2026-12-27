"""Masonry walls and their openings: the objects the masonry workflow starts from.

A :class:`MasonryWall` is a design object, not an element: a straight wall in
plan from ``start`` to ``end`` (global X, Y), standing on ``base`` (global Z,
the elevation axis) to ``base + height``, ``thickness`` thick. A wall whose top
slopes (the gable under a pitched roof) has ``height`` at its start and
``height_end`` at its end, and its top runs straight between them
(:meth:`MasonryWall.height_at`). Its doors and
windows are :class:`Opening` rectangles in the wall's own coordinates: ``x``
along the wall from ``start``, ``sill`` up from ``base``.

Everything else of the workflow is derived from the walls: where the confining
columns (castillos) and bond beams (dalas) go (:mod:`.layout`), the piers
between the openings, and later the analysis model, its groups and section
cuts. Moving a window regenerates all of it. The one thing the engineer adds by
hand is :attr:`MasonryWall.extra_castillos`: columns the code does not ask for
(under a beam, at a change of load), which the spacing rule then counts.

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

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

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
    """Height of the wall at its start (everywhere, when its top is level)."""
    height_end: PositiveFloat | None = None
    """Height at its end when the top slopes; None for a level top."""
    thickness: PositiveFloat
    kind: WallKind = "confined"
    load_bearing: bool = True
    """False for a partition: it weighs but does not resist the lateral load."""
    top_braced: bool = True
    """False when nothing holds the top of the wall (a fence, a parapet): its
    effective height is twice its height."""
    openings: list[Opening] = Field(default_factory=list)
    extra_castillos: list[float] = Field(default_factory=list)
    """Positions along the wall (from ``start``) of columns added by hand."""

    serialize_without_defaults = omit_when_default(
        "base",
        "height_end",
        "kind",
        "load_bearing",
        "top_braced",
        "openings",
        "extra_castillos",
    )

    @model_validator(mode="after")
    def _openings_fit(self) -> MasonryWall:
        length = self.length
        if length <= 0.0:
            raise ValueError("A wall needs two different end points.")
        tolerance = 1e-9 * max(length, self.max_height)
        previous_end = -math.inf
        for opening in sorted(self.openings, key=lambda o: o.x):
            if opening.end > length + tolerance:
                raise ValueError(f"Opening at x = {opening.x:g} runs past the end of the wall.")
            under = min(self.height_at(opening.x), self.height_at(min(opening.end, length)))
            if opening.top > under + tolerance:
                raise ValueError(f"Opening at x = {opening.x:g} runs past the top of the wall.")
            if opening.x < previous_end - tolerance:
                raise ValueError(f"Openings overlap at x = {opening.x:g}.")
            previous_end = opening.end
        for s in self.extra_castillos:
            if not -tolerance <= s <= length + tolerance:
                raise ValueError(f"Column at {s:g} is outside the wall (length {length:g}).")
        return self

    @property
    def length(self) -> float:
        """Length of the wall's axis in plan."""
        return math.hypot(self.end[0] - self.start[0], self.end[1] - self.start[1])

    @property
    def sloped(self) -> bool:
        """True when the top of the wall is not level."""
        return self.height_end is not None and self.height_end != self.height

    @property
    def max_height(self) -> float:
        """Height of the highest point of the top."""
        return max(self.height, self.height_end or self.height)

    @property
    def min_height(self) -> float:
        """Height of the lowest point of the top."""
        return min(self.height, self.height_end or self.height)

    def height_at(self, s: float) -> float:
        """Height of the top over the base, ``s`` along the wall from its start."""
        if self.height_end is None:
            return self.height
        t = min(max(s / self.length, 0.0), 1.0)
        return self.height + (self.height_end - self.height) * t

    def top_at(self, s: float) -> float:
        """Elevation (global Z) of the top, ``s`` along the wall from its start."""
        return self.base + self.height_at(s)

    @property
    def top(self) -> float:
        """Elevation of the wall's highest point."""
        return self.base + self.max_height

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
