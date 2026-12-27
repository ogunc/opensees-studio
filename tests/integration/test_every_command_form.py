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

import numpy as np
import pytest

pytest.importorskip("openseespy")

import openseespy.opensees as real

from opensees_studio.core import (
    AggregatorDOF,
    BeamWithHingesElement,
    BrickElement,
    CircularPatch,
    Concrete01,
    CorotTrussElement,
    CoulombFriction,
    DispBeamColumn,
    ElasticBeamColumn,
    ElasticIsotropic,
    ElasticMembranePlateSection,
    ElasticSection,
    ElasticUniaxial,
    ElastomericBearingBoucWenElement,
    ElastomericBearingPlasticityElement,
    EndRelease,
    FiberSection,
    Fibre,
    FlatSliderBearingElement,
    FloorLoad,
    ForceBeamColumn,
    FrameEndOffsets,
    FrameReleases,
    ImposedDisplacement,
    ImposedSupportMotionPattern,
    LayeredShellSection,
    LinearTimeSeries,
    MVLEMElement,
    NodalLoad,
    Node,
    NonprismaticSection,
    NonprismaticSegment,
    PathTimeSeries,
    PlainLoadPattern,
    PlateFiberMaterial,
    PlateFiberSection,
    PointElementLoad,
    Project,
    PushoverCase,
    QuadElement,
    QuadPatch,
    RectangularPatch,
    SectionAggregator,
    ShellDKGQElement,
    ShellDKGTElement,
    ShellLayer,
    ShellMITC4Element,
    ShellNLDKGQElement,
    ShellNLDKGTElement,
    SingleFPBearingElement,
    StaticCase,
    Steel01,
    StraightLayer,
    SurfaceLoad,
    TemperatureLoad,
    TendonLoad,
    TransientCase,
    TrapezoidalElementLoad,
    Tri31Element,
    TripleFrictionPendulumElement,
    TrussElement,
    TwoNodeLinkElement,
    UniformElementLoad,
    UniformExcitationPattern,
    VelDependentFriction,
    VelNormalFrcDepFriction,
    ZeroLengthElement,
    ZeroLengthSectionElement,
    wall_fibres,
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
from opensees_studio.services.nonprismatic import materialize_nonprismatic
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


# ── elements, sections and load patterns ────────────────────────────────────
#
# Every element, section and load pattern class a project can hold, in every
# form that changes the command the runner sends: the geometric transformation,
# the integration rule, the quad variant and behaviour, 2D and 3D devices with
# each friction model, each fibre patch and layer kind, each load kind of a plain
# pattern and the optional series of a uniform excitation. Each model is built
# and run through the runner's guard, every element must exist in OpenSees, and
# the step must move the model: a form OpenSees refused, or took with values of
# its own, cannot pass.

Model = typing.Callable[[], Project]
STEEL = 1  # Steel01, the fibre and truss material of the frame models


def _step_case() -> StaticCase:
    return StaticCase(
        id=1,
        name="step",
        pattern_ids=[1],
        n_steps=2,
        load_factor_increment=0.5,
        algorithm="Newton",
        tolerance=1e-8,
        max_iter=100,
    )


def _elastic(sid: int = 1, scale: float = 1.0) -> ElasticSection:
    return ElasticSection(
        id=sid, E=2e8, A=0.01 * scale, Iz=1e-4 * scale, Iy=1e-4 * scale, G=8e7, J=2e-4 * scale
    )


def _fibres(sid: int = 2, **extra: Any) -> FiberSection:
    values: dict[str, Any] = {
        "GJ": 1e4,
        "patches": [
            RectangularPatch(
                material_id=STEEL, n_fib_y=8, n_fib_z=2, y_i=-0.15, z_i=-0.1, y_j=0.15, z_j=0.1
            )
        ],
        "layers": [
            StraightLayer(
                material_id=STEEL,
                n_bars=3,
                bar_area=3e-4,
                y_start=0.12,
                z_start=-0.08,
                y_end=0.12,
                z_end=0.08,
            )
        ],
    }
    return FiberSection(id=sid, **{**values, **extra})


def _steel() -> list[Any]:
    return [Steel01(id=STEEL, Fy=4e5, E0=2e8, b=0.02)]


def _column(
    elements: list[Any],
    *,
    ndm: int = 3,
    sections: list[Any] | None = None,
    materials: list[Any] | None = None,
    load: tuple[float, ...] = (5.0, 3.0, -2.0, 0.0, 0.0, 0.0),
    top: tuple[bool, ...] = (False,) * 6,
    height: float = 3.0,
    **project: Any,
) -> Project:
    """Node 1 fixed at the base, node 2 ``height`` above it carrying ``load``."""
    return Project(
        ndm=ndm,
        ndf=6 if ndm == 3 else 3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=FIXED),
            Node(id=2, coords=(0.0, 0.0, height), restraint=top, mass=(1.0,) * 6),
        ],
        materials=_steel() if materials is None else materials,
        sections=[_elastic(), _fibres()] if sections is None else sections,
        elements=elements,
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1, time_series_id=1, nodal_loads=[NodalLoad(node_id=2, forces=load)]
            )
        ],
        **project,
    )


def _frame_models() -> dict[str, Model]:
    models: dict[str, Model] = {}
    axial_only = (True, True, False, True, True, True)
    for ndm in (2, 3):
        for cls in (ElasticBeamColumn, ForceBeamColumn, DispBeamColumn):
            for transf in ("Linear", "PDelta", "Corotational"):
                models[f"{cls.__name__}-{ndm}D-{transf}"] = lambda cls=cls, ndm=ndm, transf=transf: (
                    _column([cls(id=1, nodes=(1, 2), section_id=1, geom_transf=transf)], ndm=ndm)
                )
        for cls in (ForceBeamColumn, DispBeamColumn):
            for rule in ("Lobatto", "Legendre", "NewtonCotes", "Radau", "Trapezoidal"):
                models[f"{cls.__name__}-{ndm}D-{rule}"] = lambda cls=cls, ndm=ndm, rule=rule: (
                    _column([cls(id=1, nodes=(1, 2), section_id=2, integration=rule)], ndm=ndm)
                )
        models[f"BeamWithHinges-{ndm}D"] = lambda ndm=ndm: _column(
            [
                BeamWithHingesElement(
                    id=1,
                    nodes=(1, 2),
                    section_i_id=2,
                    section_j_id=2,
                    lp_i=0.3,
                    lp_j=0.3,
                    E=2e8,
                    A=0.01,
                    Iz=1e-4,
                    Iy=1e-4,
                    G=8e7,
                    J=2e-4,
                )
            ],
            ndm=ndm,
        )
        models[f"ElasticBeamColumn-{ndm}D-releases-offsets"] = lambda ndm=ndm: _column(
            [
                ElasticBeamColumn(
                    id=1,
                    nodes=(1, 2),
                    section_id=1,
                    releases=FrameReleases(
                        j=EndRelease(released=("M2", "M3") if ndm == 3 else ("M3",))
                    ),
                    end_offsets=FrameEndOffsets(length_i=0.2, length_j=0.1),
                )
            ],
            ndm=ndm,
            load=(0.0, 0.0, -5.0, 0.0, 0.0, 0.0),
            top=(True, True, False, True, True, True)
            if ndm == 3
            else (True,) + (False,) * 3 + (True, False),
        )
        models[f"ElasticBeamColumn-{ndm}D-tension-only"] = lambda ndm=ndm: _column(
            [ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1, tension_only=True)],
            ndm=ndm,
            load=(0.0, 0.0, 5.0, 0.0, 0.0, 0.0),
            top=axial_only,
        )
        for cls in (TrussElement, CorotTrussElement):
            models[f"{cls.__name__}-{ndm}D"] = lambda cls=cls, ndm=ndm: _column(
                [cls(id=1, nodes=(1, 2), area=0.01, material_id=STEEL)],
                ndm=ndm,
                load=(0.0, 0.0, -5.0, 0.0, 0.0, 0.0),
                top=axial_only,
            )
    return models


_FIBRE_FORMS: dict[str, typing.Callable[[], FiberSection]] = {
    "rect-patch-and-layer": _fibres,
    "circ-patch": lambda: _fibres(
        patches=[CircularPatch(material_id=STEEL, n_fib_circ=12, n_fib_rad=3, r_outer=0.2)],
        layers=[],
    ),
    "quad-patch": lambda: _fibres(
        patches=[
            QuadPatch(
                material_id=STEEL,
                n_fib_ij=6,
                n_fib_jk=2,
                y_i=-0.15,
                z_i=-0.1,
                y_j=0.15,
                z_j=-0.1,
                y_k=0.15,
                z_k=0.1,
                y_l=-0.15,
                z_l=0.1,
            )
        ],
        layers=[],
    ),
    "fibres": lambda: _fibres(
        patches=[],
        layers=[],
        fibres=[
            Fibre(y=y, z=z, area=2.5e-3, material_id=STEEL)
            for y in (-0.1, 0.1)
            for z in (-0.1, 0.1)
        ],
    ),
    "no-GJ": lambda: _fibres(GJ=None),
}


def _materialized(elements: list[Any], **values: Any) -> Project:
    """A nonprismatic member as the application writes it: split into elastic pieces."""
    project = _column(elements, **values)
    materialize_nonprismatic(project)
    assert len(project.elements) > 1
    return project


def _section_models() -> dict[str, Model]:
    models: dict[str, Model] = {}
    for ndm in (2, 3):
        for form, section in _FIBRE_FORMS.items():
            if form == "no-GJ" and ndm == 3:  # refused before OpenSees: no torsion in 3D
                continue
            models[f"FiberSection-{ndm}D-{form}"] = lambda ndm=ndm, section=section: _column(
                [ForceBeamColumn(id=1, nodes=(1, 2), section_id=2)], ndm=ndm, sections=[section()]
            )
        shears = (("Vy", 5),) if ndm == 2 else (("Vy", 5), ("Vz", 5))
        models[f"SectionAggregator-{ndm}D-on-a-section"] = lambda ndm=ndm, shears=shears: _column(
            [ForceBeamColumn(id=1, nodes=(1, 2), section_id=3)],
            ndm=ndm,
            sections=[
                _fibres(),
                SectionAggregator(
                    id=3,
                    section_id=2,
                    pairings=[AggregatorDOF(material_id=m, dof=d) for d, m in shears],
                ),
            ],
            materials=[*_steel(), ElasticUniaxial(id=5, E=1e6)],
        )
        whole = (("P", 7), ("Mz", 8)) if ndm == 2 else (("P", 7), ("Mz", 8), ("My", 8), ("T", 8))
        models[f"SectionAggregator-{ndm}D-alone"] = lambda ndm=ndm, whole=whole: _column(
            [ForceBeamColumn(id=1, nodes=(1, 2), section_id=3)],
            ndm=ndm,
            sections=[
                SectionAggregator(
                    id=3, pairings=[AggregatorDOF(material_id=m, dof=d) for d, m in whole]
                )
            ],
            materials=[ElasticUniaxial(id=7, E=2e6), ElasticUniaxial(id=8, E=2e4)],
        )
        for variation in ("linear", "parabolic", "cubic"):
            models[f"NonprismaticSection-{ndm}D-{variation}"] = (
                lambda ndm=ndm, variation=variation: _materialized(
                    [ElasticBeamColumn(id=1, nodes=(1, 2), section_id=3)],
                    ndm=ndm,
                    sections=[
                        _elastic(1),
                        _elastic(2, scale=3.0),
                        NonprismaticSection(
                            id=3,
                            segments=[
                                NonprismaticSegment(
                                    start_section_id=1,
                                    end_section_id=2,
                                    length=1.0,
                                    variation=variation,
                                )
                            ],
                        ),
                    ],
                )
            )
    return models


_FRICTION: dict[str, typing.Callable[[], Any]] = {
    "Coulomb": lambda: CoulombFriction(id=1, mu=0.1),
    "VelDependent": lambda: VelDependentFriction(id=1, mu_slow=0.05, mu_fast=0.1, trans_rate=1.0),
    "VelNormalFrcDep": lambda: VelNormalFrcDepFriction(
        id=1, a_slow=0.05, n_slow=1.0, a_fast=0.1, n_fast=1.0, max_mu_fact=2.0
    ),
}


def _device(
    element: Any, ndm: int, *, pressed: bool = False, held: tuple[bool, ...] = (), **project: Any
) -> Project:
    """A zero-length device: node 2 on node 1, its rotations held, pushed (and pressed)."""
    held = held or ((False,) * 3 + (True,) * 3 if ndm == 3 else (False,) * 4 + (True, False))
    built = _column(
        [element],
        ndm=ndm,
        materials=project.pop(
            "materials", [ElasticUniaxial(id=1, E=1e7), ElasticUniaxial(id=2, E=1e3)]
        ),
        sections=project.pop("sections", []),
        # Along X only: BoucWen 3D does not converge pushed along X and Y at once here.
        load=(0.2, 0.0, -100.0 if pressed else 0.0, 0.0, 0.0, 0.0),
        top=held,
        height=0.0,
        **project,
    )
    return built


def _bearing(cls: type, ndm: int, **values: Any) -> Any:
    torsion = {"t_material_id": 2, "my_material_id": 2} if ndm == 3 else {}
    return cls(id=1, nodes=(1, 2), p_material_id=1, mz_material_id=2, **torsion, **values)


def _device_models() -> dict[str, Model]:
    models: dict[str, Model] = {}
    for ndm in (2, 3):
        for cls in (ElastomericBearingPlasticityElement, ElastomericBearingBoucWenElement):
            models[f"{cls.__name__}-{ndm}D"] = lambda cls=cls, ndm=ndm: _device(
                _bearing(cls, ndm, k_init=100.0, qd=1.0, alpha1=0.05), ndm
            )
        for cls, extra in (
            (FlatSliderBearingElement, {}),
            (SingleFPBearingElement, {"r_eff": 2.0}),
        ):
            for name, friction in _FRICTION.items():
                models[f"{cls.__name__}-{ndm}D-{name}"] = (
                    lambda cls=cls, ndm=ndm, friction=friction, extra=extra: _device(
                        _bearing(cls, ndm, friction_model_id=1, k_init=100.0, **extra),
                        ndm,
                        pressed=True,
                        friction_models=[friction()],
                    )
                )
        dirs = (1, 2, 3) if ndm == 3 else (1, 2)
        for orient in (None, (1.0, 0.0, 0.0, 0.0, 1.0, 0.0)):
            models[f"TwoNodeLink-{ndm}D-orient-{orient is not None}"] = (
                lambda ndm=ndm, dirs=dirs, orient=orient: _device(
                    TwoNodeLinkElement(
                        id=1, nodes=(1, 2), material_ids=(1,) * len(dirs), dirs=dirs, orient=orient
                    ),
                    ndm,
                )
            )
        models[f"ZeroLength-{ndm}D"] = lambda ndm=ndm, dirs=dirs: _device(
            ZeroLengthElement(id=1, nodes=(1, 2), material_ids=(1,) * len(dirs), dofs=dirs), ndm
        )
        models[f"ZeroLengthSection-{ndm}D"] = lambda ndm=ndm: _device(
            ZeroLengthSectionElement(id=1, nodes=(1, 2), section_id=1),
            ndm,
            held=(False, True, True, False, False, False),  # x axial, rotations on the section
            materials=[],
            sections=[_elastic()],
        )
    models["TripleFrictionPendulum-3D"] = lambda: _device(
        TripleFrictionPendulumElement(
            id=1,
            nodes=(1, 2),
            friction_model_ids=(1, 2, 3),
            vertical_material_id=1,
            rot_z_material_id=2,
            rot_x_material_id=2,
            rot_y_material_id=2,
            L1=0.36,
            L2=2.1,
            L3=2.1,
            d1=0.05,
            d2=0.4,
            d3=0.4,
            W=100.0,
        ),
        3,
        friction_models=[
            CoulombFriction(id=i, mu=mu) for i, mu in ((1, 0.012), (2, 0.052), (3, 0.12))
        ],
    )
    return models


def _plate(cls: type, section: Any, materials: list[Any]) -> Project:
    """A plate of one quad (or two triangles) on one fixed edge, loaded at the other."""
    corners = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
    triangles = cls in (ShellDKGTElement, ShellNLDKGTElement)
    return Project(
        ndm=3,
        ndf=6,
        nodes=[
            Node(id=k + 1, coords=(x, y, 0.0), restraint=FIXED if y == 0.0 else (False,) * 6)
            for k, (x, y) in enumerate(corners)
        ],
        materials=materials,
        sections=[section],
        elements=[
            cls(id=1, nodes=(1, 2, 3), section_id=1),
            cls(id=2, nodes=(1, 3, 4), section_id=1),
        ]
        if triangles
        else [cls(id=1, nodes=(1, 2, 3, 4), section_id=1)],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(node_id=n, forces=(0.0, 0.0, -1.0, 0.0, 0.0, 0.0)) for n in (3, 4)
                ],
                surface_loads=[SurfaceLoad(element_id=1, value=-2.0)],
            )
        ],
    )


def _concrete_plate() -> list[Any]:
    return [ElasticIsotropic(id=1, E=2e7, nu=0.2), PlateFiberMaterial(id=2, material_id=1)]


_SHELL_SECTIONS: dict[str, typing.Callable[[], tuple[Any, list[Any]]]] = {
    "ElasticMembranePlate": lambda: (ElasticMembranePlateSection(id=1, E=2e7, nu=0.2, h=0.2), []),
    "LayeredShell": lambda: (
        LayeredShellSection(id=1, layers=[ShellLayer(material_id=2, thickness=0.05)] * 4),
        _concrete_plate(),
    ),
    "PlateFiber": lambda: (PlateFiberSection(id=1, material_id=1, h=0.2), _concrete_plate()[:1]),
}

_SHELLS = (
    ShellMITC4Element,
    ShellDKGQElement,
    ShellNLDKGQElement,
    ShellDKGTElement,
    ShellNLDKGTElement,
)


def _quad(variant: str, behaviour: str) -> Project:
    corners = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
    return Project(
        ndm=2,
        ndf=2,
        nodes=[
            Node(id=k + 1, coords=(x, 0.0, z), restraint=FIXED if z == 0.0 else (False,) * 6)
            for k, (x, z) in enumerate(corners)
        ],
        materials=[ElasticIsotropic(id=1, E=2e7, nu=0.2)],
        elements=[
            QuadElement(
                id=1,
                nodes=(1, 2, 3, 4),
                thickness=0.2,
                material_id=1,
                variant=variant,  # type: ignore[arg-type]
                behaviour=behaviour,  # type: ignore[arg-type]
            )
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=3, forces=(5.0, 0.0, -1.0, 0.0, 0.0, 0.0))],
            )
        ],
    )


def _tri31() -> Project:
    project = _quad("quad", "PlaneStrain2D")
    project.elements = [
        Tri31Element(id=1, nodes=(1, 2, 3), thickness=0.2, material_id=1),
        Tri31Element(id=2, nodes=(1, 3, 4), thickness=0.2, material_id=1),
    ]
    return project


def _brick(variant: str) -> Project:
    corners = [(x, y, z) for z in (0.0, 1.0) for y in (0.0, 1.0) for x in (0.0, 1.0)]
    order = (1, 2, 4, 3, 5, 6, 8, 7)
    return Project(
        ndm=3,
        ndf=3,
        nodes=[
            Node(id=k + 1, coords=c, restraint=FIXED if c[2] == 0.0 else (False,) * 6)
            for k, c in enumerate(corners)
        ],
        materials=[ElasticIsotropic(id=1, E=2e7, nu=0.2)],
        elements=[
            BrickElement(id=1, nodes=order, material_id=1, variant=variant)  # type: ignore[arg-type]
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(node_id=n, forces=(5.0, 0.0, -1.0, 0.0, 0.0, 0.0))
                    for n in (5, 6, 7, 8)
                ],
            )
        ],
    )


def _wall() -> Project:
    widths, ratios = wall_fibres(1.0, 4, web_ratio=0.003)
    return _column(
        [
            MVLEMElement(
                id=1,
                nodes=(1, 2),
                thicknesses=(0.2,) * 4,
                widths=widths,
                steel_ratios=ratios,
                concrete_material_ids=(3,) * 4,
                steel_material_ids=(STEEL,) * 4,
                shear_material_id=4,
            )
        ],
        ndm=2,
        sections=[],
        materials=[
            *_steel(),
            Concrete01(id=3, fpc=-3e4, epsc0=-0.002, fpcu=-6e3, epsU=-0.004),
            ElasticUniaxial(id=4, E=1e7),
        ],
        load=(5.0, 0.0, -50.0, 0.0, 0.0, 0.0),
    )


def _all_models() -> dict[str, Model]:
    models = {**_frame_models(), **_section_models(), **_device_models()}
    for cls in _SHELLS:
        for name, section in _SHELL_SECTIONS.items():
            models[f"{cls.__name__}-{name}"] = lambda cls=cls, section=section: _plate(
                cls, *section()
            )
    for variant in ("quad", "bbarQuad", "enhancedQuad"):
        for behaviour in ("PlaneStress2D", "PlaneStrain2D"):
            models[f"QuadElement-{variant}-{behaviour}"] = lambda v=variant, b=behaviour: _quad(
                v, b
            )
    models["MVLEM-2D"] = _wall
    models["Tri31-PlaneStrain2D"] = _tri31
    for variant in ("stdBrick", "bbarBrick", "SSPbrick"):
        models[f"Brick-{variant}"] = lambda v=variant: _brick(v)
    return models


_MODELS = _all_models()


def _run_step(project: Project) -> Any:
    case = _step_case()
    project.analyses.append(case)
    runner = OpenSeesRunner(project)
    assert isinstance(runner._ops, GuardedOps)
    with contextlib.redirect_stderr(io.StringIO()):
        results = runner.run(case)
    assert {e.id for e in project.elements} <= set(real.getEleTags()) or len(
        real.getEleTags()
    ) >= len(project.elements)
    return results


def _moved(results: Any) -> float:
    final = [np.asarray(history[-1], dtype=float) for history in results.node_disp.values()]
    assert all(np.isfinite(d).all() for d in final)
    return max(float(np.abs(d).max()) for d in final)


@pytest.mark.parametrize("name", sorted(_MODELS))
def test_every_element_and_section_form_is_created_and_acts(name: str) -> None:
    assert _moved(_run_step(_MODELS[name]())) > 0.0


def test_every_element_and_section_class_is_covered() -> None:
    """A class added to the project's unions must be added to the models above."""
    covered = " ".join(_MODELS)
    for field in ("elements", "sections"):
        union = typing.get_args(Project.model_fields[field].annotation)[0]
        for cls in _members(union):
            stem = cls.__name__.removesuffix("Element").removesuffix("Section")
            assert stem in covered, cls.__name__
    for cls in _members(typing.get_args(Project.model_fields["friction_models"].annotation)[0]):
        assert cls.__name__.removesuffix("Friction") in covered, cls.__name__


# ── load patterns ───────────────────────────────────────────────────────────


def _beam_frame(ndm: int, cls: type, loads: dict[str, Any]) -> Project:
    """A propped beam along X: every element load acts on member 1."""
    project = Project(
        ndm=ndm,
        ndf=6 if ndm == 3 else 3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=FIXED),
            Node(id=2, coords=(4.0, 0.0, 0.0), restraint=(False, True, True, True, False, False)),
        ],
        materials=_steel(),
        sections=[_elastic(), _fibres()],
        elements=[cls(id=1, nodes=(1, 2), section_id=1 if cls is ElasticBeamColumn else 2)],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[PlainLoadPattern(id=1, time_series_id=1, **loads)],
    )
    return project


_ELEMENT_LOADS: dict[str, typing.Callable[[], dict[str, Any]]] = {
    "uniform": lambda: {
        "element_loads": [UniformElementLoad(element_id=1, wy=-1.0, wz=-0.5, wx=0.2)]
    },
    "point": lambda: {
        "point_loads": [PointElementLoad(element_id=1, py=-2.0, pz=-1.0, px=0.3, x=0.4)]
    },
    "trapezoidal": lambda: {
        "distributed_loads": [
            TrapezoidalElementLoad(
                element_id=1, x_start=0.1, x_end=0.8, wy_start=-1.0, wy_end=-2.0, wz_start=-0.5
            )
        ]
    },
    "temperature": lambda: {
        "temperature_loads": [
            TemperatureLoad(
                element_id=1, alpha=1.2e-5, uniform=20.0, gradient_y=5.0, gradient_z=3.0
            )
        ]
    },
    "tendon": lambda: {
        "tendon_loads": [TendonLoad(element_id=1, force=50.0, e_i=0.05, e_mid=-0.1, e_j=0.05)]
    },
    "self-weight": lambda: {"self_weight": 1.0},
    "imposed-displacement": lambda: {
        "imposed_displacements": [ImposedDisplacement(node_id=2, dof=2, value=-0.001)]
    },
}


@pytest.mark.parametrize("ndm", [2, 3])
@pytest.mark.parametrize("cls", [ElasticBeamColumn, ForceBeamColumn], ids=lambda c: c.__name__)
@pytest.mark.parametrize("kind", sorted(_ELEMENT_LOADS))
def test_every_load_of_a_plain_pattern_is_created_and_acts(kind: str, cls: type, ndm: int) -> None:
    if kind == "temperature" and cls is not ElasticBeamColumn:
        pytest.skip(
            "temperature loads take elastic beam-columns only (core.thermal refuses others)"
        )
    project = _beam_frame(ndm, cls, _ELEMENT_LOADS[kind]())
    if kind == "self-weight":
        project.sections[0] = project.sections[0].model_copy(update={"unit_weight": 78.5})
        project.sections[1] = project.sections[1].model_copy(update={"unit_weight": 78.5})
    assert _moved(_run_step(project)) > 0.0


def test_a_floor_load_is_created_and_acts() -> None:
    corners = ((0.0, 0.0), (4.0, 0.0), (4.0, 3.0), (0.0, 3.0))
    nodes = [
        Node(id=k + 1, coords=(x, y, 0.0), restraint=FIXED) for k, (x, y) in enumerate(corners)
    ]
    nodes += [Node(id=k + 11, coords=(x, y, 3.0)) for k, (x, y) in enumerate(corners)]
    elements = [ElasticBeamColumn(id=k + 1, nodes=(k + 1, k + 11), section_id=1) for k in range(4)]
    elements += [
        ElasticBeamColumn(id=k + 11, nodes=(k + 11, (k + 1) % 4 + 11), section_id=1)
        for k in range(4)
    ]
    project = Project(
        ndm=3,
        ndf=6,
        nodes=nodes,
        sections=[_elastic()],
        elements=elements,
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1, time_series_id=1, floor_loads=[FloorLoad(nodes=(11, 12, 13, 14), value=2.0)]
            )
        ],
    )
    assert _moved(_run_step(project)) > 0.0


def _shaken(pattern: Any, series: list[Any]) -> Project:
    project = _column(
        [ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1)], ndm=2, sections=[_elastic()]
    )
    return project.model_copy(update={"time_series": series, "load_patterns": [pattern]})


_GROUND = [0.0, 0.5, -0.3, 0.2, 0.0, -0.1, 0.0]


@pytest.mark.parametrize(
    "pattern",
    [
        UniformExcitationPattern(id=1, direction=1, accel_series_id=1),
        UniformExcitationPattern(
            id=1, direction=1, accel_series_id=1, vel_series_id=2, disp_series_id=3, factor=2.0
        ),
        ImposedSupportMotionPattern(id=1, direction=1, disp_series_id=3, node_ids=[1]),
    ],
    ids=["UniformExcitation", "UniformExcitation-vel-disp", "ImposedSupportMotion"],
)
def test_every_dynamic_pattern_is_created_and_acts(pattern: Any, tmp_path: Path) -> None:
    series = [PathTimeSeries(id=k, dt=0.01, values=[v * k for v in _GROUND]) for k in (1, 2, 3)]
    project = _shaken(pattern, series)
    case = TransientCase(id=1, name="shake", pattern_ids=[1], dt=0.005, n_steps=12)
    project.analyses.append(case)
    runner = OpenSeesRunner(project)
    assert isinstance(runner._ops, GuardedOps)
    with contextlib.redirect_stderr(io.StringIO()):
        results = runner.run(case, results_dir=tmp_path)
    assert results.n_steps == 12
    sway = np.asarray(results.node_disp_history(2), dtype=float)
    assert np.isfinite(sway).all() and np.abs(sway).max() > 0.0


def test_every_pattern_class_is_covered() -> None:
    union = typing.get_args(Project.model_fields["load_patterns"].annotation)[0]
    covered = {"PlainLoadPattern", "UniformExcitationPattern", "ImposedSupportMotionPattern"}
    assert {cls.__name__ for cls in _members(union)} == covered
    loads = {k for k in PlainLoadPattern.model_fields if k not in ("id", "name", "type")}
    exercised = {
        "time_series_id",
        "nodal_loads",
        "surface_loads",
        "floor_loads",
        *(key for make in _ELEMENT_LOADS.values() for key in make()),
    }
    assert loads <= exercised, loads - exercised
