"""ETABS labels and mesh options on the imported objects, and what a pattern holds.

A joint, frame or shell keeps its ETABS label and storey as its name
(``B12@Story1``), the way an ETABS table lists it, so results can be compared
object by object. A frame ETABS does not mesh where others cross it keeps Run's
auto-mesh off (:func:`keep_frames_whole`). No Qt, no OpenSees.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from opensees_studio.core.duplicates import default_tolerance
from opensees_studio.core.geometry.elements import ShellMITC4Element
from opensees_studio.core.loads import PlainLoadPattern
from opensees_studio.core.mesh import AUTO_MESH_TOLERANCE_FACTOR, split_bars_at_nodes
from opensees_studio.services.sap2000_text import S2kRow, _ids

if TYPE_CHECKING:
    from opensees_studio.core.project import Project


def keep_etabs_labels(project: Project, tables: dict[str, list[S2kRow]], e2k: Any = None) -> None:
    """Name each joint, frame and shell after its ETABS label and storey (``B12@Story1``).

    The translator numbers objects whose names are not integers; the label is
    what an ETABS table lists, so it is kept as the object's name. The
    ``AREAASSIGN`` records of ``e2k`` give their ``PIER`` and ``SPANDREL`` labels to
    the wall shells.
    """
    assigns = list(e2k.records("AREA ASSIGNS", "AREAASSIGN")) if e2k is not None else []
    piers, spandrels = (
        {
            f"{a.names[0]}@{a.names[1]}": a.values[key]
            for a in assigns
            if len(a.names) >= 2 and a.values.get(key, "").upper() not in ("", "NONE")
        }
        for key in ("PIER", "SPANDREL")
    )
    joints = [row.get("Joint", "") for row in tables.get("JOINT COORDINATES", [])]
    node_ids, _ = _ids(joints)
    nodes = {node.id: node for node in project.nodes}
    for name, node_id in node_ids.items():
        if node_id in nodes:
            nodes[node_id].name = name
    frames = [row.get("Frame", "") for row in tables.get("CONNECTIVITY - FRAME", [])]
    frame_ids, _ = _ids(frames)
    elements = {element.id: element for element in project.elements}
    for name, element_id in frame_ids.items():
        element = elements.get(element_id)
        if element is not None and len(element.nodes) == 2:
            element.name = name
    by_corners = {
        frozenset(element.nodes): element for element in project.elements if len(element.nodes) == 4
    }
    for row in tables.get("CONNECTIVITY - AREA", []):
        corners = frozenset(node_ids.get(row.get(f"Joint{k}", ""), 0) for k in range(1, 5))
        shell = by_corners.get(corners)
        if shell is not None:
            shell.name = row.get("Area", "")
            if isinstance(shell, ShellMITC4Element):
                shell.pier = piers.get(shell.name)
                shell.spandrel = spandrels.get(shell.name)


def keep_frames_whole(
    project: Project, tables: dict[str, list[S2kRow]], whole: dict[str, bool]
) -> int:
    """Turn Run's auto-mesh off on the frames ETABS does not mesh at crossings.

    ``whole`` maps a frame's name to whether ETABS still meshes it at the joints
    on its span (``MESHATJOINTS`` not ``"NO"``). Such a frame keeps auto-mesh
    when a joint lies on its span, so what ends there stays connected; it may
    then also be cut where another frame crosses it. Returns how many frames
    were left whole.
    """
    frames = [row.get("Frame", "") for row in tables.get("CONNECTIVITY - FRAME", [])]
    frame_ids, _ = _ids(frames)
    targets = {frame_ids[name]: joints for name, joints in whole.items() if name in frame_ids}
    if not targets:
        return 0
    meshed = {element_id for element_id, joints in targets.items() if joints}
    on_span: set[int] = set()
    if meshed:
        tolerance = default_tolerance(project) * AUTO_MESH_TOLERANCE_FACTOR
        on_span = set(split_bars_at_nodes(project, meshed, tolerance=tolerance).removed_element_ids)
    kept = 0
    for element in project.elements:
        if element.id in targets and element.id not in on_span and hasattr(element, "auto_mesh"):
            element.auto_mesh = False
            kept += 1
    return kept


def direct_analysis_note(preferences: list[dict[str, str]]) -> list[str]:
    """A note when the steel design preferences (``STEELPREFERENCE``) use direct analysis."""
    if not any(v.get("ANALYSISMETHOD", "").upper() == "DIRECT ANALYSIS" for v in preferences):
        return []
    return [
        "The steel design of the file uses the direct analysis method: ETABS may "
        "compute its periods with the steel stiffness times 0.8. To compare, set "
        "the modal case's stiffness factor to 0.8."
    ]


def is_empty(pattern: object) -> bool:
    """A plain pattern with no load and no self weight."""
    if not isinstance(pattern, PlainLoadPattern) or pattern.self_weight:
        return False
    return not any(
        getattr(pattern, field)
        for field in (
            "nodal_loads",
            "element_loads",
            "point_loads",
            "distributed_loads",
            "surface_loads",
            "floor_loads",
            "imposed_displacements",
            "temperature_loads",
            "tendon_loads",
        )
    )
