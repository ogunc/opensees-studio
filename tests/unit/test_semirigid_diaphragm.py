"""A semirigid diaphragm names a floor and ties nothing."""

from __future__ import annotations

import json

import numpy as np

from opensees_studio.core import Node, Project, RigidDiaphragm
from opensees_studio.core.diaphragms import (
    auto_fixed_slots,
    diaphragm_problems,
    retained_in_plane_slots,
    rigid_diaphragms,
)
from opensees_studio.core.mass_source import _lump_at_diaphragms


def _floor(kind: str) -> Project:
    nodes = [
        Node(id=1, coords=(0.0, 0.0, 3.0), mass=(1.0, 1.0, 0, 0, 0, 0)),
        Node(id=2, coords=(4.0, 0.0, 3.0), mass=(1.0, 1.0, 0, 0, 0, 0)),
        Node(id=3, coords=(2.0, 0.0, 3.0)),
    ]
    diaphragm = RigidDiaphragm(id=1, retained_node=3, constrained_nodes=(1, 2), kind=kind)
    return Project(ndm=3, ndf=6, nodes=nodes, diaphragms=[diaphragm])


def test_rigid_stays_out_of_the_file_and_semirigid_round_trips() -> None:
    rigid = _floor("rigid").diaphragms[0]
    assert "kind" not in json.loads(rigid.model_dump_json())
    semi = _floor("semirigid").diaphragms[0]
    assert RigidDiaphragm.model_validate_json(semi.model_dump_json()).kind == "semirigid"


def test_a_semirigid_floor_ties_nothing_and_holds_its_floating_node_whole() -> None:
    rigid, semi = _floor("rigid"), _floor("semirigid")
    assert rigid_diaphragms(rigid) == rigid.diaphragms
    assert rigid_diaphragms(semi) == []
    assert auto_fixed_slots(rigid) == {3: {2, 3, 4}}
    assert auto_fixed_slots(semi) == {3: {0, 1, 2, 3, 4, 5}}
    assert retained_in_plane_slots(semi) == {}
    assert diaphragm_problems(semi) == []


def test_the_mass_of_a_semirigid_floor_stays_at_its_joints() -> None:
    for kind, at_centre in (("rigid", 2.0), ("semirigid", 0.0)):
        project = _floor(kind)
        masses = {n.id: np.array(n.mass, dtype=float) for n in project.nodes}
        _lump_at_diaphragms(project, masses)
        assert masses[3][0] == at_centre
