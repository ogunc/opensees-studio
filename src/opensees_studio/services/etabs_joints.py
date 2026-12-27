"""Joints an ``.e2k`` leaves without stiffness, made solvable as ETABS makes them.

ETABS drops a degree of freedom that nothing is stiff in; OpenSees refuses the
model instead (a singular stiffness matrix). Two kinds come out of a real
building model:

Both are judged on the frames Run builds: a frame another one ends on is
divided there first (:func:`core.mesh.pre_run_auto_mesh`), as ETABS meshes at
intersections, so a tie that ends on a beam's span leaves the beam's joint free.

- A joint every frame reaches pinned (bracing rods, tension ties, a beam
  pinned at both ends; ``RELEASE "TI M2I M2J M3I M3J"``) or that only trusses
  reach has no stiffness in rotation. Its rotations are held: they carry no
  moment, so the results are those ETABS gives. A joint tied by a rigid
  diaphragm keeps its rotation about Z, which the diaphragm carries.
- A joint no element reaches (a support under a wall or a footing that was not
  imported) is removed, with the loads on it, which the log counts.

No Qt, no OpenSees.
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from opensees_studio.core.diaphragms import constrained_node_ids, rigid_diaphragms
from opensees_studio.core.geometry.elements import CorotTrussElement, FrameMember, TrussElement
from opensees_studio.core.loads import PlainLoadPattern
from opensees_studio.core.mesh import pre_run_auto_mesh

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

_BENDING = frozenset({"M2", "M3"})


def _pinned(element: object, end: str) -> bool:
    if isinstance(element, TrussElement | CorotTrussElement):
        return True
    if not isinstance(element, FrameMember):
        return False
    release = element.releases.end(end)
    return set(release.released) >= _BENDING and not any(release.spring(dof) for dof in _BENDING)


def hold_free_joints(project: Project) -> tuple[list[str], Counter[str]]:
    """Hold the rotations of joints only pinned members reach; drop joints nothing reaches."""
    notes: list[str] = []
    dropped: Counter[str] = Counter()
    if project.ndm != 3:
        return notes, dropped
    # Run divides a frame where another one ends on its span (core.mesh), so the
    # joints are judged on the frames Run will build, not on the ones drawn.
    plan = pre_run_auto_mesh(project)
    removed = set(plan.removed_element_ids)
    elements = [e for e in project.elements if e.id not in removed] + list(plan.new_elements)
    reached: dict[int, list[bool]] = {}
    for element in elements:
        nodes = tuple(getattr(element, "nodes", ()))
        for k, nid in enumerate(nodes):
            end = "i" if k == 0 else "j"
            pinned = len(nodes) == 2 and _pinned(element, end)
            reached.setdefault(nid, []).append(pinned)
    retained = {d.retained_node for d in project.diaphragms}
    tied = {n for d in rigid_diaphragms(project) for n in constrained_node_ids(project, d)}
    held = 0
    for node in project.nodes:
        ends = reached.get(node.id)
        if not ends or not all(ends):
            continue
        rotations = (True, True, node.id not in tied and node.id not in retained)
        restraint = (
            *node.restraint[:3],
            *(r or h for r, h in zip(node.restraint[3:], rotations, strict=True)),
        )
        if restraint != node.restraint:
            node.restraint = restraint  # type: ignore[assignment]
            held += 1
    if held:
        notes.append(
            f"{held} joint(s) that only pinned members or trusses reach had their rotations "
            "held: nothing is stiff in them (ETABS drops those degrees of freedom)."
        )

    orphans = {n.id for n in project.nodes if n.id not in reached and n.id not in retained}
    if not orphans:
        return notes, dropped
    project.nodes = [n for n in project.nodes if n.id not in orphans]
    diaphragms = []
    for diaphragm in project.diaphragms:
        kept_nodes = tuple(n for n in diaphragm.constrained_nodes if n not in orphans)
        if diaphragm.storey_id is None and not kept_nodes:
            continue
        diaphragms.append(diaphragm.model_copy(update={"constrained_nodes": kept_nodes}))
    project.diaphragms = diaphragms
    for pattern in project.load_patterns:
        if not isinstance(pattern, PlainLoadPattern):
            continue
        kept = [load for load in pattern.nodal_loads if load.node_id not in orphans]
        dropped["joint load on a joint no element reaches"] += len(pattern.nodal_loads) - len(kept)
        pattern.nodal_loads = kept
        moved = [d for d in pattern.imposed_displacements if d.node_id not in orphans]
        pattern.imposed_displacements = moved
    dropped["joint no element reaches (removed)"] += len(orphans)
    return notes, +dropped


def vertical_support_note(project: Project) -> str | None:
    """Say so when nothing holds the model up: every result would be meaningless.

    ETABS models often stand on soil springs under their footings, which the
    import does not bring; the supports left may hold only the horizontal
    directions, and OpenSees solves such a model without complaint.
    """
    if project.area_springs or project.line_springs or project.edge_springs:
        return None
    if any(node.restraint[2] or node.spring[2] > 0 for node in project.nodes):
        return None
    return (
        "No joint is held vertically: the model has no vertical support, so its "
        "results mean nothing. Add joint restraints or springs "
        "before Run; soil springs under floors are not imported."
    )
