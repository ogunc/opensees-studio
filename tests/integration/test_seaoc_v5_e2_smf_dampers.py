"""SEAOC 2012 IBC SSDM Vol. 5, Design Example 2 (SMF with viscous dampers): the program against the manual.

The book values are the manual's (page numbers of Vol. 5). The program does
not implement ASCE 7 Chapter 18; what is compared is what its analyses give
for the frame and dampers the example publishes. See ``docs/validation/seaoc.md``.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

import itertools

from opensees_studio.core.equivalent_lateral import equivalent_lateral_forces
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
FT = 12.0
G_BOOK = 386.4  # in/s², the manual's g

#: Table 2-2 (p. 66): storey forces, 2nd floor to roof, kips.
BOOK_FORCES = (11.0, 29.0, 49.0, 72.0, 97.0, 62.0)
#: Table 2-10 (p. 90): normalized fi, 2nd floor to roof.
FI = {0: (0.057, 0.226, 0.504, 0.893, 1.389, 1.000), 1: (0.090, 0.297, 0.599, 0.988, 1.454, 1.000)}
#: Table 2-11 (p. 90): deflection under fi, 2nd floor to roof, in.
BOOK_DELTA = {
    0: (0.010, 0.030, 0.056, 0.082, 0.104, 0.123),
    1: (0.006, 0.016, 0.027, 0.038, 0.047, 0.054),
}
#: Table 2-11 (Eq. 18.5-5) and p. 90 (the manual's modal analysis), s.
BOOK_RAYLEIGH = {0: 3.12, 1: 2.05}
BOOK_MODAL = {0: 3.14, 1: 2.07}
#: Table 2-12 (p. 91): computed first mode shape, 2nd floor to roof.
BOOK_MODE = (0.09, 0.27, 0.49, 0.71, 0.88, 1.00)
#: Table 2-14 (p. 93): first-mode damping ratio of the dampers.
BOOK_XI = {0: 0.25, 1: 0.12}
#: Table 2-19 (p. 103): design earthquake roof displacement D1D, in.
BOOK_ROOF = {0: 15.0, 1: 12.8}
#: Table 2-21 (p. 104): the largest design storey drift ratio.
BOOK_DRIFT = {0: 0.0198, 1: 0.0168}
WEIGHTS = (1266.0, 1247.0, 1238.0, 1233.0, 1228.0, 614.0)


@pytest.fixture(scope="module")
def building():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "seaoc_v5_e2_smf_dampers.osmodel")
    runner = OpenSeesRunner(project)
    return project, {case.name: runner.run(case) for case in project.analyses}


def _cm(project) -> list[int]:  # type: ignore[no-untyped-def]
    return [n.id for n in project.nodes if n.name.startswith("CM")]


def _floors(project, results, case: str, axis: int) -> list[float]:  # type: ignore[no-untyped-def]
    return [float(np.atleast_2d(results[case].node_disp[n])[-1][axis]) for n in _cm(project)]


def _rayleigh(delta: list[float], fi: tuple[float, ...]) -> float:
    """Eq. 18.5-5 with the manual's weights and g."""
    num = sum(w * d * d for w, d in zip(WEIGHTS, delta, strict=True))
    den = G_BOOK * sum(f * d for f, d in zip(fi, delta, strict=True))
    return 2.0 * math.pi * math.sqrt(num / den)


def test_equivalent_lateral_force_matches_table_2_2() -> None:
    from examples.seaoc_v5_e2_smf_dampers import elf_parameters

    project = load_project(EXAMPLES / "seaoc_v5_e2_smf_dampers.osmodel")
    result = equivalent_lateral_forces(project, 0, elf_parameters())
    assert result.base_shear == pytest.approx(320.0, rel=0.005)  # p. 65
    assert "k = 1.35" in result.notes[0]
    assert [level.force for level in result.levels] == pytest.approx(BOOK_FORCES, abs=1.0)


@pytest.mark.parametrize("axis", [0, 1], ids=["X", "Y"])
def test_p_delta_deflections_match_table_2_11(building, axis: int) -> None:  # type: ignore[no-untyped-def]
    project, results = building
    delta = [d / 100.0 for d in _floors(project, results, f"FI {'XY'[axis]} P-Δ", axis)]
    assert delta == pytest.approx(BOOK_DELTA[axis], rel=0.08, abs=0.001)
    assert _rayleigh(delta, FI[axis]) == pytest.approx(BOOK_RAYLEIGH[axis], rel=0.01)


@pytest.mark.parametrize("axis", [0, 1], ids=["X", "Y"])
def test_first_order_deflections_are_stiffer_than_table_2_11(building, axis: int) -> None:  # type: ignore[no-untyped-def]
    """Without P-Delta the frame is 4 % (Y) to 8 % (X) shorter in period."""
    project, results = building
    delta = [d / 100.0 for d in _floors(project, results, f"FI {'XY'[axis]}", axis)]
    ratio = _rayleigh(delta, FI[axis]) / BOOK_RAYLEIGH[axis]
    assert ratio == pytest.approx(0.92 if axis == 0 else 0.966, abs=0.01)


@pytest.mark.xfail(
    strict=True,
    reason="the program's modal analysis has no geometric (P-Delta) stiffness; the manual's "
    "periods are those of its P-Delta model (the P-Delta Rayleigh period above agrees)",
)
@pytest.mark.parametrize("axis", [0, 1], ids=["X", "Y"])
def test_modal_periods_match_the_manual(building, axis: int) -> None:  # type: ignore[no-untyped-def]
    project, results = building
    modal = results["Modal"]
    t = max(
        (
            float(modal.periods[k - 1])
            for k, shape in modal.mode_shapes.items()
            if abs(shape[_cm(project)[-1]][axis]) > 1e-6
        ),
    )
    assert t == pytest.approx(BOOK_MODAL[axis], rel=0.03)


def test_first_mode_shape_matches_table_2_12(building) -> None:  # type: ignore[no-untyped-def]
    project, results = building
    shape = results["Modal"].mode_shapes[1]
    u = [float(shape[n][0]) for n in _cm(project)]
    assert [v / u[-1] for v in u] == pytest.approx(BOOK_MODE, abs=0.015)


@pytest.mark.parametrize("axis", [0, 1], ids=["X", "Y"])
def test_damper_first_mode_damping_matches_table_2_14(building, axis: int) -> None:  # type: ignore[no-untyped-def]
    """Logarithmic decrement of the roof in free vibration over one period."""
    project, results = building
    roof = results[f"FREE {'XY'[axis]}"].node_disp_history(_cm(project)[-1])[:, axis]
    peak = next(i for i in range(1, len(roof) - 1) if roof[i - 1] < roof[i] >= roof[i + 1])
    decrement = math.log(roof[0] / roof[peak])
    xi = decrement / math.sqrt(4.0 * math.pi**2 + decrement**2)
    assert xi == pytest.approx(BOOK_XI[axis], abs=0.01)


@pytest.mark.xfail(
    strict=True,
    reason="Eq. 18.4-12 takes the linear first mode of Eq. 18.5-3 (Γ1 φroof = 1.48) and the "
    "period of the P-Delta model; the program's spectrum analysis uses the computed modes "
    "(Γ1 φroof = 1.40 X, 1.39 Y) and the first-order periods, 9 to 14 % lower",
)
@pytest.mark.parametrize("axis", [0, 1], ids=["X", "Y"])
def test_design_roof_displacement_matches_table_2_19(building, axis: int) -> None:  # type: ignore[no-untyped-def]
    project, results = building
    roof = float(results[f"RS {'XY'[axis]}"].combined_disp[_cm(project)[-1]][axis])
    assert roof == pytest.approx(BOOK_ROOF[axis], rel=0.05)


@pytest.mark.parametrize("axis", [0, 1], ids=["X", "Y"])
def test_design_roof_displacement_follows_the_computed_mode(building, axis: int) -> None:  # type: ignore[no-untyped-def]
    project, results = building
    roof = float(results[f"RS {'XY'[axis]}"].combined_disp[_cm(project)[-1]][axis])
    assert roof / BOOK_ROOF[axis] == pytest.approx(0.863 if axis == 0 else 0.905, abs=0.01)


@pytest.mark.parametrize("axis", [0, 1], ids=["X", "Y"])
def test_largest_design_drift_ratio_is_close_to_table_2_21(building, axis: int) -> None:  # type: ignore[no-untyped-def]
    """Storey drift from the peak floor displacements (an approximation of the CQC drift)."""
    project, results = building
    floors = [0.0] + [
        float(results[f"RS {'XY'[axis]}"].combined_disp[n][axis]) for n in _cm(project)
    ]
    drift = max(b - a for a, b in itertools.pairwise(floors)) / (12.0 * FT)
    assert drift == pytest.approx(BOOK_DRIFT[axis], rel=0.05)
    assert drift < 0.02


def test_torsion_ratio_under_the_eccentric_force(building) -> None:  # type: ignore[no-untyped-def]
    """δmax / δavg of the roof storey along Y with +5 % eccentricity; the manual has 1.06 (p. 64)."""
    project, results = building
    cm = _cm(project)
    top = np.atleast_2d(results["ELF Y +e"].node_disp[cm[-1]])[-1]
    below = np.atleast_2d(results["ELF Y +e"].node_disp[cm[-2]])[-1]
    d = top - below
    x0 = project.node(cm[-1]).coords[0]
    edges = [d[1] + d[5] * (x - x0) for x in (0.0, 150.0 * FT)]
    ratio = max(abs(e) for e in edges) / (sum(abs(e) for e in edges) / 2.0)
    assert ratio == pytest.approx(1.10, abs=0.01)
    assert ratio < 1.2  # no torsional irregularity, as the manual finds
