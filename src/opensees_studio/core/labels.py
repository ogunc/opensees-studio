"""The label every node and element is shown and reported by.

One rule for the viewport, the Model Explorer, the hover text and the
calculation memory: an entity's label is its ``name`` when the user gave it
one, otherwise a prefix for its kind followed by its id. The id is the
OpenSees tag, so the label never changes when another object is deleted, and
a table keyed by id and a drawing keyed by label agree.

==========  ======  ====================================================
Prefix      Kind    Element types
==========  ======  ====================================================
``N``       joint   every node
``B``       barra   beam-columns (elastic, force, displacement, hinges)
                    and trusses
``S``       shell   shells (MITC4, DKGQ, DKGT and their nonlinear forms)
                    and plane quads and triangles (tri31)
``V``       solid   bricks (stdBrick, bbarBrick, SSPbrick)
``W``       wall    MVLEM walls
``L``       link    zero-length elements, two-node links and bearings
``E``       other   anything not listed above
==========  ======  ====================================================

Pure Python: no Qt, no OpenSeesPy.
"""

from __future__ import annotations

from typing import Any, Literal

#: The element types whose label starts with ``B`` (frame members and trusses).
BAR_TYPES = frozenset(
    {
        "ElasticBeamColumn",
        "ForceBeamColumn",
        "DispBeamColumn",
        "BeamWithHinges",
        "Truss",
        "CorotTruss",
    }
)
#: The element types whose label starts with ``S`` (shells and plane quads).
SHELL_TYPES = frozenset(
    {"ShellMITC4", "ShellDKGQ", "ShellNLDKGQ", "ShellDKGT", "ShellNLDKGT", "Quad", "Tri31"}
)
#: The element types whose label starts with ``V``.
SOLID_TYPES = frozenset({"Brick"})
#: The element types whose label starts with ``W``.
WALL_TYPES = frozenset({"MVLEM"})
#: The element types whose label starts with ``L`` (zero-length, links, bearings).
LINK_TYPES = frozenset(
    {
        "ZeroLength",
        "ZeroLengthSection",
        "TwoNodeLink",
        "TripleFrictionPendulum",
        "ElastomericBearingPlasticity",
        "ElastomericBearingBoucWen",
        "FlatSliderBearing",
        "SingleFPBearing",
    }
)

NODE_PREFIX = "N"

Kind = Literal["node", "element"]


def element_prefix(element_type: str) -> str:
    """The letter an element of ``element_type`` is labelled with (``"B"``, ``"S"``…)."""
    if element_type in BAR_TYPES:
        return "B"
    if element_type in SHELL_TYPES:
        return "S"
    if element_type in WALL_TYPES:
        return "W"
    if element_type in SOLID_TYPES:
        return "V"
    if element_type in LINK_TYPES:
        return "L"
    return "E"


def _named(entity: Any) -> str:
    return str(getattr(entity, "name", "") or "").strip()


def node_label(node: Any) -> str:
    """``node.name`` when set, otherwise ``N<id>``."""
    return _named(node) or f"{NODE_PREFIX}{node.id}"


def element_label(element: Any) -> str:
    """``element.name`` when set, otherwise its kind's prefix and its id (``B12``, ``S40``)."""
    return _named(element) or f"{element_prefix(str(getattr(element, 'type', '')))}{element.id}"


def section_label(section: Any) -> str:
    """What a section is shown by beside its members: its name, else ``<type> <id>``."""
    return _named(section) or f"{getattr(section, 'type', 'Section')} {section.id}"


def label_of(project: Any, kind: Kind, entity_id: int) -> str:
    """The label of node or element ``entity_id`` of ``project``.

    An id the project does not hold still gets a label (``N7``, ``E7``), so a
    report of results that outlived their object does not fail.
    """
    if kind == "node":
        for node in project.nodes:
            if node.id == entity_id:
                return node_label(node)
        return f"{NODE_PREFIX}{entity_id}"
    for element in project.elements:
        if element.id == entity_id:
            return element_label(element)
    return f"E{entity_id}"


def label_maps(project: Any) -> tuple[dict[int, str], dict[int, str]]:
    """``(node labels by id, element labels by id)``: one pass for a whole table."""
    return (
        {node.id: node_label(node) for node in project.nodes},
        {element.id: element_label(element) for element in project.elements},
    )
