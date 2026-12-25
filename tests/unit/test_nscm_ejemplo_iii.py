"""The RNC-07 Anexo D Example III building under the NSCM: hand values and the bundled model."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from opensees_studio.core import nscm
from opensees_studio.services import load_project

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "nscm_ejemplo_iii.osmodel"
TONF = 9806.65  # N
HEIGHTS = np.array([2.7, 5.4, 8.1, 10.8])
#: W = CM + 0.15 CV (Sec. 9.6): the example's dead load, the example's CV (200 kg/m² on the floors and the roof).
DEAD = np.array([131.57 - 10.17] * 3 + [101.95 - 5.37])
LIVE = np.array([0.15 * 0.200 * 127.17] * 3 + [0.15 * 0.200 * 133.16])
WEIGHTS = np.array([125.22, 125.22, 125.22, 100.57])


def test_seismic_weight_is_dead_load_plus_015_live_load() -> None:
    assert np.allclose(DEAD + LIVE, WEIGHTS, atol=0.005)


def test_managua_site_c_special_frame_coefficient() -> None:
    """A0 = a0 Fas I = 0.4767 g; Cs = β A0 / Ro = 0.143 on the plateau, minimum 0.0953."""
    site = nscm.NscmSite(a0=0.36667, site_class="C", risk_category="II", r0=8.0)
    assert site.zone == "Z4"
    assert site.fas == 1.3
    assert site.a0_design == pytest.approx(0.476671)
    assert site.corner_periods()[1] == pytest.approx(0.4)
    ta = nscm.approximate_period("concrete_mrf", 10.8)
    assert ta == pytest.approx(0.397, abs=0.0005)
    assert site.cu == 1.4
    cs, why = site.seismic_coefficient(ta)
    assert cs == pytest.approx(2.4 * 0.476671 / 8.0)
    assert "plateau" in why
    assert site.minimum_coefficient() == pytest.approx(4.0 / 3.0 * 2.4 * 0.476671 / 16.0)


def test_model_static_forces() -> None:
    project = load_project(EXAMPLE)
    weights = sorted((n.coords[2], n.mass[0] / 1000.0) for n in project.nodes if n.mass[0] > 0.0)
    assert [w for _, w in weights] == pytest.approx(list(WEIGHTS), rel=1e-9)
    shear = 2.4 * 0.476671 / 8.0 * WEIGHTS.sum()
    expected = shear * WEIGHTS * HEIGHTS / (WEIGHTS @ HEIGHTS)  # k = 1 below 0.5 s
    for name, eccentricity in (("EQ X +e", 0.5), ("EQ X -e", -0.5), ("EQ Y +e", 0.6)):
        pattern = next(p for p in project.load_patterns if p.name == name)
        axis = 0 if "X" in name else 1
        loads = sorted(pattern.nodal_loads, key=lambda load: project.node(load.node_id).coords[2])
        forces = np.array([load.forces[axis] for load in loads]) / TONF
        assert forces == pytest.approx(expected, rel=1e-6)
        assert forces.sum() == pytest.approx(68.10, abs=0.005)
        torque = sum(load.forces[5] for load in loads) / TONF
        assert torque == pytest.approx((-1.0 if axis == 0 else 1.0) * shear * eccentricity)


def test_nscm_combinations_fold_ev_into_the_dead_load() -> None:
    """1.2 CM + Ev + Eh + CV with Ev = 0.2 a0 Fas CM: Managua site C, 0.2 x 0.36667 x 1.3."""
    project = load_project(EXAMPLE)
    names = [c.name for c in project.combinations]
    assert "1.4CM" in names and "1.2CM+1.6CV+0.5CVT" in names
    factor = 1.2 + 0.2 * 0.36667 * 1.3
    assert any(n.startswith(f"{factor:.5f}CM+Eh:EQ X +e") for n in names)
    assert any(n.startswith("0.804666CM+Eh:EQ X +e") for n in names)  # 0.9 CM - Ev + Eh
