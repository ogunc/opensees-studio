"""SEAOC 2012 IBC SSDM Vol. 3, Design Example 1 (special RC wall): the program against the manual.

The manual follows ACI 318-11 and the SEAOC Blue Book; the program ACI 318-19.
What agrees is asserted against the manual (page numbers of Vol. 3); where the
2019 code or the program gives a different answer the test pins the program's
value and says why, as ``docs/validation/seaoc.md`` does.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.services import load_project
from opensees_studio.services.concrete_walls import concrete_wall_check
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "seaoc_v3_e1_wall.osmodel"


@pytest.fixture(scope="module")
def wall():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    runner = OpenSeesRunner(project)
    results = {case.id: runner.run(case) for case in project.analyses}
    report = concrete_wall_check(project, results, project.design)
    assert len(report.walls) == 1
    return report.walls[0]


def _check(wall, name: str):  # type: ignore[no-untyped-def]
    return next(c for c in wall.checks if c.name.startswith(name))


def test_base_actions_are_table_1_1(wall) -> None:  # type: ignore[no-untyped-def]
    """p. 4: Pu = 0.686 PD = 1060 kips, Mu = 73,000 kip-ft, Vu = 1420 kips."""
    base = wall.members[0]
    assert base.pu == pytest.approx(1056.0, abs=5.0)
    assert abs(base.mu) / 12.0 == pytest.approx(73_000.0, rel=0.01)
    assert abs(base.vu) == pytest.approx(1420.0, abs=1.0)


def test_flexural_strength_at_the_base(wall) -> None:  # type: ignore[no-untyped-def]
    """p. 10: φMn = 77,900 kip-ft by hand (all bars yielding), 78,100 by spreadsheet."""
    base = wall.members[0]
    assert base.phi_mn / 12.0 == pytest.approx(77_900.0, rel=0.015)
    assert base.flexure == pytest.approx(0.95, abs=0.01)


def test_dynamic_shear_amplification(wall) -> None:  # type: ignore[no-untyped-def]
    """p. 19: ωv = 1.3 + 8/30 = 1.57 (the Blue Book's, now ACI 318-19 18.10.3.1.3)."""
    assert wall.omega_dyn == pytest.approx(1.567, abs=0.001)


def test_overstrength_is_below_the_manual(wall) -> None:  # type: ignore[no-untyped-def]
    """Table 1-6: Mpr = 120,000 kip-ft at Pu = 2320 kips, Mpr / Mu = 1.64.

    The program's strain-compatibility Mpr of the section of Figure 1-3 at
    2320 kips with 1.25 fy is 111,900 kip-ft (Ωv = 1.53); the manual's value
    needs about 3300 kips. Ve = Ωv ωv Vu is 3394 kips against its 3670.
    """
    assert wall.omega_v == pytest.approx(1.525, abs=0.005)
    assert wall.members[0].ve == pytest.approx(3394.0, rel=0.005)


def test_shear_strength_is_capped_by_18_10_4_4(wall) -> None:  # type: ignore[no-untyped-def]
    """Table 1-7 gives φVn = 4070 kips for #7 at 6 in, above the cap of 8 √f'c Acv
    (4140 kips nominal, 3105 with φ = 0.75) that its own p. 18 states."""
    base = wall.members[0]
    assert base.phi_vn == pytest.approx(3086.0, abs=2.0)
    assert base.shear > 1.0  # 3394 / 3086


def test_special_boundary_elements_under_aci_318_19(wall) -> None:  # type: ignore[no-untyped-def]
    """p. 22 (ACI 318-11): not required, c = 80 in < lw / (600 δu/hw) = 87.1 in.

    ACI 318-19 adds the 1.5 on δu: the limit drops to 60.1 in, and the
    program's c = 71.3 in at Pu = 2320 kips (the manual's 80 in does not follow
    from the section either) is beyond it, so special boundary elements are
    required over lw = 366 in, c/2 = 35.7 in long.
    """
    assert wall.delta_u == pytest.approx(7.75)
    assert wall.c == pytest.approx(71.3, abs=0.3)
    assert wall.c_limit == pytest.approx(60.1, abs=0.1)
    assert wall.special_boundary
    assert wall.boundary_length == pytest.approx(35.7, abs=0.2)
    assert wall.boundary_height == pytest.approx(366.0)
    assert [m.boundary for m in wall.members[:4]] == [
        "special boundary element",
        "special boundary element",
        "special boundary element",
        "ties (18.10.6.5(b))",
    ]


def test_minimum_reinforcement_and_sliding(wall) -> None:  # type: ignore[no-untyped-def]
    """p. 6: ρ = 0.0088 > 0.0025; p. 21: sliding φVn = 0.75 x 6430 kips."""
    assert wall.members[0].rho_l == pytest.approx(0.00878, abs=1e-5)
    assert _check(wall, "ρl ≥ 0.0025, W1").ratio == pytest.approx(0.0025 / 0.00878, rel=1e-3)
    assert _check(wall, "Sliding at the base").ratio == pytest.approx(
        3394.0 / (0.75 * 6430.0), rel=0.01
    )
