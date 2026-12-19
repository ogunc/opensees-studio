"""Unit tests for the OpenSees script exporter.

The exporter is not a second translator: it runs the real
:class:`OpenSeesRunner` with a recorder standing in for OpenSeesPy. These
tests pin what reaches the script — the model, the analysis block when a case
is asked for, and none of the result-reading calls — and
``tests/integration/test_script_parity.py`` proves the script runs and gives
the same numbers.
"""

from __future__ import annotations

import numpy as np
import pytest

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
from opensees_studio.services.opensees_script import _literal, export_script


def _cantilever() -> Project:
    """A 2D cantilever with a static case, built in code so the test is self-contained."""
    return Project(
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True, True, True, True, True, True)),
            Node(id=2, coords=(3.0, 0.0, 0.0)),
        ],
        sections=[ElasticSection(id=1, E=200e9, A=0.01, Iz=8.333e-6)],
        elements=[ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1)],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=2, forces=(0.0, -1000.0, 0.0, 0.0, 0.0, 0.0))],
            )
        ],
        analyses=[StaticCase(id=1, name="Tip", n_steps=2, pattern_ids=[1])],
    )


# ─────────────────────── the model ───────────────────────
def test_the_script_builds_the_model_the_runner_builds() -> None:
    source = export_script(_cantilever(), version="1.2.3", filename="c.py")

    assert "import openseespy.opensees as ops" in source
    assert "ops.wipe()" in source
    assert "ops.model('basic', '-ndm', 2, '-ndf', 3)" in source
    assert "ops.node(1, 0.0, 0.0)" in source  # ndm=2: two coordinates
    assert "ops.element('elasticBeamColumn', 1, 1, 2, 0.01, 200000000000.0, 8.333e-06, 1" in source


def test_the_header_names_what_was_exported() -> None:
    source = export_script(_cantilever(), version="1.2.3", filename="c.py")

    assert "OpenSees Studio 1.2.3" in source
    assert "2 nodes, 1 elements" in source
    assert "model only" in source
    assert "python c.py" in source


def test_a_model_only_export_has_no_analysis() -> None:
    source = export_script(_cantilever())

    assert "ops.analysis(" not in source
    assert "ops.analyze(" not in source
    assert "Analysis:" not in source


# ─────────────────────── the analysis block ───────────────────────
def test_a_case_adds_its_setup_and_its_step_protocol() -> None:
    project = _cantilever()
    case = project.analyses[0]

    source = export_script(project, case)

    assert "# --- Analysis: case #1 Static 'Tip' ---" in source
    for command in ("ops.system(", "ops.numberer(", "ops.constraints(", "ops.test("):
        assert command in source, command
    assert "ops.analysis('Static')" in source
    # Two steps, one analyze call each — the runner's own protocol.
    assert source.count("ops.analyze(1)") == 2


def test_result_readers_never_reach_the_script() -> None:
    """The runner's reads stay out; the one read left is the check the run makes.

    After each static step the script reads the displacements to stop on an
    unbounded solution, as the application does (``_refuse_unbounded``).
    """
    source = export_script(_cantilever(), _cantilever().analyses[0])
    check = source[
        source.index("def _refuse_unbounded") : source.index(
            "\n\n\n", source.index("def _refuse_unbounded")
        )
    ]
    assert check.count("ops.nodeDisp(") == 1
    rest = source.replace(check, "")

    for reader in ("nodeDisp", "nodeReaction", "eleForce", "eleResponse", "nodeEigenvector"):
        assert reader not in rest, reader
    assert rest.count("_refuse_unbounded(") == 2  # once per step


# ─────────────────────── literal formatting ───────────────────────
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (1, "1"),
        (1.5, "1.5"),
        ("Path", "'Path'"),
        (np.float64(2.5), "2.5"),
        (np.int64(3), "3"),
        ((1.0, 2.0), "[1.0, 2.0]"),
        ([1, 2], "[1, 2]"),
        (np.array([1.0, 2.0]), "[1.0, 2.0]"),
    ],
)
def test_literals_are_python_source(value: object, expected: str) -> None:
    """NumPy scalars and arrays have to come out as plain Python."""
    assert _literal(value) == expected


# ─────────────────────── transient ───────────────────────
def test_a_transient_case_carries_its_timestep() -> None:
    """A regression guard: ``analyze(1)`` is rejected by OpenSees for a
    transient analysis ("insufficient args: analyze numIncr deltaT ..."), so the
    exported loop has to pass the step, exactly as the runner does."""
    project = _cantilever()
    project = project.model_copy(
        update={"analyses": [TransientCase(id=2, name="EQ", dt=0.01, n_steps=3, pattern_ids=[1])]}
    )
    case = project.analyses[0]

    source = export_script(project, case)

    assert "for _step in range(3):" in source
    assert "ops.analyze(1, 0.01)" in source


# ─────────────────────── encodable everywhere ───────────────────────
def test_the_exported_script_is_pure_ascii() -> None:
    """A downloaded script must not depend on the writer's default encoding.

    The analysis-parity test writes the script to disk. On Windows that used to
    be cp1252, and a box-drawing rule in the analysis banner made the write
    raise `UnicodeEncodeError` — CI, Windows, 2026-10-10. Plain ASCII cannot
    fail that way, in any editor or on any console.
    """
    source = export_script(_cantilever(), _cantilever().analyses[0])
    offenders = sorted({ch for ch in source if ord(ch) > 127})
    assert offenders == []
    assert source.isascii()


# ─────────────────────── the analysis model ───────────────────────
def test_a_p_delta_case_exports_the_model_it_runs() -> None:
    """A static case with P-Delta and a stiffness factor runs on a copy of the model
    (``OpenSeesRunner._run``); the script carried the project as drawn, with Linear
    transformations and the full E."""
    project = _cantilever()
    case = project.analyses[0].model_copy(update={"p_delta": True, "stiffness_factor": 0.8})
    project = project.model_copy(update={"analyses": [case]})

    source = export_script(project, case)

    assert "ops.geomTransf('PDelta'" in source
    assert "ops.geomTransf('Linear'" not in source
    assert "160000000000.0" in source  # 0.8 * E
    assert "200000000000.0" not in source


def test_a_transient_case_runs_its_preload_its_damping_eigen_and_its_removals() -> None:
    """The script of a transient case left out its preload, the eigen call its
    mode-1 Rayleigh damping takes its coefficient from, and the patterns it removes:
    a free vibration after a static push (``beam_quad_2d``) moved nothing."""
    project = _cantilever()
    preload = project.analyses[0]
    case = TransientCase(
        id=2,
        name="Free",
        dt=0.01,
        n_steps=3,
        preload_case_ids=[1],
        remove_patterns=[1],
        rayleigh_mode1_damping=0.02,
    )
    project = project.model_copy(update={"analyses": [preload, case]})

    lines = export_script(project, case).splitlines()
    block = lines[lines.index("# Setup and step protocol as the application runs them.") :]

    preload_steps = [k for k, line in enumerate(block) if line == "ops.analyze(1)"]
    assert len(preload_steps) == preload.n_steps
    eigen = block.index("_eigenvalues = ops.eigen('-fullGenLapack', 1)")
    assert "ops.loadConst('-time', 0.0)" in block[preload_steps[-1] : eigen]
    assert block[eigen + 1] == "_beta_k = 2.0 * 0.02 / math.sqrt(float(_eigenvalues[0]))"
    assert block.index("ops.remove('loadPattern', 1)") > eigen
    assert block.index("ops.rayleigh(0.0, 0.0, 0.0, _beta_k)") > block.index(
        "ops.analysis('Transient')"
    )
    assert "import math" in lines


def test_a_response_spectrum_script_writes_no_mode_solve_without_its_load() -> None:
    """The dry run has no modes, so the static solve under each mode's load was
    written with no load at all; the script stops at the eigen call it shares with
    the application."""
    from opensees_studio.core import ModalCase, ResponseSpectrum, ResponseSpectrumCase

    project = _cantilever()
    nodes = [project.nodes[0], project.nodes[1].model_copy(update={"mass": (1.0,) * 6})]
    modal = ModalCase(id=2, name="Modes", n_modes=2)
    case = ResponseSpectrumCase(id=3, name="RS", modal_case_id=2, spectrum_id=1, direction=1)
    spectrum = ResponseSpectrum(id=1, name="S", periods=[0.1, 1.0], accelerations=[1.0, 1.0])
    project = project.model_copy(
        update={"nodes": nodes, "analyses": [modal, case], "spectra": [spectrum]}
    )

    lines = export_script(project, case).splitlines()
    block = lines[lines.index("# Setup and step protocol as the application runs them.") :]

    assert block[1] == "ops.eigen('-fullGenLapack', 2)"
    assert not [line for line in block if line.startswith(("ops.analyze", "ops.load("))]


def test_a_failed_step_falls_back_as_the_runner_does() -> None:
    """The dry run unrolls every step as converged; the runner retries a failed one
    with Newton -initial, Broyden and NewtonLineSearch and stops where they fail too.
    The script's loop does the same (a pushover of ``concrete04_cantilever`` that
    needs it was 42 % off)."""
    from opensees_studio.core import PushoverCase

    project = _cantilever()
    push = PushoverCase(
        id=2,
        name="Push",
        pattern_ids=[1],
        control_node=2,
        control_dof=2,
        target_disp=-0.01,
        step_size=0.005,
    )
    shake = TransientCase(id=3, name="EQ", dt=0.01, n_steps=3, pattern_ids=[1])
    project = project.model_copy(update={"analyses": [push, shake]})

    pushover = export_script(project, push).splitlines()
    assert "for _step in range(2):" in pushover
    assert pushover[-1] == "    ops.reactions()"
    assert pushover.count("ops.analyze(1)") == 0  # every step is in the loop
    transient = export_script(project, shake).splitlines()
    for source, retries in ((pushover, 2000), (transient, 1000)):
        text = "\n".join(source)
        assert f"ops.test('NormDispIncr', 1e-06, {retries})" in text
        assert "ops.algorithm('Newton', '-initial')" in text
        assert "ops.algorithm('Broyden', 8)" in text
        assert "ops.algorithm('NewtonLineSearch', 0.8)" in text
        assert text.rstrip().endswith("break") or source[-1] == "    ops.reactions()"


def test_a_model_with_a_corotational_truss_exports_with_its_case() -> None:
    """A corotTruss answers ``axialForce``; the dry run's empty answer stopped the export."""
    from opensees_studio.core import CorotTrussElement
    from opensees_studio.core.materials import ElasticUniaxial

    project = _cantilever()
    project.nodes.append(Node(id=3, coords=(3.0, 0.0, -2.0), restraint=(True,) * 6))
    project.materials.append(ElasticUniaxial(id=1, E=200e9))
    project.elements.append(CorotTrussElement(id=2, nodes=(3, 2), area=1e-3, material_id=1))
    script = export_script(project, project.analyses[0])
    assert "ops.element('corotTruss', 2, 3, 2, 0.001, 1" in script
    assert "ops.analyze(" in script
