"""RNC-07 Anexo D, Examples III and IV solved: the bundled model against the code's results.

The forces are the code's (``tests/unit/test_rnc07_ejemplo_iii.py``); what is
compared here depends on the stiffness, which the example never states
(f'c = 280 kg/cm² and the gross sections in the model). So the periods, the
mass participation, the modal base shear and the displacements are compared
with a tolerance, and the bounds below are what that stiffness gives:

* modal periods 0.412 / 0.369 s against 0.38 / 0.34 s (Example IV, Tabla A4-1);
* first-mode mass 81.1 % / 82.2 % against 82.38 % / 83.35 %;
* modal base shear 128.1 t / 129.6 t against 126.11 t / 127.46 t, above the
  0.8 a W0 / (Ω Q') = 124.7 t of Art. 33 a in both directions, as in the code;
* roof displacement under the reduced forces 2.11 cm / 1.68 cm against
  1.84 cm / 1.45 cm (Tabla 3D), and Rayleigh periods (Ec. 12) near 0.39 / 0.34 s.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import rnc07
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "rnc07_ejemplo_iii.osmodel"
G = 9.80665  # m/s²
TONF = 1000.0 * G  # N: the model is in N and kg


@pytest.fixture(scope="module")
def project():  # type: ignore[no-untyped-def]
    return load_project(EXAMPLE)


def _case(project, name: str):  # type: ignore[no-untyped-def]
    return next(case for case in project.analyses if case.name == name)


def _floor_nodes(project) -> list[int]:  # type: ignore[no-untyped-def]
    """The retained nodes CM1..CM4, lowest first."""
    return [
        n.id for n in sorted(project.nodes, key=lambda n: n.coords[2]) if n.name.startswith("CM")
    ]


@pytest.mark.parametrize(
    ("name", "axis", "book_roof_cm", "book_period"),
    [("EQ X T +e", 0, 1.84, 0.39), ("EQ Y T +e", 1, 1.45, 0.34)],
)
def test_static_displacements_and_rayleigh_period(
    project, name: str, axis: int, book_roof_cm: float, book_period: float
) -> None:
    result = OpenSeesRunner(project).run(_case(project, name))
    floors = _floor_nodes(project)
    # The supports carry the whole storey force (155.90 t, p. 148).
    supports = [n.id for n in project.nodes if n.is_restrained]
    shear = -sum(float(result.node_reaction[n][-1][axis]) for n in supports) / TONF
    assert shear == pytest.approx(155.90, abs=0.05)
    x = np.array([float(result.node_disp[n][-1][axis]) for n in floors])  # centre of mass, m
    assert np.all(np.diff(x) > 0.0)
    assert x[-1] * 100.0 == pytest.approx(book_roof_cm, rel=0.20)
    weights = np.array([project.node(n).mass[axis] * G for n in floors])
    pattern = next(p for p in project.load_patterns if p.name == name)
    forces = {load.node_id: load.forces[axis] for load in pattern.nodal_loads}
    f = np.array([forces[n] for n in floors])
    period = 2.0 * np.pi * np.sqrt((weights @ x**2) / (G * (f @ x)))
    assert period == pytest.approx(book_period, rel=0.10)


def test_modal_periods_and_participation_of_example_iv(project) -> None:  # type: ignore[no-untyped-def]
    results = {name: OpenSeesRunner(project).run(_case(project, name)) for name in ("RS X", "RS Y")}
    rs_x, rs_y = results["RS X"], results["RS Y"]
    periods = [mode.period for mode in rs_x.modes]
    assert periods[:3] == pytest.approx([0.38, 0.34, 0.31], rel=0.16)
    assert periods[0] > periods[1] > periods[2]  # X, then Y, then torsion, as in Tabla A4-1
    assert rs_x.modes[0].mass_ratio == pytest.approx(0.8238, abs=0.02)
    assert rs_y.modes[1].mass_ratio == pytest.approx(0.8335, abs=0.02)
    assert sum(mode.mass_ratio for mode in rs_x.modes) == pytest.approx(1.0, abs=1e-6)

    weight = sum(n.mass[0] for n in project.nodes) / 1000.0  # tonnes-force
    for result, book in ((rs_x, 126.11), (rs_y, 127.46)):
        shear = np.sqrt(sum((m.effective_mass * m.sa_at_period) ** 2 for m in result.modes))
        shear /= TONF
        assert shear == pytest.approx(book, rel=0.03)
        fundamental = max(result.modes, key=lambda m: m.mass_ratio).period
        minimum = rnc07.modal_base_shear_minimum(0.31, 1.5, 2.0, fundamental, weight)
        assert shear > minimum  # Art. 33 a: no scaling needed, as the example concludes
