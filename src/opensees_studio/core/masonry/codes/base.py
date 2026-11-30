"""What a masonry code declares, so the workflow never branches on which code it is.

A :class:`MasonryCode` is a set of values and small decisions: the scope of the
code, the slenderness limit, the maximum spacing of the confining columns
(castillos) and bond beams (dalas), the spacing of transverse walls, and which
openings must be confined. :mod:`..layout` reads them and nothing else.

Every distance is in **metres**; the layout converts the project's lengths.
The strength equations of a code are added to the same class in a later phase:
a new code is a module of :mod:`.codes`, an entry in ``MASONRY_CODES`` and a
test against the code's own text.

No Qt, no OpenSees.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, ClassVar

if TYPE_CHECKING:
    from opensees_studio.core.masonry.walls import MasonryWall, Opening


class MasonryCodeError(ValueError):
    """A masonry code that is not registered, or values it does not define."""


class MasonryCode:
    """One masonry design code: the values the confinement layout and checks read."""

    key: ClassVar[str]
    label: ClassVar[str]

    max_storeys: ClassVar[int | None] = None
    """Most storeys the code covers; None = no limit."""
    max_height_m: ClassVar[float | None] = None
    """Tallest building (m) the code covers; None = no limit."""
    max_slenderness: ClassVar[float | None] = None
    """Largest effective height over thickness of a wall; None = no limit."""
    unbraced_top_height_factor: ClassVar[float] = 2.0
    """Effective height over height of a wall whose top is not braced."""

    castillo_max_spacing_m: ClassVar[float]
    """Largest centre-to-centre distance between confining columns along a wall."""
    dala_max_spacing_m: ClassVar[float | None] = None
    """Largest centre-to-centre distance between bond beams up a wall; None = only
    at the floors and the roof."""
    transverse_wall_max_spacing_m: ClassVar[float | None] = None
    """Largest distance between the transverse walls that brace a wall."""
    top_bracing_max_spacing_m: ClassVar[float | None] = None
    """Spacing of the bracing at the top of a wall that lacks transverse walls."""
    confine_window_sills: ClassVar[bool] = True
    """A bond beam under every confined window."""

    clauses: ClassVar[Mapping[str, str]] = {}
    """Clause of the code behind each rule, by rule key (see :mod:`..layout`)."""

    def confines(self, wall: MasonryWall, opening: Opening) -> bool:
        """Whether ``opening`` needs confining columns and beams around it."""
        return True

    def clause(self, rule: str) -> str:
        """The clause of the code that asks for ``rule``, or ``""``."""
        return self.clauses.get(rule, "")


__all__ = ["MasonryCode", "MasonryCodeError"]
