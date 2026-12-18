"""Support reactions, read out of a results object.

The runner stores ``node_reaction`` as ``{node id: array}``. The array is the
node's reaction in the project's DOF order, either one vector for the whole case
or one row per step. This module turns that into the rows the table shows and
the vectors the viewport draws, and it is pure so both are tested without Qt.

2D models keep their DOFs in the global X-Z plane: storage is ``(Ux, Uz, Ry)``,
so a three-wide array maps to ``Fx``, ``Fz`` and ``Mz`` of a 3D-shaped result.
A six-wide array is already ``(Fx, Fy, Fz, Mx, My, Mz)``.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass

import numpy as np

from opensees_studio.core.loads import ImposedSupportMotionPattern
from opensees_studio.core.plane import dof_indices
from opensees_studio.core.project import Project
from opensees_studio.core.support_springs import SpringError, nodal_springs


@dataclass(frozen=True)
class ReactionRow:
    """One restrained node: what the support takes, in global components."""

    node_id: int
    forces: tuple[float, float, float]
    moments: tuple[float, float, float]
    bound: str = ""
    """``"Max"`` or ``"Min"`` for a row of an envelope, empty otherwise."""
    governing: tuple[str, ...] = ()
    """An envelope's: the case or combination that gives Fx, Fy, Fz, Mx, My and Mz."""

    @property
    def magnitude(self) -> float:
        """Length of the force vector, in project force units."""
        return float(np.linalg.norm(self.forces))

    @property
    def moment_magnitude(self) -> float:
        """Length of the moment vector, in project moment units."""
        return float(np.linalg.norm(self.moments))


def support_node_ids(project: Project) -> set[int]:
    """The joints that are supports, the only ones a reaction is listed for.

    A support holds a joint against the ground: a restraint, a support spring of
    the joint or one gathered from a line, edge or area spring, or an imposed
    displacement or support motion. A joint tied to other joints by a rigid
    diaphragm, an ``equalDOF`` or a rigid link is not one: OpenSees reports the
    force that crosses the tie at such a joint as if it were a reaction, and those
    forces cancel inside the structure instead of reaching the ground.
    """
    held = {node.id for node in project.nodes if node.is_restrained}
    held.update(node.id for node in project.nodes if any(k > 0 for k in node.spring))
    with contextlib.suppress(SpringError):  # a spring on a missing element: Check Model says so
        held.update(spring.node_id for spring in nodal_springs(project))
    for pattern in project.load_patterns:
        held.update(d.node_id for d in getattr(pattern, "imposed_displacements", ()) or ())
        if isinstance(pattern, ImposedSupportMotionPattern):
            held.update(pattern.node_ids)
    return held


def supports_only(project: Project | None, reactions: object) -> dict[int, object]:
    """``reactions`` (node id → values) cut to the supports of ``project``.

    Without a project every entry is kept, as there is nothing to tell a support by.
    """
    if not isinstance(reactions, dict):
        return {}
    if project is None:
        return dict(reactions)
    held = support_node_ids(project)
    return {nid: values for nid, values in reactions.items() if nid in held}


def _slots(project: Project, size: int) -> tuple[int, ...] | None:
    """Global slot (Fx, Fy, Fz, Mx, My, Mz) of each stored reaction component.

    A result keeps OpenSees' DOF order (``core.plane.dof_indices``): a 2D truss
    ``(Fx, Fz)``, a 2D frame ``(Fx, Fz, My)``, a 3D truss ``(Fx, Fy, Fz)``, a 3D
    frame all six. A row of another length is unusable.
    """
    try:
        slots = dof_indices(project.ndm, project.ndf)
    except ValueError:
        return None
    if size == len(slots):
        return slots
    if size == 6:
        return (0, 1, 2, 3, 4, 5)
    return None


def _split(
    project: Project, values: object
) -> tuple[tuple[float, float, float], tuple[float, float, float]] | None:
    """``(forces, moments)`` in global components from a reaction array, or None if it
    is unusable."""
    array = np.asarray(values, dtype=float)
    if array.ndim > 1:
        # One row per step: the table and the drawing show the final state.
        array = array[-1]
    flat = array.ravel()
    slots = _slots(project, flat.size)
    if slots is None:
        return None
    full = [0.0] * 6
    for slot, value in zip(slots, flat, strict=True):
        full[slot] = float(value)
    return (full[0], full[1], full[2]), (full[3], full[4], full[5])


def _split_names(project: Project, names: list[str]) -> tuple[str, ...]:
    """Governing names in the same order :func:`_split` puts the values."""
    slots = _slots(project, len(names))
    if slots is None:
        return ()
    full = [""] * 6
    for slot, name in zip(slots, names, strict=True):
        full[slot] = name
    return tuple(full)


def reaction_rows(
    project: Project,
    reactions: object,
    *,
    bound: str = "",
    governing: dict[int, list[str]] | None = None,
) -> list[ReactionRow]:
    """Every support that carries a reaction, in project order.

    ``reactions`` is the results object's ``node_reaction`` mapping. Only the
    joints of :func:`support_node_ids` have a row: a free joint, or one held by a
    constraint only, is not a support even when the run stored a value for it, and
    a support with no entry is skipped rather than shown as a row of zeros. The
    final step is the one read when the array carries a time axis. ``bound`` and
    ``governing`` (node id → name per stored component) label the rows of one
    bound of an envelope.
    """
    if not isinstance(reactions, dict):
        return []
    held = support_node_ids(project)
    rows: list[ReactionRow] = []
    for node in project.nodes:
        values = reactions.get(node.id) if node.id in held else None
        if values is None:
            continue
        split = _split(project, values)
        if split is None:
            continue
        names = _split_names(project, list((governing or {}).get(node.id, [])))
        rows.append(
            ReactionRow(
                node_id=node.id,
                forces=split[0],
                moments=split[1],
                bound=bound,
                governing=names,
            )
        )
    return rows


def envelope_reaction_rows(
    project: Project,
    upper: object,
    lower: object,
    governing_max: dict[int, list[str]] | None = None,
    governing_min: dict[int, list[str]] | None = None,
) -> list[ReactionRow]:
    """Two rows per node of an envelope, ``Max`` then ``Min``, with what governs each value."""
    highs = {
        r.node_id: r for r in reaction_rows(project, upper, bound="Max", governing=governing_max)
    }
    lows = {
        r.node_id: r for r in reaction_rows(project, lower, bound="Min", governing=governing_min)
    }
    rows: list[ReactionRow] = []
    for node in project.nodes:
        for row in (highs.get(node.id), lows.get(node.id)):
            if row is not None:
                rows.append(row)
    return rows


def largest_force(rows: list[ReactionRow]) -> float:
    """Biggest force magnitude, the number an arrow scale is built from."""
    return max((row.magnitude for row in rows), default=0.0)


def largest_moment(rows: list[ReactionRow]) -> float:
    """Biggest moment magnitude, the number an arc scale is built from."""
    return max((row.moment_magnitude for row in rows), default=0.0)
