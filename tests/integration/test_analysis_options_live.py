"""Every convergence test, algorithm and integrator the case forms offer runs in OpenSees."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    StaticCase,
    TransientCase,
)
from opensees_studio.core.analysis import (
    ALGORITHMS,
    TESTS,
    TRANSIENT_PARAMS,
)
from opensees_studio.core.analysis import test_args as convergence_test_args
from opensees_studio.services.opensees_runner import OpenSeesRunner

P, L, E, I = 10.0, 3.0, 2e8, 1e-4  # noqa: E741


def _cantilever(case) -> Project:  # type: ignore[no-untyped-def]
    return Project(
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True,) * 6),
            Node(id=2, coords=(0.0, 0.0, L), mass=(1.0, 0, 1.0, 0, 0.01, 0)),
        ],
        sections=[ElasticSection(id=1, E=E, A=0.01, Iz=I)],
        elements=[ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1)],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=2, forces=(P, 0, 0, 0, 0, 0))],
            )
        ],
        analyses=[case],
    )


@pytest.mark.parametrize("test", TESTS)
@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_every_test_and_algorithm_gives_the_cantilever_tip(test: str, algorithm: str) -> None:
    if (algorithm, test) == ("SecantNewton", "FixedNumIter"):
        pytest.skip("OpenSees divides by a zero secant update after convergence: NaN")
    if (
        sys.platform == "darwin"
        and algorithm in ("BFGS", "Broyden")
        and test in ("RelativeNormDispIncr", "RelativeEnergyIncr", "RelativeTotalNormDispIncr")
    ):
        pytest.skip("macOS OpenSees 3.8: BFGS/Broyden never meet a relative test (any tolerance)")
    case = StaticCase(id=1, name="s", pattern_ids=[1], algorithm=algorithm, test=test)
    results = OpenSeesRunner(_cantilever(case)).run(case)
    assert float(results.node_disp[2][-1][0]) == pytest.approx(P * L**3 / (3 * E * I), rel=1e-6)


def test_min_unbal_disp_norm_is_a_static_integrator() -> None:
    case = StaticCase(
        id=1, name="s", pattern_ids=[1], integrator="MinUnbalDispNorm", algorithm="Newton"
    )
    results = OpenSeesRunner(_cantilever(case)).run(case)
    assert float(results.node_disp[2][-1][0]) == pytest.approx(P * L**3 / (3 * E * I), rel=1e-6)


@pytest.mark.parametrize("integrator", ["Newmark", "HHT", "GeneralizedAlpha", "TRBDF2"])
def test_transient_integrators_run(integrator: str, tmp_path: Path) -> None:
    params = tuple(v for _n, v in TRANSIENT_PARAMS[integrator]) or (0.5, 0.25)
    case = TransientCase(
        id=1,
        name="t",
        pattern_ids=[1],
        dt=0.001,
        n_steps=20,
        integrator=integrator,
        integrator_params=params[:2],
    )
    results = OpenSeesRunner(_cantilever(case)).run(case, results_dir=tmp_path)
    assert results.n_steps == 20


def _central_difference(algorithm: str, integrator: str = "CentralDifference") -> TransientCase:
    return TransientCase(
        id=1,
        name="explicit",
        pattern_ids=[1],
        dt=2e-4,  # under T/π of the tip rotation (T ≈ 3.8 ms): the explicit step is stable
        n_steps=1000,
        integrator=integrator,
        algorithm=algorithm,
        tolerance=1e-10,
    )


def test_central_difference_with_linear_runs_every_step(tmp_path: Path) -> None:
    """The working combination: every step runs, and the sway follows Newmark's."""

    def peak(integrator: str, algorithm: str, out: Path) -> tuple[int, float]:
        case = _central_difference(algorithm, integrator)
        results = OpenSeesRunner(_cantilever(case)).run(case, results_dir=out)
        sway = [float(row[0]) for row in results.node_disp_history(2)]
        return results.n_steps, max(abs(u) for u in sway)

    steps, explicit = peak("CentralDifference", "Linear", tmp_path / "cd")
    assert steps == 1000
    _, implicit = peak("Newmark", "Newton", tmp_path / "newmark")
    assert explicit == pytest.approx(implicit, rel=1e-2)


def test_central_difference_with_an_iterating_algorithm_stops_before_it_starts(
    tmp_path: Path,
) -> None:
    """Without the refusal OpenSees ran the first step and stopped at the second."""
    case = _central_difference("Newton")
    with pytest.raises(ValueError, match="'explicit': CentralDifference is explicit"):
        OpenSeesRunner(_cantilever(case)).run(case, results_dir=tmp_path)


def test_test_args() -> None:
    assert convergence_test_args("FixedNumIter", 1e-6, 7) == (7,)
    assert convergence_test_args("NormDispOrUnbalance", 1e-6, 7) == (1e-6, 1e-6, 7, 0)
    assert convergence_test_args("NormDispIncr", 1e-6, 7) == (1e-6, 7)


@pytest.mark.parametrize("test", ["NormDispAndUnbalance", "NormDispOrUnbalance"])
def test_the_combined_tests_are_created_with_their_print_flag(
    test: str, capfd: pytest.CaptureFixture[str]
) -> None:
    """OpenSeesPy 3.8.0 refuses both tests without the print flag and runs its default test.

    Without it OpenSees prints "failed to get max iter and print flag" (And) or
    "insufficient arguments" (Or) and the case's tolerance is never used.
    """
    capfd.readouterr()
    case = StaticCase(id=1, name="s", pattern_ids=[1], algorithm="Newton", test=test)
    results = OpenSeesRunner(_cantilever(case)).run(case)
    printed = "".join(capfd.readouterr())
    assert "failed to get" not in printed
    assert "insufficient arguments" not in printed
    assert float(results.node_disp[2][-1][0]) == pytest.approx(P * L**3 / (3 * E * I), rel=1e-6)
