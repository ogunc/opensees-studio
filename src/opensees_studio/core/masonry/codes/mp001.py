"""Nicaragua: Norma Mínima de Diseño y Construcción de Mampostería, MP-001 (RNC, MTI).

The rules the confinement layout needs, as the norm writes them:

* 2.1: buildings of at most two storeys and 7.5 m; above that (up to four
  storeys and 16 m) the strength must be demonstrated to the authority. The
  free height of a confined or reinforced wall over its thickness is at most 25.
* 1.1 (Altura efectiva): a wall without bracing at its top has an effective
  height of twice its height.
* 8.6 (Ubicación de las columnas): confining columns at every free edge, at
  every intersection of walls and inside the panels at no more than 3.0 m
  centre to centre. 8.7 repeats the 3.0 m.
* 8.6 (Ubicación de las vigas): bond beams at every floor and at the roof,
  inside the panels at no more than 2.5 m centre to centre, and at the top of
  every element that rises above the ceiling of the last floor. 8.7 repeats
  the 2.5 m.
* 8.6 (Refuerzo en aberturas): confining beams and columns around the
  openings, of any size.
* 8.7: transverse walls at no more than 8.0 m; otherwise bracing at the top of
  the wall at no more than 6.0 m. Confining elements at least as wide and as
  deep as the wall is thick.

The loads, Q and the combinations are those of the RNC-07 (Chapter I). No Qt, no
OpenSees.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import ClassVar

from opensees_studio.core.masonry.codes.base import MasonryCode


class Mp001(MasonryCode):
    """MP-001, Nicaragua's minimum masonry code."""

    key: ClassVar[str] = "mp001"
    label: ClassVar[str] = "MP-001 (Nicaragua)"

    max_storeys: ClassVar[int | None] = 2
    max_height_m: ClassVar[float | None] = 7.5
    max_slenderness: ClassVar[float | None] = 25.0
    castillo_max_spacing_m: ClassVar[float] = 3.0
    dala_max_spacing_m: ClassVar[float | None] = 2.5
    transverse_wall_max_spacing_m: ClassVar[float | None] = 8.0
    top_bracing_max_spacing_m: ClassVar[float | None] = 6.0

    clauses: ClassVar[Mapping[str, str]] = {
        "scope": "2.1",
        "slenderness": "2.1, 1.1",
        "free_edge": "8.6 a)",
        "wall_end": "1.1 (mampostería confinada)",
        "intersection": "8.6 b)",
        "castillo_spacing": "8.6 c), 8.7",
        "opening": "8.6 (aberturas)",
        "floor_level": "8.6 a) (vigas)",
        "dala_spacing": "8.6 b) (vigas), 8.7",
        "transverse_walls": "8.7",
        "continuity": "1.1 (muro portante)",
    }


__all__ = ["Mp001"]
