"""IMKBilin: its 21 OpenSees arguments, the file format, and Bilin left as it was."""

from __future__ import annotations

from opensees_studio.core import Bilin, IMKBilin, Project
from opensees_studio.core.materials.library import BILIN_DEPRECATED, SIGNATURE_MATERIALS


def test_the_arguments_are_in_the_order_opensees_reads_them() -> None:
    m = IMKBilin(
        id=3,
        Ke=2e5,
        theta_p_Plus=0.03,
        theta_pc_Plus=0.15,
        theta_u_Plus=0.3,
        My_Plus=500.0,
        MmaxMy_Plus=1.2,
        ResM_Plus=0.3,
        theta_p_Neg=0.02,
        theta_pc_Neg=0.14,
        theta_u_Neg=0.25,
        My_Neg=450.0,
        MmaxMy_Neg=1.15,
        ResM_Neg=0.2,
        LamdaS=1.5,
        LamdaC=1.4,
        LamdaK=1.3,
        Cs=1.1,
        Cc=1.2,
        Ck=1.0,
        D_Plus=1.0,
        D_Neg=0.9,
    )
    assert m.opensees_args() == [
        2e5, 0.03, 0.15, 0.3, 500.0, 1.2, 0.3,
        0.02, 0.14, 0.25, 450.0, 1.15, 0.2,
        1.5, 1.4, 1.3, 1.1, 1.2, 1.0, 1.0, 0.9,
    ]  # fmt: skip


def test_it_round_trips_through_a_project() -> None:
    project = Project(materials=[IMKBilin(id=1, My_Neg=7.0), Bilin(id=2)])
    again = Project.model_validate_json(project.model_dump_json())
    assert again.materials[0] == project.materials[0]
    assert isinstance(again.materials[1], Bilin)


def test_bilin_is_marked_deprecated_and_imkbilin_is_not() -> None:
    assert Bilin.deprecation == BILIN_DEPRECATED
    assert "IMKBilin" in Bilin.deprecation
    assert IMKBilin.deprecation == ""
    assert [m for m in SIGNATURE_MATERIALS if m.deprecation] == [Bilin]


def test_a_bilin_material_still_loads_unchanged() -> None:
    old = Bilin(id=4, K0=1e4, nFactor=10.0)
    assert Bilin.model_validate(old.model_dump()).opensees_args() == old.opensees_args()
