"""Support reactions: a joint's own and what reaches it through its hidden nodes.

A released member end hangs off a hidden node tied to the joint by ``equalDOF``
(or ``rigidLink``), and a support spring off a grounded one; OpenSees reports
the force that crosses such a tie at the hidden node, not at the joint. Each
hidden node's reaction is added back here, moved to the joint (plus the moment
of its force about the joint for a face node). A static case reads the
reactions step by step (``OpenSeesRunner._node_reactions``); a transient case
records them (:func:`record_reactions`) and puts them together when the run
ends (:func:`write_reactions`).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from opensees_studio.core import ImposedSupportMotionPattern, Project
from opensees_studio.core.plane import to_solver_coords

#: What a transient case records at its supports: the static reaction plus the
#: damping and inertia forces of the members (and of the joint's own mass) there.
TRANSIENT_REACTION = "reactionIncInertia"


def joint_reaction(
    project: Project,
    attached: Mapping[int, Sequence[Any]],
    node_id: int,
    own: np.ndarray,
    extras: Sequence[np.ndarray],
) -> np.ndarray:
    """A joint's reaction from its own (``own``) and its hidden nodes' (``extras``).

    ``extras`` follow the order of ``attached[node_id]`` (``FramePlan.attached``).
    The last axis is the DOF; a 2D array holds one row per step.
    """
    total = np.array(own, dtype=float)
    hidden = attached.get(node_id, ())
    if not hidden:
        return total
    ndm = project.ndm
    ndf = total.shape[-1]
    joint = np.asarray(to_solver_coords(project.node(node_id).coords, ndm), dtype=float)
    for extra, r in zip(hidden, extras, strict=True):
        arm = np.asarray(extra.coords, dtype=float) - joint
        total[..., :ndm] += r[..., :ndm]
        if ndm == 2 and ndf == 3:
            total[..., 2] += r[..., 2] + arm[0] * r[..., 1] - arm[1] * r[..., 0]
        elif ndm == 3 and ndf == 6:
            total[..., 3:6] += r[..., 3:6] + np.cross(arm, r[..., :3])
    return total


def node_reactions(
    ops: Any, project: Project, attached: Mapping[int, Sequence[Any]], node_id: int, ndf: int
) -> list[float]:
    """A joint's reaction now, after ``ops.reactions()``: ``nodeReaction`` of every DOF,
    plus what reaches it through its hidden nodes."""
    own = np.asarray([ops.nodeReaction(node_id, dof) for dof in range(1, ndf + 1)], dtype=float)
    extras = [
        np.asarray([ops.nodeReaction(extra.tag, dof) for dof in range(1, ndf + 1)], dtype=float)
        for extra in attached.get(node_id, ())
    ]
    return [float(v) for v in joint_reaction(project, attached, node_id, own, extras)]


def reaction_nodes(project: Project, attached: Mapping[int, Sequence[Any]]) -> list[int]:
    """The joints that can carry a reaction: restrained, held by an imposed
    displacement or support motion, or with a hidden node (spring, released end)."""
    held = {n.id for n in project.nodes if n.is_restrained}
    for pattern in project.load_patterns:
        held.update(d.node_id for d in getattr(pattern, "imposed_displacements", ()) or ())
        if isinstance(pattern, ImposedSupportMotionPattern):
            held.update(pattern.node_ids)
    held.update(attached)
    return [n.id for n in project.nodes if n.id in held]


def record_reactions(
    ops: Any,
    stage: Path,
    node_ids: Sequence[int],
    attached: Mapping[int, Sequence[Any]],
    dofs: Sequence[int],
    precision: int,
) -> Path | None:
    """One recorder of :data:`TRANSIENT_REACTION` at ``node_ids``, each followed by its
    hidden nodes, time first; None when there is no support."""
    tags = [tag for nid in node_ids for tag in (nid, *(e.tag for e in attached.get(nid, ())))]
    if not tags:
        return None
    path = stage / "nodes_reaction.out"
    ops.recorder(
        "Node",
        "-file",
        str(path),
        "-precision",
        precision,
        "-time",
        "-node",
        *tags,
        "-dof",
        *dofs,
        TRANSIENT_REACTION,
    )
    return path


def recorded_columns(node_ids: Sequence[int], attached: Mapping[int, Sequence[Any]]) -> int:
    """How many nodes the recorder of :func:`record_reactions` writes."""
    return sum(1 + len(attached.get(nid, ())) for nid in node_ids)


def write_reactions(
    h5: Any,
    table: np.ndarray,
    project: Project,
    node_ids: Sequence[int],
    attached: Mapping[int, Sequence[Any]],
    signs: np.ndarray,
) -> None:
    """Each joint's history into ``nodes/<id>/reaction`` of an open HDF5 file, in
    global signs, from the table of :func:`record_reactions` (time in column 0)."""
    ndof = len(signs)
    column = 1
    for nid in node_ids:
        blocks = [
            table[:, column + k * ndof : column + (k + 1) * ndof]
            for k in range(1 + len(attached.get(nid, ())))
        ]
        column += len(blocks) * ndof
        joint = joint_reaction(project, attached, nid, blocks[0], blocks[1:])
        h5.create_dataset(f"nodes/{nid}/reaction", data=joint * signs)
