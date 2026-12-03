"""Consistent mass on truss and corotational truss elements (``-cMass 1``)."""

from __future__ import annotations

from pathlib import Path

import pytest

from opensees_studio.core import (
    CorotTrussElement,
    ElasticUniaxial,
    Node,
    Project,
    TrussElement,
)
from opensees_studio.services.opensees_script import export_script
from opensees_studio.services.persistence import load_project, save_project
from opensees_studio.services.tcl_import import import_tcl


def _project(consistent: bool) -> Project:
    return Project(
        ndm=3,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True,) * 6),
            Node(id=2, coords=(1.0, 0.0, 0.0)),
            Node(id=3, coords=(0.0, 1.0, 0.0), restraint=(True,) * 6),
        ],
        materials=[ElasticUniaxial(id=1, E=100.0)],
        elements=[
            TrussElement(
                id=1, nodes=(1, 2), area=1.0, material_id=1, rho=2.0, consistent_mass=consistent
            ),
            CorotTrussElement(
                id=2, nodes=(3, 2), area=1.0, material_id=1, rho=2.0, consistent_mass=consistent
            ),
        ],
    )


def test_an_old_file_reads_as_lumped_and_lumped_is_left_out_of_the_file(tmp_path: Path) -> None:
    lumped = _project(False)
    assert "consistent_mass" not in lumped.model_dump_json()
    old = TrussElement.model_validate(
        {"id": 1, "nodes": [1, 2], "area": 1.0, "material_id": 1, "rho": 2.0}
    )
    assert old.consistent_mass is False
    path = tmp_path / "truss.osmodel"
    save_project(_project(True), path)
    assert all(el.consistent_mass for el in load_project(path).elements)  # type: ignore[union-attr]


@pytest.mark.parametrize("consistent", [False, True])
def test_the_script_writes_cmass_only_when_asked(consistent: bool) -> None:
    script = export_script(_project(consistent))
    truss = "ops.element('truss', 1, 1, 2, 1.0, 1, '-rho', 2.0"
    corot = "ops.element('corotTruss', 2, 3, 2, 1.0, 1, '-rho', 2.0"
    tail = ", '-cMass', 1)" if consistent else ")"
    assert truss + tail in script
    assert corot + tail in script


def test_tcl_rho_and_cmass_are_imported(tmp_path: Path) -> None:
    path = tmp_path / "truss.tcl"
    path.write_text(
        """
model basic -ndm 2 -ndf 2
node 1 0 0
node 2 1 0
node 3 0 1
fix 1 1 1
fix 3 1 1
uniaxialMaterial Elastic 1 100.0
element truss 1 1 2 1.0 1 -rho 2.5 -cMass 1
element corotTruss 2 3 2 1.0 1 -rho 2.5
""",
        encoding="utf-8",
    )
    elements = {el.id: el for el in import_tcl(path).project.elements}
    assert (elements[1].rho, elements[1].consistent_mass) == (2.5, True)  # type: ignore[union-attr]
    assert (elements[2].rho, elements[2].consistent_mass) == (2.5, False)  # type: ignore[union-attr]
