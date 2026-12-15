"""The faces the viewport draws for the area and solid elements.

Every quad, triangle and shell is one face. A brick is its six faces, less
those it shares with another brick: only the outside of a block of solids is
drawn, so a mesh of soil reads as a block and a click lands on its skin. A
triangle repeats its last corner, so every face has four corners (the
picking of the canvas reads the faces four at a time).

No Qt, no VTK.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from typing import Any

from opensees_studio.core.geometry.elements import BRICK_FACES, BrickElement

Face = tuple[int, int, int, int]


def element_faces(elements: Iterable[Any]) -> list[tuple[int, Face]]:
    """``(element id, four node ids)`` of every face to draw, in element order."""
    items = list(elements)
    shared: Counter[frozenset[int]] = Counter()
    for element in items:
        if isinstance(element, BrickElement):
            for face in BRICK_FACES:
                shared[frozenset(element.nodes[i] for i in face)] += 1
    out: list[tuple[int, Face]] = []
    for element in items:
        nodes = tuple(element.nodes)
        if isinstance(element, BrickElement):
            for face in BRICK_FACES:
                corners = tuple(nodes[i] for i in face)
                if shared[frozenset(corners)] == 1:
                    out.append((element.id, (corners[0], corners[1], corners[2], corners[3])))
        elif len(nodes) == 3:
            out.append((element.id, (nodes[0], nodes[1], nodes[2], nodes[2])))
        elif len(nodes) >= 4:
            out.append((element.id, (nodes[0], nodes[1], nodes[2], nodes[3])))
    return out


__all__ = ["Face", "element_faces"]
