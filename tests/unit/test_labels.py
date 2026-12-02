"""Labels of nodes and elements (core.labels): name first, else prefix and id."""

from __future__ import annotations

from opensees_studio.core import Project
from opensees_studio.core.geometry.elements import (
    ElasticBeamColumn,
    ShellMITC4Element,
    TrussElement,
    ZeroLengthElement,
)
from opensees_studio.core.geometry.node import Node
from opensees_studio.core.labels import (
    element_label,
    element_prefix,
    label_maps,
    label_of,
    node_label,
)


def test_node_label_is_the_name_or_n_and_id() -> None:
    assert node_label(Node(id=4, coords=(0, 0, 0))) == "N4"
    assert node_label(Node(id=4, name="  A1 ", coords=(0, 0, 0))) == "A1"


def test_element_prefixes_by_kind() -> None:
    assert element_prefix("ElasticBeamColumn") == "B"
    assert element_prefix("ForceBeamColumn") == "B"
    assert element_prefix("Truss") == "B"
    assert element_prefix("ShellMITC4") == "S"
    assert element_prefix("ShellNLDKGT") == "S"
    assert element_prefix("Quad") == "S"
    assert element_prefix("MVLEM") == "W"
    assert element_prefix("ZeroLength") == "L"
    assert element_prefix("SingleFPBearing") == "L"
    assert element_prefix("Something") == "E"


def test_element_label_is_the_name_or_prefix_and_id() -> None:
    beam = ElasticBeamColumn(id=7, nodes=(1, 2), section_id=1)
    shell = ShellMITC4Element(id=9, nodes=(1, 2, 3, 4), section_id=1)
    truss = TrussElement(id=3, nodes=(1, 2), area=1.0, material_id=1)
    assert element_label(beam) == "B7"
    assert element_label(shell) == "S9"
    assert element_label(truss) == "B3"
    beam.name = "V-101"
    assert element_label(beam) == "V-101"


def test_label_of_and_maps_cover_unknown_ids() -> None:
    project = Project()
    project.nodes.append(Node(id=1, coords=(0, 0, 0)))
    project.nodes.append(Node(id=2, coords=(1, 0, 0)))
    project.elements.append(ZeroLengthElement(id=5, nodes=(1, 2), material_ids=(1,), dofs=(1,)))
    assert label_of(project, "node", 2) == "N2"
    assert label_of(project, "element", 5) == "L5"
    assert label_of(project, "node", 99) == "N99"
    assert label_of(project, "element", 99) == "E99"
    nodes, elements = label_maps(project)
    assert nodes == {1: "N1", 2: "N2"}
    assert elements == {5: "L5"}
