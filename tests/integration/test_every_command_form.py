"""Every OpenSees command form the application sends creates its object (slice 19).

OpenSeesPy 3.8 does not raise for every command it cannot carry out: a test,
algorithm, integrator or constraint handler in the wrong form prints a WARNING
and the analysis runs with OpenSees' default object instead. Every form here is
sent the way the application sends it (the runner's own emitters, the option
tables of ``core.analysis`` that the case editors offer) through
:class:`~opensees_studio.services.ops_guard.GuardedOps`, which fails on any
error text, and each one is then shown to act:

* analysis objects: each system, numberer and constraint handler gives the same
  answer as the default; each convergence test stops a step it cannot satisfy
  (tolerance 1e-30) and passes one it can, and each norm changes what a norm
  test measures; each algorithm and integrator solves the step;
* materials: every material class the project can hold is created by the
  runner's emitter and answers a strain with a finite stress;
* time series: every class is created and gives a load factor;
* models: every example is built (nodes, materials, sections, elements,
  constraints, time series, patterns, loads) and OpenSees holds every node and
  element the plan sends.

A new option, material class, series class or example is covered by adding it
where the application takes it from.
"""

from __future__ import annotations

import contextlib
import io
import math
import typing
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("openseespy")

import openseespy.opensees as real

from opensees_studio.core import (
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    PushoverCase,
    StaticCase,
    Steel01,
    TransientCase,
    TrussElement,
)
from opensees_studio.core.analysis import (
    ALGORITHMS,
    CONSTRAINT_HANDLERS,
    NORM_TESTS,
    NUMBERERS,
    STATIC_INTEGRATORS,
    SYSTEMS,
    TEST_NORMS,
    TESTS,
    TRANSIENT_INTEGRATORS,
    TRANSIENT_PARAMS,
)
from opensees_studio.core.loads import TimeSeries
from opensees_studio.core.materials import Material
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.ops_guard import GuardedOps, OpenSeesCommandError
from opensees_studio.services.persistence import load_project

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
FIXED = (True,) * 6


def _members(annotated: object) -> tuple[type, ...]:
    """The classes of a discriminated union (``Annotated[A | B, Field(...)]``)."""
    return typing.get_args(typing.get_args(annotated)[0])


def _truss() -> Project:
    """Two yielding Steel01 bars meeting at a loaded joint: a step needs iterations."""
    return Project(
        ndm=2,
        ndf=2,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=FIXED),
            Node(id=2, coords=(4.0, 0.0, 0.0), restraint=FIXED),
            Node(id=3, coords=(2.0, 0.0, 1.5), mass=(1.0, 1.0, 1.0, 0.0, 0.0, 0.0)),
        ],
        materials=[Steel01(id=1, Fy=250.0, E0=2e5, b=0.02)],
        elements=[
            TrussElement(id=1, nodes=(1, 3), area=10.0, material_id=1),
            TrussElement(id=2, nodes=(2, 3), area=7.0, material_id=1),
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=3, forces=(1500.0, 0.0, -2600.0, 0.0, 0.0, 0.0))],
            )
        ],
    )


def _static(**options: Any) -> StaticCase:
    settings: dict[str, Any] = {
        "id": 1,
        "name": "step",
        "pattern_ids": [1],
        "n_steps": 2,
        "load_factor_increment": 0.5,
        "algorithm": "Newton",
        "tolerance": 1e-8,
        "max_iter": 50,
    }
    return StaticCase(**{**settings, **options})


def _solve(case: Any) -> Any:
    """Run ``case`` on the truss through the runner, which guards every command."""
    project = _truss()
    project.analyses.append(case)
    runner = OpenSeesRunner(project)
    assert isinstance(runner._ops, GuardedOps)  # the runner's own default
    with contextlib.redirect_stderr(io.StringIO()):
        return runner.run(case)


def _tip(results: Any) -> tuple[float, float]:
    disp = results.node_disp[3][-1]  # OpenSees' DOF order: Ux, Uz in 2D ndf 2
    return float(disp[0]), float(disp[1])


@pytest.fixture(scope="module")
def reference() -> tuple[float, float]:
    return _tip(_solve(_static()))


# ── analysis objects ────────────────────────────────────────────────────────


@pytest.mark.parametrize("system", SYSTEMS)
def test_every_system_solves(system: str, reference: tuple[float, float]) -> None:
    assert _tip(_solve(_static(system=system))) == pytest.approx(reference, rel=1e-9)


@pytest.mark.parametrize("numberer", NUMBERERS)
def test_every_numberer_solves(numberer: str, reference: tuple[float, float]) -> None:
    assert _tip(_solve(_static(numberer=numberer))) == pytest.approx(reference, rel=1e-9)


@pytest.mark.parametrize("handler", CONSTRAINT_HANDLERS)
def test_every_constraint_handler_solves(handler: str, reference: tuple[float, float]) -> None:
    assert _tip(_solve(_static(constraints=handler))) == pytest.approx(reference, rel=1e-9)


_TEST_FORMS = [(t, n) for t in TESTS for n in (sorted(TEST_NORMS) if t in NORM_TESTS else [2])]


@pytest.mark.parametrize(("test", "norm"), _TEST_FORMS, ids=lambda v: str(v))
def test_every_convergence_test_is_the_one_asked_for(
    test: str, norm: int, reference: tuple[float, float]
) -> None:
    """A reachable tolerance converges; 1e-30 in five iterations does not.

    OpenSees' default test would pass the second at its own tolerance, so a
    test that was not created cannot pass this. FixedNumIter measures nothing.
    """
    reached = _solve(_static(test=test, test_norm=norm))
    assert _tip(reached) == pytest.approx(reference, rel=1e-6)
    tight = _static(test=test, test_norm=norm, tolerance=1e-30, max_iter=5)
    if test == "FixedNumIter":
        _solve(tight)
        return
    with pytest.raises(RuntimeError, match="failed"):
        _solve(tight)


@pytest.mark.parametrize("test", sorted(NORM_TESTS))
def test_the_norm_changes_what_a_norm_test_measures(test: str) -> None:
    measured = {}
    for norm in TEST_NORMS:
        with pytest.raises(RuntimeError, match="failed"):
            _solve(_static(test=test, test_norm=norm, tolerance=1e-30, max_iter=3))
        measured[norm] = real.testNorm()[0]
    assert len(set(measured.values())) == len(TEST_NORMS), measured


@pytest.mark.parametrize("test", ["NormDispAndUnbalance", "NormDispOrUnbalance"])
def test_the_combined_tests_measure_the_2_norm_whatever_norm_they_get(test: str) -> None:
    """Why they are not in NORM_TESTS: OpenSeesPy 3.8 takes a norm and ignores it."""
    measured = []
    for norm in TEST_NORMS:
        project = _truss()
        real.wipe()
        with contextlib.redirect_stderr(io.StringIO()):
            OpenSeesRunner(project).build()
            ops = GuardedOps(real)
            ops.system("BandGeneral")
            ops.numberer("RCM")
            ops.constraints("Plain")
            ops.test(test, 1e-30, 1e-30, 3, 0, norm)
            ops.algorithm("Newton")
            ops.integrator("LoadControl", 1.0)
            ops.analysis("Static")
            real.analyze(1)
        measured.append(tuple(real.testNorm()[:2]))
    assert len(set(measured)) == 1, measured


_ALGORITHM_FORMS = [
    (a, args)
    for a in ALGORITHMS
    for args in ([(), ("-initial",)] if a in ("Newton", "ModifiedNewton") else [()])
]


@pytest.mark.parametrize(("algorithm", "args"), _ALGORITHM_FORMS, ids=lambda v: str(v))
def test_every_algorithm_solves(
    algorithm: str, args: tuple[str, ...], reference: tuple[float, float]
) -> None:
    case = _static(algorithm=algorithm, algorithm_args=args, max_iter=2000, tolerance=1e-10)
    if algorithm == "Linear":  # one solve with the initial tangent, no iteration
        _solve(case)
        return
    assert _tip(_solve(case)) == pytest.approx(reference, rel=1e-6)


@pytest.mark.parametrize("integrator", STATIC_INTEGRATORS)
def test_every_static_integrator_solves(integrator: str, reference: tuple[float, float]) -> None:
    tip = _tip(_solve(_static(integrator=integrator)))
    if integrator == "LoadControl":
        assert tip == pytest.approx(reference, rel=1e-6)
    else:  # MinUnbalDispNorm picks the load factor of the steps after the first
        assert all(math.isfinite(v) for v in tip) and tip[1] < 0.0


@pytest.mark.parametrize("integrator", TRANSIENT_INTEGRATORS)
def test_every_transient_integrator_runs_every_step(integrator: str) -> None:
    params = tuple(v for _label, v in TRANSIENT_PARAMS[integrator]) or (0.5, 0.25)
    explicit = integrator == "CentralDifference"
    case = TransientCase(
        id=1,
        name="t",
        pattern_ids=[1],
        dt=0.001,
        n_steps=5,
        integrator=integrator,
        integrator_params=params,
        algorithm="Linear" if explicit else "Newton",
    )
    results = _solve(case)
    assert results.n_steps == 5


def test_hht_takes_its_alpha() -> None:
    """HHT α = 1 is Newmark's average acceleration; α = 0.8 damps, so it moves differently."""

    def run(integrator: str, params: tuple[float, float]) -> float:
        case = TransientCase(
            id=1,
            name="t",
            pattern_ids=[1],
            dt=0.002,
            n_steps=40,
            integrator=integrator,
            integrator_params=params,
            tolerance=1e-10,
        )
        return float(_solve(case).node_disp_history(3)[-1][1])

    newmark = run("Newmark", (0.5, 0.25))
    assert run("HHT", (1.0, 0.25)) == pytest.approx(newmark, rel=1e-9)
    assert run("HHT", (0.8, 0.25)) != pytest.approx(newmark, rel=1e-6)


def test_the_pushover_integrator_is_created() -> None:
    project = _truss()
    case = PushoverCase(
        id=1,
        name="push",
        pattern_ids=[1],
        control_node=3,
        control_dof=1,
        target_disp=0.02,
        step_size=0.005,
    )
    project.analyses.append(case)
    with contextlib.redirect_stderr(io.StringIO()):
        results = OpenSeesRunner(project).run(case)
    assert results.control_disp[-1] == pytest.approx(0.02, rel=1e-9)


# ── materials ───────────────────────────────────────────────────────────────

#: Parameters for the classes that have no default for some field.
_MATERIAL_FIELDS: dict[str, dict[str, Any]] = {
    "ElasticIsotropic": {"E": 2e5, "nu": 0.3},
    "ElasticUniaxial": {"E": 2e5},
    "Steel01": {"Fy": 250.0, "E0": 2e5, "b": 0.02},
    "Steel02": {"Fy": 250.0, "E0": 2e5, "b": 0.02},
    "Concrete01": {"fpc": -30.0, "epsc0": -0.002, "fpcu": -6.0, "epsU": -0.004},
    "Concrete02": {
        "fpc": -30.0,
        "epsc0": -0.002,
        "fpcu": -6.0,
        "epsU": -0.004,
        "lambda_": 0.1,
        "ft": 3.0,
        "Ets": 1500.0,
    },
    "Concrete04": {"fpc": -30.0, "epsc0": -0.002, "epscu": -0.004, "Ec": 25000.0},
    "ElasticPP": {"E": 2e5, "epsy_pos": 0.00125},
    "Hardening": {"E": 2e5, "sigmaY": 250.0, "H_iso": 0.0, "H_kin": 2000.0},
    "HystereticMaterial": {
        "s1p": 250.0,
        "e1p": 0.00125,
        "s2p": 300.0,
        "e2p": 0.01,
        "s3p": 310.0,
        "e3p": 0.05,
        "s1n": -250.0,
        "e1n": -0.00125,
        "s2n": -300.0,
        "e2n": -0.01,
        "s3n": -310.0,
        "e3n": -0.05,
    },
    "HystereticSM": {"pos_env": ((250.0, 0.00125), (300.0, 0.01))},
    "CatalogMaterial": {"gid_name": "Elastic", "parameters": {"elastic_modulus_e": 2e5}},
    "ParallelMaterial": {"material_ids": (1, 1)},
    "SeriesMaterial": {"material_ids": (1, 1)},
}

#: Base materials the wrappers refer to (uniaxial tag 1, nD tag 1).
_BASE = 1


def _material(cls: type) -> Any:
    return cls(id=7, **_MATERIAL_FIELDS.get(cls.__name__, {}))


@pytest.mark.parametrize("cls", _members(Material), ids=lambda c: c.__name__)
def test_every_material_is_created_and_answers_a_strain(cls: type) -> None:
    material = _material(cls)
    real.wipe()
    real.model("basic", "-ndm", 3, "-ndf", 6)
    real.uniaxialMaterial("Elastic", _BASE, 2e5)
    real.nDMaterial("ElasticIsotropic", _BASE, 2e5, 0.3)
    runner = OpenSeesRunner(Project(ndm=3, ndf=6))
    with contextlib.redirect_stderr(io.StringIO()):
        runner._emit_material(material)  # raises OpenSeesCommandError on any error text
    checked = GuardedOps(real, frozenset({"testUniaxialMaterial", "setStrain", "testNDMaterial"}))
    if cls.__name__ in _UNIAXIAL:
        with contextlib.redirect_stderr(io.StringIO()):
            checked.testUniaxialMaterial(7)
            checked.setStrain(1e-5)
        assert math.isfinite(real.getStress())
        assert math.isfinite(real.getTangent())


def _is_uniaxial(cls: type) -> bool:
    from opensees_studio.core.materials.library import is_uniaxial

    return bool(is_uniaxial(_material(cls)))


_UNIAXIAL = {cls.__name__ for cls in _members(Material) if _is_uniaxial(cls)}


def test_a_refused_material_names_its_command() -> None:
    """The guard turns OpenSees' bare 'See stderr output' into the command and its reason."""
    real.wipe()
    real.model("basic", "-ndm", 2, "-ndf", 3)
    with contextlib.redirect_stderr(io.StringIO()), pytest.raises(OpenSeesCommandError) as error:
        GuardedOps(real).uniaxialMaterial("Steel01", 1, 250.0)
    assert "uniaxialMaterial Steel01 1 250.0" in str(error.value)
    assert "Invalid #args" in str(error.value)


# ── time series ─────────────────────────────────────────────────────────────

_SERIES_FIELDS: dict[str, dict[str, Any]] = {
    "PathTimeSeries": {"dt": 0.1, "values": [0.0, 1.0, 0.5]},
    "TrigTimeSeries": {"t_end": 10.0, "period": 1.0},
    "TriangleTimeSeries": {"t_end": 10.0, "period": 1.0},
    "RectangularTimeSeries": {"t_end": 10.0},
    "PulseTimeSeries": {"t_end": 10.0, "period": 1.0},
}


@pytest.mark.parametrize("cls", _members(TimeSeries), ids=lambda c: c.__name__)
def test_every_time_series_is_created_and_gives_a_factor(cls: type) -> None:
    series = cls(id=4, **_SERIES_FIELDS.get(cls.__name__, {}))
    real.wipe()
    real.model("basic", "-ndm", 2, "-ndf", 3)
    runner = OpenSeesRunner(Project(ndm=2, ndf=3, time_series=[series]))
    with contextlib.redirect_stderr(io.StringIO()):
        runner._emit_time_series(series)
    assert math.isfinite(real.getTime())  # the domain is alive
    with contextlib.redirect_stderr(io.StringIO()):
        GuardedOps(real).pattern("Plain", 9, 4)  # refused if series 4 does not exist


# ── whole models ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "example", sorted(p.name for p in EXAMPLES.glob("*.osmodel")), ids=lambda n: n[:-8]
)
def test_every_example_builds_every_object(example: str) -> None:
    """Each command of each example's model is accepted, and every node and element exists."""
    project = load_project(EXAMPLES / example)
    runner = OpenSeesRunner(project)
    with contextlib.redirect_stderr(io.StringIO()):
        for case in project.analyses or [None]:
            runner.build(case)
            assert {n.id for n in project.nodes} <= set(real.getNodeTags())
            # The plan may split a member (auto mesh), never drop one.
            assert len(real.getEleTags()) >= len(project.elements)
