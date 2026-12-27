"""Every design check takes a pulled member for pulled and a pushed one for pushed.

The companion of ``test_axial_sign.py``, which covers what is shown and exported (axial
force, tension positive). Here a check is given two equal posts, one pulled by ``P`` and
one pushed by it, built from the foot up and from the head down (OpenSees gives the end
forces of a member by its ends), and must report what a hand calculation of each gives.
Checks of a whole frame (joints, capacity design, bridges) get a frame with members of
both kinds instead.
"""

from __future__ import annotations

import copy
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import (
    Concrete01,
    ElasticBeamColumn,
    FiberSection,
    ForceBeamColumn,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    RectangularPatch,
    StaticCase,
    Steel02,
    StraightLayer,
    UnitSystem,
)
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.design.aci350_beam import BeamData, strength_steel
from opensees_studio.core.design.brbf_model import BrbBrace, BrbfSettings
from opensees_studio.core.design.nsp_model import ConcreteHingeSettings
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.design.spsw_model import SpswPanel, SpswSettings
from opensees_studio.core.design.wall_model import BarLine, PileDesign, WallPier, WallSection
from opensees_studio.core.geometry.frame_options import EndRelease, FrameReleases
from opensees_studio.core.groups import Group
from opensees_studio.core.sections import CircularPatch
from opensees_studio.core.towers.guyed import STRANDS
from opensees_studio.services import load_project, steel_design
from opensees_studio.services.brbf_capacity import brbf_capacity_alternatives
from opensees_studio.services.bridge_check import bridge_check
from opensees_studio.services.concrete_design import concrete_frame_check
from opensees_studio.services.concrete_hinges import hinge_states as concrete_hinge_states
from opensees_studio.services.concrete_piles import concrete_pile_check
from opensees_studio.services.concrete_reinforcement import apply_design, design_reinforcement
from opensees_studio.services.concrete_walls import concrete_wall_check
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.results import PushoverResults
from opensees_studio.services.scbf_capacity import beam_axial, column_axial
from opensees_studio.services.spsw_check import spsw_check
from opensees_studio.services.steel_design import shape_name, static_field, steel_frame_check
from opensees_studio.services.steel_hinges import hinge_states as steel_hinge_states
from opensees_studio.services.steel_joints_check import steel_joints_check
from opensees_studio.services.steel_joints_defaults import propose_gusset, propose_hss
from opensees_studio.services.tank_beam_design import BeamRow, _design_row, _Set
from opensees_studio.services.tank_check import tank_check
from opensees_studio.services.tower_check import tower_check
from opensees_studio.services.u_frames import u_frame_report

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
KIP_IN, N_MM = UnitSystem.US_IN_KIP, UnitSystem.SI_MM_N
PULLED, PUSHED = 1, 2
STRAND = next(iter(STRANDS))
E = 29000.0
FIXED = (True,) * 6


@pytest.fixture(params=["foot up", "head down"])
def head_down(request) -> bool:  # type: ignore[no-untyped-def]
    return bool(request.param == "head down")


def _steel(name: str, section_id: int = 1) -> Any:
    shape = shape_to_elastic_section(
        get_shape(shape_name(name)), elastic_modulus=E, shear_modulus=11200.0, units=KIP_IN, ndm=3
    )
    return shape.model_copy(update={"id": section_id, "name": name, "material_id": None})


def _solve(project: Project) -> dict[int, Any]:
    return {case.id: OpenSeesRunner(project).run(case) for case in project.analyses}


def _posts(
    section: Any,
    p: float,
    height: float,
    head_down: bool,
    *,
    push: float = 0.0,
    group: str = "",
    design: DesignSettings | None = None,
) -> tuple[Project, dict[int, Any]]:
    """Two posts fixed at their feet: number 1 pulled up by ``p``, number 2 pushed down."""
    fibres = isinstance(section, FiberSection)
    apart = 10.0 * height
    member = ForceBeamColumn if fibres else ElasticBeamColumn
    ends = [(2, 1), (4, 3)] if head_down else [(1, 2), (3, 4)]
    project = Project(
        meta=ProjectMeta(units=N_MM if fibres else KIP_IN),
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=FIXED),
            Node(id=2, coords=(0.0, 0.0, height)),
            Node(id=3, coords=(apart, 0.0, 0.0), restraint=FIXED),
            Node(id=4, coords=(apart, 0.0, height)),
        ],
        materials=[
            Concrete01(id=1, fpc=-30.0, epsc0=-0.002, fpcu=-6.0, epsU=-0.006),
            Steel02(id=2, Fy=420.0, E0=200000.0, b=0.01),
        ]
        if fibres
        else [],
        sections=[section],
        elements=[member(id=k, nodes=pair, section_id=1) for k, pair in enumerate(ends, start=1)],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="LIVE",
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(node_id=2, forces=(push, 0.0, p, 0.0, 0.0, 0.0)),
                    NodalLoad(node_id=4, forces=(push, 0.0, -p, 0.0, 0.0, 0.0)),
                ],
            )
        ],
        # Newton: a cracked section does not balance the load in one Linear step.
        analyses=[
            StaticCase(
                id=1,
                name="LIVE",
                pattern_ids=[1],
                algorithm="Newton",
                n_steps=10,
                load_factor_increment=0.1,
            )
        ],
        groups=[Group(id=1, name=group, element_ids=[PULLED, PUSHED])] if group else [],
    )
    project.design = design or DesignSettings()
    return project, _solve(project)


# ── steel ────────────────────────────────────────────────────────────
def test_steel_members_aisc_360(head_down: bool) -> None:
    project, results = _posts(_steel("W10X49"), 100.0, 144.0, head_down)
    pulled, pushed = steel_frame_check(project, results, project.design).members
    w = get_shape("W10X49")
    fe = math.pi**2 * E / (144.0 / w.ry) ** 2
    assert pulled.check == "Tension"
    assert pulled.ratio == pytest.approx(100.0 / (0.9 * 50.0 * w.area), rel=1e-6)
    assert "Compression" not in pulled.ratios
    assert pushed.check == "Compression"
    strength = 0.9 * 0.658 ** (50.0 / fe) * 50.0 * w.area
    assert pushed.ratio == pytest.approx(100.0 / strength, rel=2e-3)
    assert "Tension" not in pushed.ratios


def test_steel_members_eurocode_3(head_down: bool) -> None:
    design = DesignSettings(code="EN 1993-1-1:2022")
    project, results = _posts(_steel("W10X49"), 100.0, 144.0, head_down, design=design)
    pulled, pushed = steel_frame_check(project, results, design).members
    assert pulled.check.startswith("Tension")
    assert pulled.ratio == pytest.approx(100.0 / (50.0 * get_shape("W10X49").area), rel=1e-6)
    assert not any("buckling" in name for name in pulled.ratios)
    assert pushed.check.startswith("Flexural buckling")
    assert pushed.ratio > pulled.ratio


def test_steel_hinges(head_down: bool) -> None:
    project, results = _posts(_steel("W10X49"), 100.0, 144.0, head_down, push=1.0)
    states = steel_hinge_states(project, _pushover(results[1]), DesignSettings(), 1)
    share = 100.0 / (1.1 * 50.0 * get_shape("W10X49").area)
    for state in states:
        tension = state.element_id == PULLED
        assert state.pg_ratio == pytest.approx(-share if tension else share, rel=1e-6)
        assert ("tension" in state.limits.table) is tension


# ── towers and tanks ─────────────────────────────────────────────────
def test_tower_legs(head_down: bool) -> None:
    project, results = _posts(_steel("Pipe3STD"), 20.0, 60.0, head_down, group="Legs")
    pulled, pushed = tower_check(project, results).members
    assert (pulled.tension, pulled.compression) == pytest.approx((20.0, 0.0), abs=1e-6)
    assert (pushed.tension, pushed.compression) == pytest.approx((0.0, 20.0), abs=1e-6)


def test_guys(head_down: bool) -> None:
    project, results = _posts(_steel("Pipe3STD"), 2.0, 60.0, head_down, group=f"Guys {STRAND}")
    pulled, pushed = tower_check(project, results).guys
    assert (pulled.tension, pushed.tension) == pytest.approx((2.0, 0.0), abs=1e-6)


def test_a_pole(head_down: bool) -> None:
    """4.8.2 counts the axial force in compression only."""
    project, results = _posts(_steel("Pipe8STD"), 20.0, 60.0, head_down, group="Pole")
    pulled, pushed = tower_check(project, results).poles
    assert pulled.ratio == pytest.approx(0.0, abs=1e-9)
    assert pushed.ratio == pytest.approx(20.0 / pushed.strength.axial, rel=1e-6)


def test_tank_columns_and_rods(head_down: bool) -> None:
    stress = 20.0 / get_shape("Pipe8STD").area * 6.894757e6
    project, results = _posts(_steel("Pipe8STD"), 20.0, 120.0, head_down, group="Columns")
    pulled, pushed = tank_check(project, results).members
    assert (pulled.fa, pushed.fa) == pytest.approx((stress, -stress), rel=1e-5)
    assert pushed.allowable_axial < pulled.allowable_axial  # buckling
    project, results = _posts(_steel("Pipe8STD"), 20.0, 120.0, head_down, group="Rods")
    pulled, pushed = tank_check(project, results).members
    assert pulled.fa == pytest.approx(stress, rel=1e-5)
    assert pushed.ratio == 0.0  # a rod takes no compression


def test_tank_beams_of_concrete() -> None:
    """A direct tension asks for steel on the face; a compression is not counted on."""
    beam = BeamData(width=0.4, height=0.6, fc=28e6, fy=420e6, fyt=420e6)
    area = {}
    for n in (200e3, 0.0, -200e3):
        row = BeamRow("X", 0.0, "B", beam.width, beam.height, elements=[1])
        forces = {1: {"N": (n, n), "M2": (300e3, 300e3), "V3": (0.0, 0.0)}}
        _design_row(row, beam, [_Set("U", "strength", None, forces)], {}, 1.0, 1.0)
        area[n] = row.bottom
    assert area[200e3] == pytest.approx(strength_steel(beam, 300e3, 200e3))
    assert area[200e3] > area[0.0] == area[-200e3] > 0.0


def test_bridge_members(head_down: bool) -> None:
    project, results = _posts(_steel("W10X49"), 20.0, 144.0, head_down, group="Top chords")
    pulled, pushed = (c.demand for c in bridge_check(project, results).checks)
    assert (pulled.tension, pulled.compression) == pytest.approx((20.0, 0.0), abs=1e-6)
    assert (pushed.tension, pushed.compression) == pytest.approx((0.0, 20.0), abs=1e-6)


# ── concrete ─────────────────────────────────────────────────────────
AG, AS = 400.0 * 400.0, 8 * 500.0


def _round_column() -> FiberSection:
    return FiberSection(
        id=1,
        name="D450",
        GJ=1e13,
        patches=[CircularPatch(material_id=1, n_fib_circ=24, n_fib_rad=12, r_outer=225.0)],
        layers=[
            StraightLayer(
                material_id=2,
                n_bars=1,
                bar_area=500.0,
                y_start=175.0 * math.cos(turn),
                z_start=175.0 * math.sin(turn),
                y_end=175.0 * math.cos(turn),
                z_end=175.0 * math.sin(turn),
            )
            for turn in np.arange(8) * math.pi / 4.0
        ],
    )


def _column() -> FiberSection:
    return FiberSection(
        id=1,
        name="C400",
        GJ=1e13,
        patches=[
            RectangularPatch(
                material_id=1,
                n_fib_y=20,
                n_fib_z=20,
                y_i=-200.0,
                z_i=-200.0,
                y_j=200.0,
                z_j=200.0,
            )
        ],
        layers=[
            StraightLayer(
                material_id=2,
                n_bars=4,
                bar_area=500.0,
                y_start=y,
                z_start=-150.0,
                y_end=y,
                z_end=150.0,
            )
            for y in (-150.0, 150.0)
        ],
    )


def _concrete(
    p: float,
    head_down: bool,
    push: float = 0.0,
    height: float = 3000.0,
    section: FiberSection | None = None,
    **options: Any,
) -> Any:
    design = DesignSettings(concrete=ConcreteDesign(**options))
    return _posts(section or _column(), p, height, head_down, push=push, design=design)


def test_concrete_columns(head_down: bool) -> None:
    project, results = _concrete(600e3, head_down)
    pulled, pushed = concrete_frame_check(project, results, project.design).members
    assert pulled.ratios["Axial tension"] == pytest.approx(600e3 / (0.9 * 420.0 * AS), rel=1e-3)
    assert "Axial compression" not in pulled.ratios
    po = 0.85 * 30.0 * (AG - AS) + 420.0 * AS
    assert pushed.ratios["Axial compression"] == pytest.approx(600e3 / (0.65 * 0.80 * po), rel=1e-3)
    assert "Axial tension" not in pushed.ratios
    # 10.6.1.1 is a column's rule: over 0.1 f'c Ag of compression.
    assert "Minimum longitudinal steel" in pushed.ratios
    assert "Minimum longitudinal steel" not in pulled.ratios


def test_only_the_pushed_column_is_magnified(head_down: bool) -> None:
    flexure = {}
    for slenderness in ("neglected", "magnified"):
        project, results = _concrete(
            1.0e6, head_down, push=5e3, height=8000.0, slenderness=slenderness
        )
        flexure[slenderness] = [
            max(v for k, v in m.ratios.items() if k.startswith("Flexure"))
            for m in concrete_frame_check(project, results, project.design).members
        ]
    assert flexure["magnified"][0] == pytest.approx(flexure["neglected"][0], rel=1e-9)
    assert flexure["magnified"][1] > 1.05 * flexure["neglected"][1]


def test_special_columns(head_down: bool) -> None:
    """18.7.6.2.1: without compression the concrete takes no shear, so only the pulled
    column needs hoops for all of Ve; 18.7.5.4 asks more hoops above 0.3 Ag f'c."""
    project, results = _concrete(1.5e6, head_down, push=5e3, frame_system="special")
    pulled, pushed = concrete_frame_check(project, results, project.design).members
    assert pushed.ratios["SMF column: confinement Ash"] > pulled.ratios[
        "SMF column: confinement Ash"
    ] * (1.0 + 1e-6)


@pytest.mark.parametrize("shape", ["rectangle", "circle"])
def test_designed_reinforcement(head_down: bool, shape: str) -> None:
    """The pulled column takes all its force in bars, the pushed one the least of 10.6.1.1."""
    section = _column() if shape == "rectangle" else _round_column()
    area = AG if shape == "rectangle" else math.pi * 225.0**2
    project, results = _concrete(1.3e6, head_down, section=section)
    pulled, pushed = design_reinforcement(project, results, project.design).rows
    assert pulled.required["rho"] >= 1.3e6 / (0.9 * 420.0) / area
    assert 0.01 <= pushed.required["rho"] < 0.015


@pytest.mark.parametrize("shape", ["rectangle", "circle"])
def test_designed_ties_pass_the_check(head_down: bool, shape: str) -> None:
    """22.5.5.1: a tension takes from Vc. The ties the design gives must do for the check."""
    section = _column() if shape == "rectangle" else _round_column()
    project, results = _concrete(400e3, head_down, push=190e3, height=500.0, section=section)
    report = design_reinforcement(project, results, project.design)
    pulled, pushed = report.rows
    assert pulled.status == pushed.status == "OK"
    assert pulled.detail.spacing < pushed.detail.spacing
    designed = apply_design(project.design, report)
    for member in concrete_frame_check(project, results, designed).members:
        shear = [v for k, v in member.ratios.items() if k.startswith("Shear")]
        assert 0.0 < max(shear) <= 1.0


def test_concrete_walls(head_down: bool) -> None:
    section = WallSection(
        length=400.0,
        thickness=400.0,
        cover=50.0,
        boundary_bar="φ25",
        boundary_lines=[BarLine(distance=50.0, bars=3)],
        web_bar="φ12",
        web_spacing=150.0,
        horizontal_spacing=150.0,
    )
    walls = [
        WallPier(
            name=str(k), element_ids=[k], category="ordinary", section=section, fc=30.0, fy=420.0
        )
        for k in (PULLED, PUSHED)
    ]
    project, results = _concrete(600e3, head_down, push=5e3, walls=walls)
    pulled, pushed = concrete_wall_check(project, results, project.design).walls
    assert pulled.members[0].pu == pytest.approx(-600e3, rel=1e-3)
    assert pushed.members[0].pu == pytest.approx(600e3, rel=1e-3)


def test_concrete_piles(head_down: bool) -> None:
    piles = [
        PileDesign(
            name=str(k),
            element_ids=[k],
            diameter=400.0,
            cover=50.0,
            bar="φ20",
            bars=8,
            spiral="φ10",
            pitch=75.0,
            fc=30.0,
            fy=420.0,
        )
        for k in (PULLED, PUSHED)
    ]
    project, results = _concrete(600e3, head_down, push=5e3, piles=piles)
    pulled, pushed = concrete_pile_check(project, results, project.design).piles
    assert pulled.pu == pytest.approx(-600e3, rel=1e-3)
    assert pushed.pu == pytest.approx(600e3, rel=1e-3)
    assert pulled.phi_vn < pushed.phi_vn


def _pushover(static: Any, start: float = 1.0) -> PushoverResults:
    """The end of a static case as the last step of a pushover, and ``start`` of it as its first."""

    def twice(values: dict[int, np.ndarray]) -> dict[int, np.ndarray]:
        last = {k: np.atleast_2d(v)[-1] for k, v in values.items()}
        return {k: np.vstack([start * v, v]) for k, v in last.items()}

    return PushoverResults(
        case_id=1,
        case_name="Push",
        n_steps=1,
        control_node=2,
        control_dof=1,
        control_disp=np.zeros(2),
        base_shear=np.zeros(2),
        node_disp=twice(static.node_disp),
        element_forces=twice(static.element_forces),
    )


def test_concrete_hinges(head_down: bool) -> None:
    project, results = _concrete(600e3, head_down, push=5e3)
    states = concrete_hinge_states(
        project, _pushover(results[1]), project.design, ConcreteHingeSettings(), 1
    )
    share = {s.element_id: s.axial_ratio for s in states}
    # Table 5 of ACI 369.1-22: the gravity compression of the first step stiffens a column.
    free = concrete_hinge_states(
        project, _pushover(results[1], 0.0), project.design, ConcreteHingeSettings(), 1
    )
    for state, without in zip(states, free, strict=True):
        if state.element_id == PULLED:
            assert state.limits.theta_y == pytest.approx(without.limits.theta_y, rel=1e-9)
        else:
            assert state.limits.theta_y < without.limits.theta_y
    assert share[PULLED] == 0.0
    # f'cE of the check is a little under the nominal 1.5 f'c at most.
    assert 600e3 / (AG * 1.5 * 30.0) <= share[PUSHED] <= 600e3 / (AG * 30.0) * (1.0 + 1e-3)


# ── frames with members of both kinds ────────────────────────────────
def _frame(
    points: list[tuple[float, float]],
    members: list[tuple[int, int, str]],
    loads: dict[int, tuple[float, float]],
    *,
    supports: tuple[int, ...],
    rollers: tuple[int, ...] = (),
    pinned: tuple[int, ...] = (),
    case: str = "LIVE",
) -> Project:
    """A frame of AISC shapes in the X-Z plane, held against leaving it (kip, in)."""
    names = list(dict.fromkeys(name for _i, _j, name in members))
    both = EndRelease(released=("M2", "M3"))
    project = Project(
        meta=ProjectMeta(units=KIP_IN),
        nodes=[
            Node(
                id=k,
                coords=(x, 0.0, z),
                restraint=(k in supports, True, k in supports + rollers, True, False, True),
            )
            for k, (x, z) in enumerate(points, start=1)
        ],
        sections=[_steel(name, k) for k, name in enumerate(names, start=1)],
        elements=[
            ElasticBeamColumn(
                id=k,
                nodes=(i, j),
                section_id=names.index(name) + 1,
                releases=FrameReleases(i=both, j=both) if k in pinned else FrameReleases(),
            )
            for k, (i, j, name) in enumerate(members, start=1)
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name=case,
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(node_id=n, forces=(fx, 0.0, fz, 0.0, 0.0, 0.0))
                    for n, (fx, fz) in loads.items()
                ],
            )
        ],
        analyses=[StaticCase(id=1, name=case, pattern_ids=[1])],
    )
    project.design = DesignSettings()
    return project


def _joint_checks(project: Project, joint: Any) -> dict[str, Any]:
    project.design = DesignSettings(steel_joints=[joint])
    row = steel_joints_check(project, _solve(project)).rows[0]
    return {c.check.name: c.check for c in row.checks}


def test_a_gusset_yields_in_tension_and_buckles_in_compression() -> None:
    for push, tension in ((50.0, True), (-50.0, False)):
        project = _frame(
            [(0.0, 0.0), (0.0, 144.0), (180.0, 144.0), (180.0, 0.0)],
            [(1, 2, "W14X90"), (4, 3, "W14X90"), (2, 3, "W21X83"), (1, 3, "HSS6X6X3/8")],
            {3: (push, 0.0)},
            supports=(1, 4),
            pinned=(3, 4),
        )
        found = _joint_checks(project, propose_gusset(project, 4, "j"))
        force = 50.0 * math.hypot(180.0, 144.0) / 180.0
        yielding, buckling = (
            next(v.demand for k, v in found.items() if word in k)
            for word in ("yielding, Whitmore", "buckling")
        )
        assert yielding == pytest.approx(force if tension else 0.0, rel=0.02, abs=1e-6)
        assert buckling == pytest.approx(0.0 if tension else force, rel=0.02, abs=1e-6)


def _bay(brace: str, case: str = "EQX") -> Project:
    """A pinned bay with crossed braces pushed along +X: 4 is pulled, 5 is pushed."""
    return _frame(
        [(0.0, 0.0), (180.0, 0.0), (0.0, 144.0), (180.0, 144.0)],
        [
            (1, 3, "W14X90"),
            (2, 4, "W14X90"),
            (3, 4, "W21X83"),
            (1, 4, brace),
            (2, 3, brace),
        ],
        {3: (50.0, 0.0), 4: (50.0, 0.0)},
        supports=(1, 2),
        pinned=(3, 4, 5),
        case=case,
    )


ROLES = {1: "column", 2: "column", 3: "beam", 4: "brace", 5: "brace"}
RISE = 144.0 / math.hypot(180.0, 144.0)


def test_capacity_design_of_brbf_columns() -> None:
    """The brace pushed at ``β ω Ry Fysc Asc`` lifts the column behind it, the one pulled
    at ``ω Ry Fysc Asc`` pushes the column ahead down."""
    project = _bay("HSS6X6X3/8")
    braces = [
        BrbBrace(element_id=k, asc=4.0, fysc=38.0, fysc_max=46.0, omega=1.3, beta=1.1)
        for k in (4, 5)
    ]
    settings = DesignSettings(brbf=BrbfSettings(braces=braces))
    extra: dict[int, Any] = {}
    brbf_capacity_alternatives(
        project,
        {1: static_field(project, _solve(project)[1])},
        [("E", {1: 1.0})],
        settings,
        ROLES,
        extra=extra,
        record=steel_design.CapacityDesign,
    )
    axial = next(iter(extra.values()))["N"]
    pull = 1.3 * 46.0 * 4.0
    assert axial[1] == pytest.approx(1.1 * pull * RISE)
    assert axial[2] == pytest.approx(-pull * RISE)


def test_capacity_design_of_scbf_columns(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[int, float]] = []
    original = steel_design.capacity_field

    def spy(project: Any, seismic: Any, forces: Any, ratios: Any, roles: Any) -> Any:
        seen.append(dict(forces))
        return original(project, seismic, forces, ratios, roles)

    monkeypatch.setattr(steel_design, "capacity_field", spy)
    project = _bay("HSS6X6X3/8")
    settings = DesignSettings(seismic_system="SCBF")
    steel_frame_check(project, _solve(project), settings)
    assert seen
    for forces in seen:
        assert forces[4] > 0.0 > forces[5]
        columns = column_axial(project, forces, ROLES)
        assert columns[1] == pytest.approx(-forces[5] * RISE)
        assert columns[2] == pytest.approx(-forces[4] * RISE)


def test_the_beam_collects_the_load_into_the_braces() -> None:
    """The floor gives the beam ``H`` evenly: a brace pulled at its far end takes it from a
    beam in compression, a brace pushed at its near end from one in tension."""
    project = _bay("HSS6X6X3/8")
    across = 180.0 / math.hypot(180.0, 144.0)
    grid = np.array([0.0, 0.5, 1.0])
    pulled = beam_axial(project, {4: 100.0 / across}, ROLES, grid)[3]
    pushed = beam_axial(project, {5: -100.0 / across}, ROLES, grid)[3]
    assert pulled == pytest.approx([0.0, -50.0, -100.0], abs=1e-3)
    assert pushed == pytest.approx([100.0, 50.0, 0.0], abs=1e-3)


def test_a_plate_shear_wall_adds_its_strips_both_ways() -> None:
    """Crossed strips, one pulled and one pushed, carry the storey's shear together."""
    project = _bay("HSS6X6X3/8", case="LIVE")
    panel = SpswPanel(name="P", strip_ids=[4, 5], tw=0.1)
    settings = DesignSettings(spsw=SpswSettings(panels=[panel]))
    row = spsw_check(project, _solve(project), settings).rows[0]
    assert row.demand_source == "strips"
    assert row.vu == pytest.approx(100.0, rel=1e-6)


def test_strong_column_weak_beam() -> None:
    """E3-2: the pushed column loses ``Pr / Ag`` of its yield stress, the pulled one nothing."""
    project = _frame(
        [(0.0, 0.0), (240.0, 0.0), (0.0, 144.0), (240.0, 144.0)],
        [(1, 3, "W14X90"), (2, 4, "W14X90"), (3, 4, "W18X50")],
        {3: (0.0, 200.0), 4: (0.0, -200.0)},
        supports=(1, 2),
    )
    settings = DesignSettings(seismic_system="SMF")
    results = _solve(project)
    joints = {j.node_id: j.ratio for j in steel_frame_check(project, results, settings).joints}
    pr = float(np.atleast_2d(results[1].node_reaction[2])[-1][2])  # up: the column is pushed
    assert pr > 0.0
    less = 1.0 - pr / (50.0 * get_shape("W14X90").area)
    assert joints[4] / joints[3] == pytest.approx(less, rel=1e-3)


def test_a_joint_of_a_hss_truss() -> None:
    """Table K3.2A: the walls of the branch pushed (5) are held to 1.25 √(E / Fy), those of
    the one pulled (6) only to 35."""
    project = _frame(
        [(0.0, 0.0), (96.0, 0.0), (192.0, 0.0), (48.0, 48.0), (144.0, 48.0)],
        [
            (1, 2, "HSS8X8X1/2"),
            (2, 3, "HSS8X8X1/2"),
            (4, 5, "HSS8X8X1/2"),
            (1, 4, "HSS4X4X1/4"),
            (4, 2, "HSS4X4X1/4"),
            (2, 5, "HSS4X4X1/4"),
            (5, 3, "HSS4X4X1/4"),
        ],
        {4: (0.0, -20.0)},
        supports=(1, 3),
        pinned=(4, 5, 6, 7),
    )
    found = _joint_checks(project, propose_hss(project, 2))
    assert found["B5: Bb/tb, Hb/tb"].capacity == pytest.approx(1.25 * math.sqrt(E / 50.0))
    assert found["B6: Bb/tb, Hb/tb"].capacity == pytest.approx(35.0)


def test_the_chord_of_a_hss_joint() -> None:
    """K1-4: only a compression in the chord takes from the strength of its walls."""
    strength = {}
    for load in (-400.0, 400.0):
        project = _frame(
            [(0.0, 0.0), (96.0, 0.0), (192.0, 0.0), (48.0, 48.0), (144.0, 48.0)],
            [
                (1, 2, "HSS8X8X1/2"),
                (2, 3, "HSS8X8X1/2"),
                (4, 5, "HSS8X8X1/2"),
                (1, 4, "HSS4X4X1/4"),
                (4, 2, "HSS4X4X1/4"),
                (2, 5, "HSS4X4X1/4"),
                (5, 3, "HSS4X4X1/4"),
            ],
            {4: (0.0, load), 5: (0.0, load)},
            supports=(1,),
            rollers=(3,),
            pinned=(4, 5, 6, 7),
        )
        checks = _joint_checks(project, propose_hss(project, 2))
        strength[load] = next(c.capacity for k, c in checks.items() if "plastification" in k)
    assert strength[400.0] < 0.95 * strength[-400.0]  # lifted: the lower chord is pushed


def test_strong_columns_of_concrete() -> None:
    """18.7.3.2 at two joints alike but for the axial force: the pulled column is weaker."""
    height, bay = 3000.0, 5000.0
    points = [(x, z) for x in (0.0, bay) for z in (0.0, height, 2.0 * height)]
    members = [(1, 2), (2, 3), (4, 5), (5, 6), (2, 5)]
    project, _ = _concrete(0.0, False, frame_system="special")
    project = project.model_copy(
        update={
            "nodes": [
                Node(id=k, coords=(x, 0.0, z), restraint=FIXED if z == 0.0 else (False,) * 6)
                for k, (x, z) in enumerate(points, start=1)
            ],
            "elements": [
                ForceBeamColumn(id=k, nodes=pair, section_id=1)
                for k, pair in enumerate(members, start=1)
            ],
        }
    )
    project.load_patterns[0].nodal_loads = [
        NodalLoad(node_id=3, forces=(0.0, 0.0, 600e3, 0.0, 0.0, 0.0)),
        NodalLoad(node_id=6, forces=(0.0, 0.0, -600e3, 0.0, 0.0, 0.0)),
    ]
    report = concrete_frame_check(project, _solve(project), project.design)
    ratio = {j.node_id: j.scwb for j in report.joints if j.scwb is not None}
    assert ratio[2] > 1.1 * ratio[5]


def test_u_frames_take_the_compression_of_the_chords() -> None:
    project = load_project(EXAMPLES / "footbridge_72ft.osmodel")
    results = {
        case.id: OpenSeesRunner(project).run(case)
        for case in project.analyses
        if case.type == "Static"
    }
    down = u_frame_report(project, results)
    assert all(v.average_compression > 0.0 for v in down.verticals)
    # The same bridge loaded upwards: its top chords are pulled.
    lifted = copy.deepcopy(results)
    for found in lifted.values():
        for forces in found.element_forces.values():
            forces *= -1.0
    up = u_frame_report(project, lifted)
    assert max(v.average_compression for v in up.verticals) < 0.05 * max(
        v.average_compression for v in down.verticals
    )
