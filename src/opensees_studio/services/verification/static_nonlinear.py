"""Nonlinear static analysis: geometry, materials and time-dependent concrete."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from opensees_studio.services.verification.base import Case, Check, E, frame_2d, run_case, static
from opensees_studio.services.verification.sources import (
    CRANDALL_DAHL,
    FIB_MC2010,
    TIMOSHENKO_II,
    Citation,
)


def _p_delta() -> list[Check]:
    from opensees_studio.core import NodalLoad, PlainLoadPattern

    L, A, I, n = 5.0, 0.01, 8e-5, 10  # noqa: E741
    p_cr = math.pi**2 * E * I / (4 * L**2)
    P, H = 0.3 * p_cr, 1e3
    project = frame_2d(
        [(0.0, L * k / n) for k in range(n + 1)],
        restraints={1: (True, True, True)},
        area=A,
        inertia=I,
        geom_transf="PDelta",
    )
    load = NodalLoad(node_id=n + 1, forces=(H, 0.0, -P, 0.0, 0.0, 0.0))
    r = static(
        project,
        PlainLoadPattern(id=1, name="P+H", time_series_id=1, nodal_loads=[load]),
        n_steps=10,
        load_factor_increment=0.1,
        algorithm="Newton",
        tolerance=1e-12,
    )
    k = math.sqrt(P / (E * I))
    exact = H * (math.tan(k * L) - k * L) / (P * k)
    return [
        Check("Tip drift with P = 0.3 Pcr", "m", r.node_disp[n + 1][-1][0], exact, 2e-3),
        Check(
            "Amplification over first order",
            "-",
            r.node_disp[n + 1][-1][0] / (H * L**3 / (3 * E * I)),
            exact / (H * L**3 / (3 * E * I)),
            2e-3,
        ),
    ]


def _elastica() -> list[Check]:
    from opensees_studio.core import NodalLoad, PlainLoadPattern

    length, inertia, area, pieces, steps = 1.0, 8e-5, 0.01, 20, 20
    moment = math.pi * E * inertia / (2.0 * length)  # bends the bar into a quarter circle
    project = frame_2d(
        [(length * k / pieces, 0.0) for k in range(pieces + 1)],
        restraints={1: (True, True, True)},
        area=area,
        inertia=inertia,
        geom_transf="Corotational",
    )
    load = NodalLoad(node_id=pieces + 1, forces=(0.0, 0.0, 0.0, 0.0, -moment, 0.0))
    r = static(
        project,
        PlainLoadPattern(id=1, name="M", time_series_id=1, nodal_loads=[load]),
        n_steps=steps,
        load_factor_increment=1.0 / steps,
        algorithm="Newton",
        tolerance=1e-10,
        max_iter=50,
    )
    tip = r.node_disp[pieces + 1][-1]
    theta = moment * length / (E * inertia)
    return [
        Check(
            "Tip shortening L - L sin(θ)/θ",
            "m",
            -tip[0],
            length - length * math.sin(theta) / theta,
            2e-3,
        ),
        Check(
            "Tip rise L (1 - cos θ)/θ",
            "m",
            abs(tip[1]),
            length * (1 - math.cos(theta)) / theta,
            2e-3,
        ),
        Check("Tip rotation θ = M L / EI", "rad", abs(tip[2]), theta, 1e-6),
    ]


def _plastic_moment() -> list[Check]:
    from opensees_studio.core import (
        ElasticPP,
        FiberSection,
        ForceBeamColumn,
        LinearTimeSeries,
        NodalLoad,
        Node,
        PlainLoadPattern,
        Project,
        PushoverCase,
        RectangularPatch,
    )

    L, b, h, fy = 3.0, 0.3, 0.5, 250e6
    project = Project(
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True, False, True, False, True, False)),
            Node(id=2, coords=(0.0, 0.0, L)),
        ],
        materials=[ElasticPP(id=1, name="EPP", E=E, epsy_pos=fy / E)],
        sections=[
            FiberSection(
                id=1,
                name="Rect",
                patches=[
                    RectangularPatch(
                        material_id=1,
                        n_fib_y=60,
                        n_fib_z=1,
                        y_i=-h / 2,
                        z_i=-b / 2,
                        y_j=h / 2,
                        z_j=b / 2,
                    )
                ],
            )
        ],
        elements=[ForceBeamColumn(id=1, nodes=(1, 2), section_id=1, integration_points=5)],
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="H",
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=2, forces=(1.0, 0.0, 0.0, 0.0, 0.0, 0.0))],
            )
        ],
    )
    yield_disp = (fy / E) * (2 / h) * L**2 / 3
    case = PushoverCase(
        id=1,
        name="Push",
        pattern_ids=[1],
        control_node=2,
        control_dof=1,
        # Not further: once every fibre of the base section has yielded, a perfectly
        # plastic section has no tangent stiffness and the force-based element's
        # section iterations stop converging (the moment then drifts above Mp).
        target_disp=8 * yield_disp,
        step_size=yield_disp / 10,
        base_nodes=[1],
    )
    project.analyses.append(case)
    r = run_case(project, case)
    moment = abs(float(r.base_shear[-1])) * L
    return [
        Check("Base moment at 8 yield drifts (fy b h² / 4)", "N·m", moment, fy * b * h**2 / 4, 1e-3)
    ]


def _creep_column() -> list[Check]:
    from opensees_studio.core import (
        ConstructionStage,
        LinearTimeSeries,
        NodalLoad,
        Node,
        PlainLoadPattern,
        Project,
        StagedCase,
        TrussElement,
    )
    from opensees_studio.core.mc2010 import Mc2010Concrete, tdconcrete_material

    mix = Mc2010Concrete(fcm=38.0, relative_humidity=60.0, h0=200.0, cement="42.5R/52.5N/R")
    area, stress, height = 0.09, -10e6, 3.0
    checks: list[Check] = []
    for label, shrinks in (("creep only", False), ("creep and shrinkage", True)):
        material = tdconcrete_material(mix, 1, name="C30/37")
        if not shrinks:
            material = material.model_copy(update={"epsba": 0.0, "epsda": 0.0})
        project = Project(
            ndm=2,
            ndf=2,
            nodes=[
                Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True,) * 6),
                Node(id=2, coords=(0.0, 0.0, height), restraint=(True,) + (False,) * 5),
            ],
            materials=[material],
            elements=[TrussElement(id=1, nodes=(1, 2), area=area, material_id=1)],
            time_series=[LinearTimeSeries(id=1, name="Ramp")],
            load_patterns=[
                PlainLoadPattern(
                    id=1,
                    name="Sustained",
                    time_series_id=1,
                    nodal_loads=[NodalLoad(node_id=2, forces=(0, 0, stress * area, 0, 0, 0))],
                )
            ],
        )
        case = StagedCase(
            id=1,
            name="Sustained",
            time_dependent=True,
            start_time=28.0,
            algorithm="Newton",
            tolerance=1e-12,
            stages=[
                ConstructionStage(
                    name="Loaded at 28 days", pattern_ids=[1], duration=9972.0, time_steps=400
                )
            ],
        )
        project.analyses.append(case)
        r = run_case(project, case)
        strain = -float(r.node_disp[2][-1][1]) / height
        elastic = stress / (mix.elastic_modulus * 1e6)
        expected = elastic * (1.0 + mix.creep_coefficient(10000.0, 28.0))
        if shrinks:
            expected += mix.shrinkage(10000.0)
        checks.append(Check(f"Strain at 10 000 days, {label}", "-", strain, -expected, 2e-2))
    return checks


def _euler_columns() -> list[Check]:
    from opensees_studio.core import BucklingCase, LinearTimeSeries, NodalLoad, PlainLoadPattern

    L, A, I, n = 6.0, 0.01, 8e-5, 16  # noqa: E741
    # The smallest root of tan x = x, for the column held at one end and pinned at the other.
    root = 4.493409457909064
    ends = (
        ("pinned-pinned, K = 1", (True, True, False), (True, False, False), math.pi),
        ("fixed-free, K = 2", (True, True, True), (False, False, False), math.pi / 2),
        ("fixed-pinned, K = 0.699", (True, True, True), (True, False, False), root),
        ("fixed-fixed, K = 0.5", (True, True, True), (True, False, True), 2 * math.pi),
    )
    checks = []
    for label, bottom, top, k_l in ends:
        project = frame_2d(
            [(0.0, L * k / n) for k in range(n + 1)],
            restraints={1: bottom, n + 1: top},
            area=A,
            inertia=I,
        )
        load = NodalLoad(node_id=n + 1, forces=(0.0, 0.0, -1.0, 0.0, 0.0, 0.0))
        project.time_series.append(LinearTimeSeries(id=1, name="Ramp"))
        project.load_patterns.append(
            PlainLoadPattern(id=1, name="P", time_series_id=1, nodal_loads=[load])
        )
        case = BucklingCase(id=1, name="Buckling", pattern_ids=[1], n_modes=1)
        project.analyses.append(case)
        r = run_case(project, case)
        checks.append(
            Check(f"Pcr, {label}", "N", float(r.load_factors[0]), (k_l / L) ** 2 * E * I, 1e-4)
        )
    return checks


def _push(project: Any, control_node: int, dof: int, target: float, steps: int) -> Any:
    from opensees_studio.core import PushoverCase

    case = PushoverCase(
        id=1,
        name="Push",
        pattern_ids=[1],
        control_node=control_node,
        control_dof=dof,
        target_disp=target,
        step_size=abs(target) / steps,
        tolerance=1e-9,
        max_iter=100,
    )
    project.analyses.append(case)
    return run_case(project, case)


def _three_bar_truss() -> list[Check]:
    from opensees_studio.core import (
        LinearTimeSeries,
        NodalLoad,
        Node,
        PlainLoadPattern,
        Project,
        Steel01,
        TrussElement,
    )

    h, area, fy = 2.0, 1e-3, 250e6
    fixed = (True, False, True, False, False, False)
    # Hardening of 1e-9 E only so that the collapsed truss still has a tangent.
    project = Project(
        ndm=2,
        ndf=2,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0)),
            Node(id=2, coords=(-h, 0.0, h), restraint=fixed),
            Node(id=3, coords=(0.0, 0.0, h), restraint=fixed),
            Node(id=4, coords=(h, 0.0, h), restraint=fixed),
        ],
        materials=[Steel01(id=1, name="S", Fy=fy, E0=E, b=1e-9)],
        elements=[
            TrussElement(id=k, nodes=(k + 1, 1), area=area, material_id=1) for k in (1, 2, 3)
        ],
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="P",
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=1, forces=(0.0, 0.0, -1.0, 0.0, 0.0, 0.0))],
            )
        ],
    )
    first_yield = fy / E * h
    r = _push(project, 1, 2, -4 * first_yield, 40)
    disp = np.abs(r.control_disp)
    # The load is read from the bars, which report [N, 0, N, 0] along their own axis.
    c = math.cos(math.pi / 4)
    load = np.abs(r.element_forces[2][:, 0]) + 2 * np.abs(r.element_forces[1][:, 0]) * c

    def at(ratio: float) -> float:
        return float(np.interp(ratio * first_yield, disp, load))

    return [
        Check(
            "Load at first yield, fy A (1 + 2 cos³θ)",
            "N",
            at(1.0),
            fy * area * (1 + 2 * c**3),
            1e-6,
        ),
        Check(
            "Load at 1.5 δy, one bar yielded",
            "N",
            at(1.5),
            fy * area * (1 + 1.5 * 2 * c**3),
            1e-6,
        ),
        Check("Collapse load, fy A (1 + 2 cos θ)", "N", at(4.0), fy * area * (1 + 2 * c), 1e-6),
    ]


def _snap_through() -> list[Check]:
    from opensees_studio.core import (
        CorotTrussElement,
        ElasticUniaxial,
        LinearTimeSeries,
        NodalLoad,
        Node,
        PlainLoadPattern,
        Project,
    )

    half, rise, area = 2.0, 0.4, 1e-3
    project = Project(
        ndm=2,
        ndf=2,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True, False, True, False, False, False)),
            Node(
                id=2, coords=(half, 0.0, rise), restraint=(True, False, False, False, False, False)
            ),
        ],
        materials=[ElasticUniaxial(id=1, name="S", E=E)],
        elements=[CorotTrussElement(id=1, nodes=(1, 2), area=area, material_id=1)],
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="P",
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=2, forces=(0.0, 0.0, -1.0, 0.0, 0.0, 0.0))],
            )
        ],
    )
    r = _push(project, 2, 2, -2.2 * rise, 440)
    w = np.abs(r.control_disp)
    load = np.asarray(r.element_forces[1])[:, 1]  # this bar reports global end forces
    length = math.hypot(half, rise)
    c0 = half / length
    limit = E * area * (1 - c0 ** (2 / 3)) ** 1.5

    def exact(drop: float) -> float:
        now = math.hypot(half, rise - drop)
        return E * area * (length - now) / length * (rise - drop) / now

    return [
        Check(
            "Limit load of one bar, EA (1 - cos^⅔ α)^1.5",
            "N",
            float(np.max(load[w < rise])),
            limit,
            1e-4,
        ),
        Check(
            "Load at half the rise",
            "N",
            float(np.interp(0.5 * rise, w, load)),
            exact(0.5 * rise),
            1e-6,
        ),
        Check("Lowest load, after the snap", "N", float(np.min(load)), -limit, 1e-4),
        Check(
            "Load past the mirrored shape (w = 2.2 rise)",
            "N",
            float(load[-1]),
            exact(2.2 * rise),
            1e-6,
        ),
    ]


def _portal_collapse() -> list[Check]:
    from opensees_studio.core import (
        ElasticBeamColumn,
        ElasticSection,
        ElasticUniaxial,
        LinearTimeSeries,
        NodalLoad,
        Node,
        PlainLoadPattern,
        Project,
        Steel01,
        ZeroLengthElement,
    )

    h, span, mp, rigid = 3.0, 6.0, 200e3, 1e11
    base = (True, False, True, False, True, False)
    # Columns 1-2 and 4-3 and the beam 2-3; a hinge at each base (1-5, 4-6) and at the
    # top of each column (2-7, 3-8). The moment springs are rigid until Mp.
    project = Project(
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=base),
            Node(id=2, coords=(0.0, 0.0, h)),
            Node(id=3, coords=(span, 0.0, h)),
            Node(id=4, coords=(span, 0.0, 0.0), restraint=base),
            Node(id=5, coords=(0.0, 0.0, 0.0)),
            Node(id=6, coords=(span, 0.0, 0.0)),
            Node(id=7, coords=(0.0, 0.0, h)),
            Node(id=8, coords=(span, 0.0, h)),
        ],
        materials=[
            ElasticUniaxial(id=1, name="Rigid", E=rigid),
            Steel01(id=2, name="Hinge", Fy=mp, E0=rigid, b=1e-9),
        ],
        sections=[ElasticSection(id=1, name="S", E=E, A=0.02, Iz=2e-4)],
        elements=[
            ElasticBeamColumn(id=1, nodes=(5, 7), section_id=1),
            ElasticBeamColumn(id=2, nodes=(6, 8), section_id=1),
            ElasticBeamColumn(id=3, nodes=(2, 3), section_id=1),
            *(
                ZeroLengthElement(id=k, nodes=(a, b), material_ids=(1, 1, 2), dofs=(1, 2, 3))
                for k, (a, b) in enumerate(((1, 5), (4, 6), (7, 2), (8, 3)), start=4)
            ),
        ],
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="H",
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=2, forces=(1.0, 0.0, 0.0, 0.0, 0.0, 0.0))],
            )
        ],
    )
    r = _push(project, 2, 1, 0.2, 200)
    shear = np.abs(r.base_shear)
    # Slope-deflection, columns fixed at the base, beam ratio k = (Ib / L) / (Ic / h).
    k = h / span
    stiffness = 24 * E * 2e-4 / h**3 * (1 + 6 * k) / (4 + 6 * k)
    return [
        Check(
            "Elastic sway stiffness (24 EI/h³)(1 + 6k)/(4 + 6k)",
            "N/m",
            float(shear[1] / r.control_disp[1]),
            stiffness,
            2e-2,
        ),
        Check(
            "Collapse load of the sway mechanism, 4 Mp / h", "N", float(shear[-1]), 4 * mp / h, 1e-4
        ),
    ]


def _tension_only_brace() -> list[Check]:
    from opensees_studio.core import (
        ElasticBeamColumn,
        ElasticSection,
        FrameReleases,
        LinearTimeSeries,
        NodalLoad,
        Node,
        PlainLoadPattern,
        Project,
        StaticCase,
    )
    from opensees_studio.core.geometry.frame_options import EndRelease

    h, span, push, area = 3.0, 4.0, 50e3, 1e-3
    pinned = FrameReleases(i=EndRelease(released=("M3",)), j=EndRelease(released=("M3",)))
    hinge = (True, False, True, False, False, False)
    project = Project(
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=hinge),
            Node(id=2, coords=(span, 0.0, 0.0), restraint=hinge),
            Node(id=3, coords=(0.0, 0.0, h)),
            Node(id=4, coords=(span, 0.0, h)),
        ],
        sections=[
            ElasticSection(id=1, name="Column", E=E, A=0.02, Iz=1e-5),
            ElasticSection(id=2, name="Rod", E=E, A=area, Iz=1e-9),
        ],
        # Whole rods: the application would otherwise join them where they cross.
        elements=[
            ElasticBeamColumn(id=1, nodes=(1, 3), section_id=1),
            ElasticBeamColumn(id=2, nodes=(2, 4), section_id=1),
            ElasticBeamColumn(id=3, nodes=(3, 4), section_id=1, releases=pinned),
            ElasticBeamColumn(id=4, nodes=(1, 4), section_id=2, tension_only=True, auto_mesh=False),
            ElasticBeamColumn(id=5, nodes=(2, 3), section_id=2, tension_only=True, auto_mesh=False),
        ],
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="H",
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=3, forces=(push, 0.0, 0.0, 0.0, 0.0, 0.0))],
            )
        ],
    )
    case = StaticCase(id=1, name="H", pattern_ids=[1])
    project.analyses.append(case)
    r = run_case(project, case)
    cos = span / math.hypot(span, h)
    uplift = push * h / span
    rod = push / cos
    # Virtual work: the rod, the beam (all of H crosses it) and the compressed column.
    drift = push / cos**2 * math.hypot(span, h) / (E * area) + push * span / (E * 0.02)
    drift += push * (h / span) ** 2 * h / (E * 0.02)
    forces = {k: np.atleast_2d(r.element_forces[k])[-1] for k in (4, 5)}
    return [
        Check(
            "Tension of the working diagonal, H / cos θ",
            "N",
            float(np.hypot(*forces[4][:2])),
            rod,
            1e-4,
        ),
        Check(
            "Slack diagonal over the working one",
            "-",
            float(np.hypot(*forces[5][:2])) / rod,
            0.0,
            1e-5,
        ),
        Check(
            "Uplift of the column, H h / L",
            "N",
            abs(float(r.node_reaction[1][-1][1])),
            uplift,
            1e-4,
        ),
        Check(
            "Sway of the loaded joint (virtual work)",
            "m",
            float(r.node_disp[3][-1][0]),
            drift,
            1e-4,
        ),
    ]


CASES: list[Case] = [
    Case(
        "V-09",
        "P-Δ: cantilever column under axial load",
        "Static, second order",
        "Beam-column: δ = H (tan kL - kL)/(P k), k = √(P/EI).",
        "2D column, L = 5 m in 10 members with the `PDelta` transformation; P = 0.3 Pcr "
        "and H = 1 kN at the top, Newton in 10 steps.",
        _p_delta,
        source=(),
        read="case *Static*, last step: displacement Ux of joint N11",
    ),
    Case(
        "V-22",
        "Large rotation: cantilever bent into a quarter circle",
        "Nonlinear geometry",
        "Pure bending of an inextensible elastic bar: "
        "the bar bends into an arc of curvature M/EI; with θ = M L / EI the tip is at "
        "(L sin θ / θ, L (1 - cos θ) / θ).",
        "2D cantilever, L = 1 m in 20 corotational elastic members, a tip moment "
        "M = π EI / (2 L) (θ = 90°) in 20 Newton steps.",
        _elastica,
        source=(),
        read="case *Static*, last step: displacements Ux and Uz and rotation Ry of joint N21",
    ),
    Case(
        "V-15",
        "Plastic moment of a rectangle",
        "Nonlinear, fibre sections",
        "Mp = fy·b·h²/4.",
        "2D cantilever column, L = 3 m, one force-based element with a 60-fibre "
        "0.3 × 0.5 m elastic-perfectly-plastic section, pushed to 8 yield displacements. "
        "Beyond about 10, the fully yielded section has no tangent stiffness and OpenSees' "
        "force-based element no longer converges its section state: give a perfectly "
        "plastic material a little hardening for large drifts.",
        _plastic_moment,
        source=(
            Citation(
                TIMOSHENKO_II,
                item="article 64",
                page="349",
                checked="ANSYS Verification Manual VM24, which cites it for the same kind of problem",
            ),
        ),
        read="case *Push*, last step: base shear times the height of 3 m",
    ),
    Case(
        "V-21",
        "Creep and shrinkage of a concrete column",
        "Staged construction",
        "fib Model Code 2010, 5.1.9.4: ε(t) = stress / Eci · (1 + φ(t, t0)) + εcs(t), with "
        "basic and drying creep and shrinkage counted from casting.",
        "A bar of C30/37 (fcm = 38 MPa, RH 60 %, h0 = 200 mm, cement 42.5R) cast at day 0, "
        "10 MPa of compression at 28 days held to 10 000 days in a time-dependent staged "
        "case, 400 geometric time steps (`TDConcreteMC10`). The 2 % tolerance covers the "
        "explicit time integration of the material.",
        _creep_column,
        source=(
            Citation(
                FIB_MC2010,
                item="5.1.9.4, equations 5.1-61 and 5.1-63 to 5.1-71 (creep), 5.1-76 to 5.1-82 (shrinkage)",
                checked="documentation of the fib *structuralcodes* library, which numbers the equations it programs",
            ),
        ),
        read="case *Sustained*, last step: displacement Uz of joint N2 over the height of 3 m",
        models=("creep only", "creep and shrinkage"),
    ),
    Case(
        "V-25",
        "Euler columns",
        "Buckling",
        "Pcr = π²EI/(KL)²; K = 1, 2, 0.699 (tan x = x) and 0.5.",
        "2D column, L = 6 m in 16 members, a unit load on top, linear buckling case, four pairs "
        "of end conditions.",
        _euler_columns,
        source=(
            Citation(
                TIMOSHENKO_II,
                item="article 29 (hinged ends)",
                page="148",
                checked="ANSYS Verification Manual VM127, which cites it for the same kind of problem",
            ),
        ),
        read="case *Buckling*: load factor of mode 1, the load on top being 1 N",
        models=("pinned-pinned", "fixed-free", "fixed-pinned", "fixed-fixed"),
    ),
    Case(
        "V-26",
        "Three-bar truss to collapse",
        "Nonlinear material",
        "Plastic analysis of the classic three-bar truss: the middle bar yields at "
        "P = fy A (1 + 2 cos³θ), the truss collapses at P = fy A (1 + 2 cos θ).",
        "Three bars of 10 cm², θ = 45°, elastic-perfectly plastic (fy = 250 MPa), pushed to 4 times "
        "the displacement at first yield.",
        _three_bar_truss,
        source=(
            Citation(
                CRANDALL_DAHL,
                item="problem 5.31",
                page="234",
                checked="ANSYS Verification Manual VM11, which cites it for the same kind of problem",
            ),
        ),
        read="case *Push*: axial forces of bars B1, B2 and B3 against the displacement Uz of joint N1; the load is N2 + 2 N1 cos 45°",
    ),
    Case(
        "V-27",
        "Plastic collapse of a portal frame",
        "Nonlinear material",
        "Sway mechanism with four hinges: H h = 4 Mp. Elastic stiffness by slope-deflection, "
        "axial strains neglected (hence 2 %).",
        "Fixed-base portal, h = 3 m, L = 6 m, a hinge of Mp = 200 kN·m at both ends of each "
        "column, pushed to 200 mm (drift 6.7 %).",
        _portal_collapse,
        source=(),
        read="case *Push*: base shear against the displacement Ux of joint N2",
    ),
    Case(
        "V-28",
        "Snap-through of a shallow truss",
        "Nonlinear geometry",
        "von Mises truss: P = EA (L0 - L)/L0 · (a - w)/L per bar; limit load "
        "EA (1 - cos^⅔ α)^1.5, reached at cos α' = cos^⅓ α.",
        "Half of a two-bar truss (half span 2 m, rise 0.4 m, 10 cm²) with a corotational bar, "
        "pushed by displacement control through the limit point to 2.2 times the rise.",
        _snap_through,
        source=(),
        read="case *Push*: vertical force of bar B1 against the displacement Uz of joint N2",
    ),
    Case(
        "V-29",
        "Frame with tension-only X bracing",
        "Nonlinear geometry",
        "Statics: one diagonal carries H / cos θ, the other nothing; drift by virtual work.",
        "One bay 4 × 3 m, hinged bases, two rods of 10 cm² marked tension only, H = 50 kN.",
        _tension_only_brace,
        source=(),
        read="case *H*: axial forces of the diagonals B4 and B5, reaction Fz of joint N1, displacement Ux of joint N3",
    ),
]
