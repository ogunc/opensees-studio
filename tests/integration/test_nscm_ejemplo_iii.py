"""The RNC-07 Example III building under the NSCM, solved: modal scaling, drifts, RNC-07 side by side."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
TONF = 9806.65  # N
CD, DRIFT_LIMIT, STOREY = 5.5, 0.020, 2.7
STATIC_SHEAR = 2.4 * 0.476671 / 8.0 * (3 * 125.22 + 100.57)  # Cs W, t


@pytest.fixture(scope="module")
def project():  # type: ignore[no-untyped-def]
    return load_project(EXAMPLES / "nscm_ejemplo_iii.osmodel")


def _case(project, name: str):  # type: ignore[no-untyped-def]
    return next(case for case in project.analyses if case.name == name)


def _floors(project) -> list[int]:  # type: ignore[no-untyped-def]
    nodes = sorted(project.nodes, key=lambda n: n.coords[2])
    return [n.id for n in nodes if n.name.startswith("CM")]


@pytest.mark.parametrize("name", ["RS X", "RS Y"])
def test_modal_base_shear_is_scaled_to_the_static_one(project, name: str) -> None:  # type: ignore[no-untyped-def]
    case = _case(project, name)
    result = OpenSeesRunner(project).run(case)
    periods = [mode.period for mode in result.modes]
    assert periods[:3] == pytest.approx([0.406, 0.364, 0.258], abs=0.002)
    # Each mode's base shear is M_eff Sa (Sa already times scale_factor); well
    # separated modes, so CQC is SRSS here.
    shear = np.sqrt(sum((m.effective_mass * m.sa_at_period) ** 2 for m in result.modes)) / TONF
    assert STATIC_SHEAR <= shear <= 1.002 * STATIC_SHEAR  # Ec. 8.2-14 to 100 % of Vb


@pytest.mark.parametrize(
    ("name", "axis"), [("EQ X +e", 0), ("EQ Y +e", 1), ("RS X", 0), ("RS Y", 1)]
)
def test_drifts_are_within_the_special_frame_limit(project, name: str, axis: int) -> None:  # type: ignore[no-untyped-def]
    result = OpenSeesRunner(project).run(_case(project, name))
    disp = result.node_disp if hasattr(result, "node_disp") else result.combined_disp
    elastic = np.array([float(np.atleast_2d(disp[n])[-1][axis]) for n in _floors(project)])
    drift = np.diff(np.concatenate([[0.0], CD * elastic])) / STOREY  # δ = Cd δe / I
    assert 0.004 < drift.max() < DRIFT_LIMIT


def test_nscm_designs_for_less_force_than_rnc07(project) -> None:  # type: ignore[no-untyped-def]
    """The same building: 68.1 t with the NSCM against 155.9 t (period) and 231 t with RNC-07."""
    rnc = load_project(EXAMPLES / "rnc07_ejemplo_iii.osmodel")

    def total(p, name: str) -> float:  # type: ignore[no-untyped-def]
        pattern = next(q for q in p.load_patterns if q.name == name)
        return sum(load.forces[0] for load in pattern.nodal_loads) / TONF

    assert total(project, "EQ X +e") == pytest.approx(STATIC_SHEAR, rel=1e-6)
    assert total(rnc, "EQ X T +e") / total(project, "EQ X +e") == pytest.approx(2.29, abs=0.01)
