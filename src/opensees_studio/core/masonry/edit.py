"""Move, replicate and delete masonry walls: what Masonry → Move/Replicate/Delete Walls do.

Each function takes the project's walls and the ids chosen, and returns the
whole new list for one ``SetMasonryWallsCommand``; nothing is changed in place.
A wall moves with its openings and its hand-placed columns, which are in its
own coordinates; the confinement follows from :mod:`.layout`.

Lengths are the project's. No Qt, no OpenSees.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence

from opensees_studio.core.masonry.walls import MasonryWall

Offset = tuple[float, float, float]


def _moved(wall: MasonryWall, offset: Offset, **changes: object) -> MasonryWall:
    dx, dy, dz = offset
    return wall.model_copy(
        update={
            "start": (wall.start[0] + dx, wall.start[1] + dy),
            "end": (wall.end[0] + dx, wall.end[1] + dy),
            "base": wall.base + dz,
            **changes,
        },
        deep=True,
    )


def move_walls(
    walls: Sequence[MasonryWall], ids: Collection[int], offset: Offset
) -> list[MasonryWall]:
    """``walls`` with the ones in ``ids`` moved by ``offset`` (dX, dY, dZ)."""
    return [_moved(w, offset) if w.id in ids else w for w in walls]


def replicate_walls(
    walls: Sequence[MasonryWall], ids: Collection[int], offset: Offset, copies: int
) -> list[MasonryWall]:
    """``walls`` plus ``copies`` copies of the ones in ``ids``, each ``offset`` from the last.

    A copy takes the next free id; a wall named after its id ("Wall 3") is
    renamed after the copy's, any other name is kept.
    """
    if copies < 1:
        raise ValueError("Replicate needs at least one copy.")
    result = list(walls)
    next_id = max((w.id for w in walls), default=0) + 1
    chosen = [w for w in walls if w.id in ids]
    for n in range(1, copies + 1):
        step = (offset[0] * n, offset[1] * n, offset[2] * n)
        for wall in chosen:
            name = f"Wall {next_id}" if (wall.name or "") in ("", f"Wall {wall.id}") else wall.name
            result.append(_moved(wall, step, id=next_id, name=name))
            next_id += 1
    return result


def delete_walls(walls: Sequence[MasonryWall], ids: Collection[int]) -> list[MasonryWall]:
    """``walls`` without the ones in ``ids``."""
    return [w for w in walls if w.id not in ids]


__all__ = ["delete_walls", "move_walls", "replicate_walls"]
