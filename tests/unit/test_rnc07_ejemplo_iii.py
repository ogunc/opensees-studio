"""RNC-07 Anexo D, Example III (pp. 139-151): the tables of the code, and the bundled model.

The example's numbers are reproduced with the formulas of ``core.rnc07`` and
with the loads ``examples/rnc07_ejemplo_iii.py`` wrote into the model. Where
the example contradicts itself (a0 of 0.30 and 0.31, a roof of 101.95 t and
of 96.67 t), each table is checked with the value that table used; the model
takes a0 = 0.31 and the 101.95 t roof (see the example's docstring).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from opensees_studio.core import rnc07
from opensees_studio.services import load_project

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "rnc07_ejemplo_iii.osmodel"
TONF = 9806.65  # N: the model is in N and kg

HEIGHTS = np.array([2.7, 5.4, 8.1, 10.8])
#: Tabla 1D three times and the roof of the force table (p. 146), t.
WEIGHTS = np.array([131.57, 131.57, 131.57, 101.95])
#: Tabla 2D adds the roof up to 96.67 t: the torsion table (p. 149) uses it.
WEIGHTS_TABLA_2D = np.array([131.57, 131.57, 131.57, 96.67])
S = 1.5  # Tabla 2, zone C, soil II


def _forces(c: float, weights: np.ndarray) -> np.ndarray:
    """Ec. 11: Fi = c ΣW Wi hi / Σ Wi hi, lowest storey first."""
    return c * weights.sum() * weights * HEIGHTS / (weights @ HEIGHTS)


def test_period_reduced_forces_of_page_148() -> None:
    """T = 0.39 s on the plateau: a = 1.2555 with a0 = 0.31, a / (Ω Q') = 0.314."""
    found = rnc07.static_coefficient(0.31, S, 2.0, period=0.39)
    assert found.q_prime == 2.0  # T > Ta = 0.1 s
    assert found.c == pytest.approx(1.2555 / 4.0)
    forces = _forces(found.c, WEIGHTS)
    assert forces[::-1] == pytest.approx([53.10, 51.40, 34.26, 17.13], abs=0.02)
    assert np.cumsum(forces[::-1]) == pytest.approx([53.10, 104.50, 138.76, 155.90], abs=0.05)


def test_torsion_table_of_page_149_is_storey_force_times_eccentricity() -> None:
    """eD = ±0.1 b: 1.0 m for X (b = 10 m), 1.2 m for Y (b = 12 m), on the Tabla 2D roof."""
    forces = _forces(rnc07.static_coefficient(0.31, S, 2.0, period=0.39).c, WEIGHTS_TABLA_2D)
    assert (forces * 1.0)[::-1] == pytest.approx([50.71, 51.76, 34.51, 17.25], abs=0.02)
    assert (forces * 1.2)[::-1] == pytest.approx([60.85, 62.12, 41.41, 20.71], abs=0.02)


def test_rayleigh_periods_of_tabla_3d() -> None:
    """Ec. 12 with the example's displacements under the reduced forces."""
    forces = _forces(1.2555 / 4.0, WEIGHTS)
    for disp_cm, period in (([0.40, 1.00, 1.52, 1.84], 0.39), ([0.34, 0.82, 1.21, 1.45], 0.34)):
        x = np.array(disp_cm) / 100.0
        t = 2.0 * np.pi * np.sqrt((WEIGHTS @ x**2) / (9.81 * (forces @ x)))
        assert t == pytest.approx(period, abs=0.005)


def test_drift_tables_of_pages_150_and_151() -> None:
    """Service: δ Q Ω / 2.5 = 1.6 δ against 0.002; collapse: 4 δ against 0.015."""
    disp = np.array([0.40, 1.00, 1.52, 1.84])  # cm, X, without torsion
    service = rnc07.service_drift_factor(2.0, None) * disp
    collapse = rnc07.collapse_drift_factor(2.0) * disp
    assert service[::-1] == pytest.approx([2.94, 2.43, 1.60, 0.64], abs=0.01)
    drift = np.diff(np.concatenate([[0.0], service])) / 270.0
    assert drift[::-1] == pytest.approx([0.0019, 0.0031, 0.0036, 0.0024], abs=0.00006)
    drift = np.diff(np.concatenate([[0.0], collapse])) / 270.0
    assert drift[::-1] == pytest.approx([0.0047, 0.0077, 0.0089, 0.0059], abs=0.00006)


def test_modal_base_shear_minimum_of_example_iv() -> None:
    """Art. 33 a: 0.8 a W0 / (Ω Q') = 124.7 t, which 126.11 t and 127.46 t exceed."""
    minimum = rnc07.modal_base_shear_minimum(0.31, S, 2.0, 0.38, WEIGHTS.sum())
    assert minimum == pytest.approx(124.7, abs=0.05)


# ─────────────────────────── the bundled model ───────────────────────────
def _pattern_totals(name: str) -> tuple[float, float, float, list[float]]:
    """(Fx, Fy, Mz in t and t·m, storey forces in t lowest first) of one pattern."""
    project = load_project(EXAMPLE)
    pattern = next(p for p in project.load_patterns if p.name == name)
    rows = sorted(pattern.nodal_loads, key=lambda load: project.node(load.node_id).coords[2])
    fx = sum(load.forces[0] for load in rows) / TONF
    fy = sum(load.forces[1] for load in rows) / TONF
    mz = sum(load.forces[5] for load in rows) / TONF
    axis = 0 if "X" in name else 1
    return fx, fy, mz, [load.forces[axis] / TONF for load in rows]


def test_model_weighs_what_the_example_weighs() -> None:
    project = load_project(EXAMPLE)
    weights = sorted((n.coords[2], n.mass[0] / 1000.0) for n in project.nodes if n.mass[0] > 0.0)
    assert [w for _, w in weights] == pytest.approx(list(WEIGHTS), rel=1e-9)
    assert [z for z, _ in weights] == pytest.approx(list(HEIGHTS))


def test_model_static_case_is_c_times_w_with_a0_031() -> None:
    """S a0 = 0.465 with the a0 = 0.31 of the text (the example's 0.45 takes 0.30)."""
    fx, fy, mz, forces = _pattern_totals("EQ X")
    assert fx == pytest.approx(0.465 * WEIGHTS.sum(), rel=1e-9)
    assert fy == 0.0 and mz == 0.0
    assert forces == pytest.approx(list(_forces(0.465, WEIGHTS)), rel=1e-9)
    assert _pattern_totals("EQ Y")[1] == pytest.approx(fx, rel=1e-12)


@pytest.mark.parametrize(
    ("name", "eccentricity"),
    [("EQ X T +e", 1.0), ("EQ X T -e", -1.0), ("EQ Y T +e", 1.2), ("EQ Y T -e", -1.2)],
)
def test_model_period_cases_match_page_148_with_their_torque(
    name: str, eccentricity: float
) -> None:
    fx, fy, mz, forces = _pattern_totals(name)
    shear = fx if "X" in name else fy
    assert shear == pytest.approx(155.90, abs=0.05)
    assert forces[::-1] == pytest.approx([53.10, 51.40, 34.26, 17.13], abs=0.02)
    # A force along X at +e (towards +Y) turns the floor clockwise: Mz = -Fx e.
    torque = (-1.0 if "X" in name else 1.0) * shear * eccentricity
    assert mz == pytest.approx(torque, rel=1e-9)


def test_gravity_loads_carry_the_dead_and_live_load_of_the_plan() -> None:
    """DEAD is the example's dead weight on the 12 x 10 m plan; LIVE and ROOF LIVE 200 kg/m² (p. 141)."""
    project = load_project(EXAMPLE)
    area = 12.0 * 10.0
    totals = {
        p.name: sum(load.value for load in p.floor_loads) * area / 4.0 / TONF
        for p in project.load_patterns
        if p.floor_loads and not p.name.startswith("WIND")
    }
    assert totals["DEAD"] == pytest.approx(3 * 121.40 + 96.58)
    assert totals["LIVE"] == pytest.approx(3 * 0.200 * area)
    assert totals["ROOF LIVE"] == pytest.approx(0.200 * area)


def test_wind_of_managua_on_the_closed_building() -> None:
    """RNC-07 Título IV: zone 1, VR 30 m/s, R3 / T3 (FTR 0.88), closed (no internal pressure).

    Below 10 m VD = 0.88 x 30 = 26.4 m/s, q = 0.0479 x 26.4² = 33.38 kg/m²; walls
    0.8 + 0.4 = 1.2 q over a 2.70 m band of the 10 m (X) or 12 m (Y) face; the
    flat roof's suction is -0.8 q at 10.8 m, (10.8 / 10)^0.156 = 1.012 higher.
    """
    project = load_project(EXAMPLE)
    q = 0.0479 * (0.88 * 30.0) ** 2  # kg/m²
    for name, axis, sign, face in (("WIND +X", 0, 1, 10.0), ("WIND -Y", 1, -1, 12.0)):
        pattern = next(p for p in project.load_patterns if p.name == name)
        loads = sorted(pattern.nodal_loads, key=lambda load: project.node(load.node_id).coords[2])
        forces = [load.forces[axis] / TONF for load in loads]
        assert forces[0] == pytest.approx(sign * 1.2 * q * face * 2.7 / 1000.0, rel=1e-6)
        assert all(project.node(load.node_id).name.startswith("CM") for load in loads)
        roof = pattern.floor_loads[0].value / 9.80665
        assert roof == pytest.approx(-0.8 * 0.0479 * (0.88 * 30.0 * 1.08**0.156) ** 2, rel=1e-6)
    combos = [c.name for c in project.combinations]
    assert "0.9CM+1.6Pz:WIND -X" in combos and "0.9CM+1.6Pz:WIND +X" in combos
    assert not any("-1.6Pz" in n for n in combos)  # each wind case with its own sign


def test_rnc07_combinations_use_the_period_cases_both_ways() -> None:
    project = load_project(EXAMPLE)
    names = [c.name for c in project.combinations]
    assert len(names) == 149 and names[-1] == "RNC-07 elastic envelope"
    assert "RNC-07 ultimate envelope" in names  # and the elastic set (Art. 15 b) for the soil
    seismic = [n for n in names if "EQ" in n]
    assert len(seismic) > 50
    # Only the period cases (c 0.314) with their torque: the c 0.465 ones stay out.
    assert all(n.count("EQ") == n.count(" T ") for n in seismic)


def test_members_are_wizard_sections_with_the_depth_vertical() -> None:
    project = load_project(EXAMPLE)
    names = {s.id: s.name for s in project.sections}
    by_role = {project.section(e.section_id).name.split()[0]: e for e in project.elements}
    assert {"C-1", "T-1", "T-2"} <= set(by_role)
    assert by_role["C-1"].local_axis_angle == 0.0
    assert by_role["T-1"].local_axis_angle == by_role["T-2"].local_axis_angle == 90.0
    assert any("(elastic" in n for n in names.values())
    assert project.design is not None and project.design.concrete is not None
    assert project.design.concrete.stirrup_spacing == 0.10
