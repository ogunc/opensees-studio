"""ACI 369.1-22 hinges read from real pushovers of concrete members."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import (
    Concrete01,
    FiberSection,
    ForceBeamColumn,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    PushoverCase,
    RectangularPatch,
    Steel02,
    StraightLayer,
    UnitSystem,
)
from opensees_studio.core.design.nsp_model import ConcreteHingeSettings, NspSettings
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.target_spectrum import TargetSpectrum
from opensees_studio.services import concrete_hinges
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.persistence import load_project
from opensees_studio.services.rc_frame_geometry import rc_frame
from opensees_studio.services.results import PushoverResults
from opensees_studio.services.steel_hinges import global_motion

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def _cantilever(axis: str, sense: float) -> Project:
    """A 3 m column, 300 x 500, with twice the steel on the + side of ``axis``, pushed along it."""
    dof = 1 if axis == "z" else 2  # a vertical member: local y is global Y here
    rows = (
        ((4, 200.0, -100.0, 200.0, 100.0), (2, -200.0, -100.0, -200.0, 100.0))
        if axis == "y"
        else ((4, -200.0, 100.0, 200.0, 100.0), (2, -200.0, -100.0, 200.0, -100.0))
    )
    layers = [
        StraightLayer(
            material_id=2, n_bars=n, bar_area=500.0, y_start=y0, z_start=z0, y_end=y1, z_end=z1
        )
        for n, y0, z0, y1, z1 in rows
    ]
    section = FiberSection(
        id=1,
        name="C300x500",
        GJ=1e13,
        patches=[
            RectangularPatch(
                material_id=1, n_fib_y=25, n_fib_z=15, y_i=-250.0, z_i=-150.0, y_j=250.0, z_j=150.0
            )
        ],
        layers=layers,
    )
    load = [0.0] * 6
    load[dof - 1] = sense * 1000.0
    return Project(
        meta=ProjectMeta(units=UnitSystem.SI_MM_N),
        ndm=3,
        ndf=6,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True,) * 6),
            Node(id=2, coords=(0.0, 0.0, 3000.0)),
        ],
        materials=[
            Concrete01(id=1, name="C", fpc=-28.0, epsc0=-0.002, fpcu=-24.0, epsU=-0.02),
            Steel02(id=2, name="S", Fy=420.0, E0=200000.0, b=0.001, R0=18, cR1=0.925, cR2=0.15),
        ],
        sections=[section],
        elements=[ForceBeamColumn(id=1, nodes=(1, 2), section_id=1)],
        time_series=[LinearTimeSeries(id=1, name="L")],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="H",
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=2, forces=tuple(load))],  # type: ignore[arg-type]
            )
        ],
        analyses=[
            PushoverCase(
                id=1,
                name="Push",
                pattern_ids=[1],
                control_node=2,
                control_dof=dof,
                target_disp=sense * 60.0,
                step_size=1.0,
                base_nodes=[1],
                tolerance=1e-6,
                max_iter=50,
            )
        ],
    )


@pytest.mark.parametrize("axis", ["y", "z"])
@pytest.mark.parametrize("sense", [1.0, -1.0])
def test_the_strength_is_that_of_the_face_in_compression(axis: str, sense: float) -> None:
    """The moment OpenSees reaches is My of the same sense, not of the other one."""
    project = _cantilever(axis, sense)
    results = OpenSeesRunner(project).run(project.analyses[0])
    step = len(results.control_disp) - 1
    frame = rc_frame(project, ConcreteDesign())
    member = frame.members[1]
    model = concrete_hinges._Member(
        project, frame, member, DesignSettings(), ConcreteHingeSettings()
    )
    motion = [global_motion(3, results.node_disp[n][step]) for n in (1, 2)]
    found = {
        axis: concrete_hinges._bending(results.element_forces[1], step, axis, member, motion)
        for axis in ("y", "z")
    }
    other_axis = "z" if axis == "y" else "y"
    moment = found[axis].moments[0]
    assert abs(found[other_axis].moments[0]) < 1e-6 * abs(moment)
    same = model.strength(0, axis, 0.0, np.sign(moment))
    other = model.strength(0, axis, 0.0, -np.sign(moment))
    assert abs(moment) == pytest.approx(same, rel=0.06)
    assert abs(same / other - 1.0) > 0.15
    # A cantilever: the chord turns u/L, the base does not turn.
    assert found[axis].rotations[0] == pytest.approx(60.0 / 3000.0, rel=1e-6)
    states = concrete_hinges.hinge_states(
        project, results, DesignSettings(), ConcreteHingeSettings(), step
    )
    base = next(s for s in states if s.end == "i")
    assert base.axis == axis
    assert base.plastic_rotation == pytest.approx(0.02 - base.limits.theta_y, rel=0.1)


def _frame():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "rc_frame_pushover.osmodel")
    push = next(c for c in project.analyses if c.type == "Pushover")
    return project, OpenSeesRunner(project).run(push), push


def test_the_columns_of_the_rc_frame() -> None:
    project, results, _ = _frame()
    choices = ConcreteHingeSettings()
    step = concrete_hinges.target_step(results, 5.0)
    states = concrete_hinges.hinge_states(project, results, DesignSettings(), choices, step)
    # The beam is elastic, with no bars: only the two columns.
    assert [(s.element_id, s.end) for s in states] == [(1, "i"), (1, "j"), (2, "i"), (2, "j")]
    base = states[0]
    # 180 kip on 15 x 24 in. of 5 ksi (the cover's strength, 4 in the example).
    fc = 180.0 / (15.0 * 24.0) / base.axial_ratio
    assert fc == pytest.approx(5.0, rel=1e-6)
    assert base.role == "column" and base.limits.table == "4.2.2.2.2b"
    # Total rotation 5/144 at the fixed base, less θy.
    assert base.plastic_rotation == pytest.approx(5.0 / 144.0 - base.limits.theta_y, rel=0.03)
    assert base.state == "CP"
    spliced = concrete_hinges.hinge_states(
        project, results, DesignSettings(), ConcreteHingeSettings(columns_spliced=True), step
    )
    assert spliced[0].limits.cp < base.limits.cp and spliced[0].limits.io == 0.0
    nominal = concrete_hinges.hinge_states(
        project, results, DesignSettings(), ConcreteHingeSettings(nominal_strengths=True), step
    )
    assert nominal[0].axial_ratio == pytest.approx(base.axial_ratio / 1.5)


def test_the_report_lists_them_in_both_languages() -> None:
    from opensees_studio.services.report import build_report
    from opensees_studio.services.report_i18n import translate_html

    project, results, push = _frame()
    project.target_spectra.append(
        TargetSpectrum(id=1, name="BSE-2N", kind="asce7_16", sds=1.0, sd1=0.6)
    )
    project.design = DesignSettings(
        nsp=NspSettings(pushover_case_id=push.id, target_spectrum_id=1, ti=0.6, weight=360.0)
    )
    report = build_report(project, {push.id: results})
    assert "Hinges of concrete beams and columns at δt — ACI 369.1-22" in report
    spanish = translate_html(report, "es")
    assert "Rótulas de vigas y columnas de concreto en δt — ACI 369.1-22" in spanish
    assert "Nivel alcanzado" in spanish


def test_a_project_without_the_options_saves_the_same() -> None:
    assert "concrete_hinges" not in NspSettings(pushover_case_id=1).model_dump()
    chosen = NspSettings(concrete_hinges=ConcreteHingeSettings(beams="splice"))
    assert chosen.model_dump()["concrete_hinges"] == {"beams": "splice"}
    assert NspSettings.model_validate(chosen.model_dump()) == chosen


def test_a_beam_by_hand() -> None:
    """A 300 x 500 beam of 6 m, φ10 at 150: strengths, limits and rotations by hand."""
    project = _cantilever("y", 1.0)
    project.nodes[1] = Node(id=2, coords=(6000.0, 0.0, 0.0))
    project.elements[0].local_axis_angle = 90.0  # local y, the depth, points up
    project.sections[0].patches[0].n_fib_y = 500  # 1 mm: the block's depth is a whole fibre
    turn = 0.03
    motion = np.zeros((2, 6))
    motion[1, 4] = -turn  # both ends turn about -Y: compression at the bottom of i, top of j
    vg = 30e3  # the beam's own gravity shear, at the first step
    forces = np.zeros((2, 12))
    forces[0, [1, 7]] = vg
    forces[1, 5] = forces[1, 11] = 400e6
    axis_z = rc_frame(project, ConcreteDesign()).members[1].local_z
    if axis_z[1] > 0:  # keep moment and rotation of the same sense about local z
        motion[1, 4] = turn
    results = PushoverResults(
        case_id=1,
        case_name="Push",
        n_steps=1,
        control_node=2,
        control_dof=1,
        control_disp=np.array([0.0, 1.0]),
        base_shear=np.array([0.0, 1.0]),
        node_disp={1: motion, 2: motion},
        element_forces={1: forces},
    )
    first, second = concrete_hinges.hinge_states(
        project, results, DesignSettings(), ConcreteHingeSettings(), 1
    )
    # i compresses -y (tension in 4 bars), j compresses +y (tension in 2 bars).
    weak = strong = 0.0
    for n in (4, 2):
        # The other row, at 50 mm, is near the neutral axis: solve C + Cs = T for c.
        steel, other = n * 500.0, (6 - n) * 500.0
        c = np.linspace(20.0, 200.0, 200001)
        stress = np.clip(0.003 * (c - 50.0) / c * 200000.0, -420.0, 420.0)
        block = 0.85 * 28.0 * 300.0 * 0.85 * c
        k = int(np.argmin(np.abs(block + other * stress - steel * 420.0)))
        m = block[k] * (250.0 - 0.425 * c[k]) + other * stress[k] * 200.0 + steel * 420.0 * 200.0
        strong, weak = (m, weak) if n == 4 else (strong, m)
    shear = (strong + weak) / 6000.0 + vg
    vn = 0.17 * np.sqrt(28.0) * 300.0 * 450.0 + 157.0 * 420.0 * 450.0 / 150.0
    assert first.shear_ratio == pytest.approx(shear / vn, rel=0.02)
    rho_t = 157.0 / (300.0 * 150.0)
    a = 0.0055 * strong / (shear * 450.0) + 0.4 * rho_t * 420.0 / 28.0 - 0.008
    assert vn / shear > 1.0
    assert first.limits.a == pytest.approx(a, rel=0.02)
    assert first.limits.b == pytest.approx(a + 0.032, rel=0.02)
    theta_y = strong * 6000.0 / (6 * 0.2 * 4700 * np.sqrt(28.0) * 300 * 500**3 / 12)
    assert first.limits.theta_y == pytest.approx(theta_y, rel=0.02)
    assert first.plastic_rotation == pytest.approx(turn - first.limits.theta_y, rel=1e-6)
    assert second.limits.theta_y == pytest.approx(theta_y * weak / strong, rel=0.03)


def test_a_beam_is_assessed_in_its_vertical_plane() -> None:
    """Without the 90° turn, local z points up: the hinge is about local y."""
    project = _cantilever("z", 1.0)
    project.nodes[1] = Node(id=2, coords=(6000.0, 0.0, 0.0))
    project.nodes[1].restraint = (False, True, False, True, False, True)
    project.load_patterns[0].nodal_loads = [NodalLoad(node_id=2, forces=(0, 0, 1000.0, 0, 0, 0))]
    case = project.analyses[0]
    case.control_dof, case.step_size, case.target_disp = 3, 2.0, 200.0  # type: ignore[union-attr]
    results = OpenSeesRunner(project).run(case)
    step = len(results.control_disp) - 1
    first, _ = concrete_hinges.hinge_states(
        project, results, DesignSettings(), ConcreteHingeSettings(), step
    )
    assert first.axis == "z" and first.role == "beam"
    sag = 200.0 / 6000.0
    assert first.plastic_rotation == pytest.approx(sag - first.limits.theta_y, abs=0.1 * sag)
