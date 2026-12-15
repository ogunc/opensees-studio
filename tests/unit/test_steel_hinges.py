"""ASCE 41-23 hinge acceptance of a steel beam from given pushover displacements."""

from __future__ import annotations

import numpy as np
import pytest

from opensees_studio.core import ElasticBeamColumn, Node, Project, ProjectMeta, UnitSystem
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.design import aisc342
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.services import steel_hinges
from opensees_studio.services.results import PushoverResults

KIP_IN = UnitSystem.US_IN_KIP
LENGTH = 300.0


def _beam(shape: str = "W24X84") -> Project:
    section = shape_to_elastic_section(
        get_shape(shape), elastic_modulus=29000.0, shear_modulus=11200.0, units=KIP_IN, ndm=2
    ).model_copy(update={"material_id": None})
    return Project(
        meta=ProjectMeta(units=KIP_IN),
        ndm=2,
        ndf=3,
        nodes=[Node(id=1, coords=(0.0, 0.0, 120.0)), Node(id=2, coords=(LENGTH, 0.0, 120.0))],
        sections=[section],
        elements=[ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1)],
    )


def _push(rotation: float, moment: float, sway: float = 0.0) -> PushoverResults:
    """Two steps: rest, then both ends turned by ``rotation`` and the beam swayed."""
    zero = np.zeros(3)
    end = np.array([0.0, 0.0, rotation])
    far = np.array([0.0, sway * LENGTH, rotation])
    return PushoverResults(
        case_id=1,
        case_name="Push",
        n_steps=1,
        control_node=1,
        control_dof=1,
        control_disp=np.array([0.0, 1.0]),
        base_shear=np.array([0.0, 10.0]),
        node_disp={1: np.array([zero, end]), 2: np.array([zero, far])},
        element_forces={
            1: np.array([np.zeros(6), [0.0, 0.0, moment, 0.0, 0.0, -moment]]),
        },
    )


def test_a_beam_past_life_safety() -> None:
    project = _beam()
    shape = get_shape("W24X84")
    fye = 1.1 * 50.0  # Ry of A992 times the default Fy
    mpe = fye * shape.zx
    theta_y = aisc342.beam_theta_y(mpe, LENGTH, 29000.0, shape.ix)
    rotation = 10.0 * theta_y  # θp = 9 θy: line 1 LS exactly met
    states = steel_hinges.hinge_states(project, _push(rotation, mpe), DesignSettings(), 1)
    assert [(s.end, s.role, s.shape) for s in states] == [
        ("i", "beam", "W24X84"),
        ("j", "beam", "W24X84"),
    ]
    first = states[0]
    assert first.limits.theta_y == pytest.approx(theta_y)
    assert first.plastic_rotation == pytest.approx(9.0 * theta_y)
    assert first.limits.table == "C2.2 line 1"  # bf/2tf 5.86, h/tw 45.9: highly ductile
    assert first.state == "LS"
    rows = steel_hinges.hinge_rows(states)
    assert rows[0][0] == "B1" and rows[0][2] == "Beam" and rows[0][-1] == "LS"
    assert steel_hinges.summary(states) == {"IO": 0, "LS": 2, "CP": 0, ">CP": 0}


def test_the_chord_rotation_is_taken_off() -> None:
    project = _beam()
    shape = get_shape("W24X84")
    mpe = 55.0 * shape.zx
    # A rigid-body turn: +Ry about global Y lowers the far end, no hinge rotation.
    swayed = _push(0.05, mpe, sway=-0.05)
    states = steel_hinges.hinge_states(project, swayed, DesignSettings(), 1)
    assert all(s.plastic_rotation == pytest.approx(0.0, abs=1e-12) for s in states)


def test_the_target_step() -> None:
    push = _push(0.0, 0.0)
    assert steel_hinges.target_step(push, 0.5) == 1
    assert steel_hinges.target_step(push, 5.0) == 1
    assert steel_hinges.target_step(push, 0.0) == 0
