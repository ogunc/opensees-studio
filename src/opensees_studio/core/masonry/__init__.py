"""Confined and reinforced masonry: walls, their openings, and the code rules.

* :mod:`.walls` — :class:`MasonryWall` and :class:`Opening`, the design objects
  (``Project.masonry_walls``).
* :mod:`.codes` — ``MASONRY_CODES``, one :class:`MasonryCode` per code (MP-001
  of Nicaragua so far).
* :mod:`.layout` — :func:`plan_confinement`: where the confining columns
  (castillos) and bond beams (dalas) go and why, the piers between openings,
  and the warnings of the code.

No Qt, no OpenSees. See ``docs/adr/ADR-0006-masonry.md``.
"""

from __future__ import annotations

from opensees_studio.core.masonry.codes import (
    MASONRY_CODES,
    MasonryCode,
    MasonryCodeError,
    masonry_code,
)
from opensees_studio.core.masonry.layout import (
    Castillo,
    ConfinementLayout,
    Dala,
    LayoutWarning,
    Pier,
    plan_confinement,
    project_confinement,
)
from opensees_studio.core.masonry.walls import MasonryWall, Opening

__all__ = [
    "MASONRY_CODES",
    "Castillo",
    "ConfinementLayout",
    "Dala",
    "LayoutWarning",
    "MasonryCode",
    "MasonryCodeError",
    "MasonryWall",
    "Opening",
    "Pier",
    "masonry_code",
    "plan_confinement",
    "project_confinement",
]
