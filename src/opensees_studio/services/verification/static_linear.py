"""Linear static analysis: closed-form and published solutions."""

from __future__ import annotations

import math
from typing import Any

from opensees_studio.services.verification.base import (
    NU,
    Case,
    Check,
    E,
    G,
    frame_2d,
    run_case,
    static,
)
from opensees_studio.services.verification.references import navier_plate_coefficient
from opensees_studio.services.verification.sources import (
    AISC_360_16,
    AWC_DA6,
    MACNEAL_HARDER,
    PLACE_ONLY,
    READ,
    TIMOSHENKO_I,
    TIMOSHENKO_PLATES,
    Citation,
)


def _cantilever_tip() -> list[Check]:
    from opensees_studio.core import NodalLoad, PlainLoadPattern

    L, P, A, I = 4.0, 10e3, 0.01, 8e-5  # noqa: E741
    project = frame_2d(
        [(0.0, 0.0), (L, 0.0)], restraints={1: (True, True, True)}, area=A, inertia=I
    )
    load = NodalLoad(node_id=2, forces=(0.0, 0.0, -P, 0.0, 0.0, 0.0))
    r = static(project, PlainLoadPattern(id=1, name="P", time_series_id=1, nodal_loads=[load]))
    tip = r.node_disp[2][-1]
    base = r.node_reaction[1][-1]
    return [
        Check("Tip deflection", "m", -tip[1], P * L**3 / (3 * E * I), 1e-9),
        Check("Tip rotation", "rad", abs(tip[2]), P * L**2 / (2 * E * I), 1e-9),
        Check("Base shear", "N", base[1], P, 1e-9),
        Check("Base moment", "N·m", abs(base[2]), P * L, 1e-9),
    ]


def _cantilever_udl() -> list[Check]:
    from opensees_studio.core import PlainLoadPattern, UniformElementLoad

    L, w, A, I, n = 4.0, 5e3, 0.01, 8e-5, 4  # noqa: E741
    project = frame_2d(
        [(L * k / n, 0.0) for k in range(n + 1)],
        restraints={1: (True, True, True)},
        area=A,
        inertia=I,
    )
    loads = [UniformElementLoad(element_id=k, wy=-w) for k in range(1, n + 1)]
    r = static(project, PlainLoadPattern(id=1, name="w", time_series_id=1, element_loads=loads))
    base = r.node_reaction[1][-1]
    return [
        Check("Tip deflection", "m", -r.node_disp[n + 1][-1][1], w * L**4 / (8 * E * I), 1e-9),
        Check("Base shear", "N", base[1], w * L, 1e-9),
        Check("Base moment", "N·m", abs(base[2]), w * L**2 / 2, 1e-9),
    ]


def _simply_supported_udl() -> list[Check]:
    from opensees_studio.core import PlainLoadPattern, UniformElementLoad

    L, w, A, I = 6.0, 8e3, 0.01, 8e-5  # noqa: E741
    project = frame_2d(
        [(0.0, 0.0), (L / 2, 0.0), (L, 0.0)],
        restraints={1: (True, True, False), 3: (False, True, False)},
        area=A,
        inertia=I,
    )
    loads = [UniformElementLoad(element_id=k, wy=-w) for k in (1, 2)]
    r = static(project, PlainLoadPattern(id=1, name="w", time_series_id=1, element_loads=loads))
    return [
        Check(
            "Midspan deflection", "m", -r.node_disp[2][-1][1], 5 * w * L**4 / (384 * E * I), 1e-9
        ),
        Check("Support reaction", "N", r.node_reaction[1][-1][1], w * L / 2, 1e-9),
        Check("End rotation", "rad", abs(r.node_disp[1][-1][2]), w * L**3 / (24 * E * I), 1e-9),
    ]


def _fixed_fixed_udl() -> list[Check]:
    from opensees_studio.core import PlainLoadPattern, UniformElementLoad

    L, w, A, I = 6.0, 8e3, 0.01, 8e-5  # noqa: E741
    project = frame_2d(
        [(0.0, 0.0), (L / 2, 0.0), (L, 0.0)],
        restraints={1: (True, True, True), 3: (True, True, True)},
        area=A,
        inertia=I,
    )
    loads = [UniformElementLoad(element_id=k, wy=-w) for k in (1, 2)]
    r = static(project, PlainLoadPattern(id=1, name="w", time_series_id=1, element_loads=loads))
    return [
        Check("Midspan deflection", "m", -r.node_disp[2][-1][1], w * L**4 / (384 * E * I), 1e-9),
        Check("End moment", "N·m", abs(r.node_reaction[1][-1][2]), w * L**2 / 12, 1e-9),
        Check("End shear", "N", r.node_reaction[3][-1][1], w * L / 2, 1e-9),
    ]


def _timoshenko_cantilever() -> list[Check]:
    from opensees_studio.core import NodalLoad, PlainLoadPattern

    # A deep, short member: shear deformation is a fifth of the deflection.
    L, P, b, h = 1.0, 100e3, 0.2, 0.5
    A, I, As = b * h, b * h**3 / 12, 5 / 6 * b * h  # noqa: E741
    project = frame_2d(
        [(0.0, 0.0), (L, 0.0)], restraints={1: (True, True, True)}, area=A, inertia=I, shear_area=As
    )
    load = NodalLoad(node_id=2, forces=(0.0, 0.0, -P, 0.0, 0.0, 0.0))
    r = static(project, PlainLoadPattern(id=1, name="P", time_series_id=1, nodal_loads=[load]))
    bending = P * L**3 / (3 * E * I)
    shear = P * L / (G * As)
    return [
        Check(
            "Tip deflection (bending + shear)", "m", -r.node_disp[2][-1][1], bending + shear, 1e-9
        ),
    ]


def _cantilever_3d() -> list[Check]:
    from opensees_studio.core import (
        ElasticBeamColumn,
        ElasticSection,
        NodalLoad,
        Node,
        PlainLoadPattern,
        Project,
    )

    L, A, Iz, Iy, J = 3.0, 0.01, 1.2e-4, 4.0e-5, 2.0e-6
    Fy, Fz, T = 2e3, 3e3, 1e3
    project = Project(
        ndm=3,
        ndf=6,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True,) * 6),
            Node(id=2, coords=(L, 0.0, 0.0)),
        ],
        sections=[ElasticSection(id=1, name="S", E=E, G=G, A=A, Iz=Iz, Iy=Iy, J=J)],
        elements=[ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1)],
    )
    load = NodalLoad(node_id=2, forces=(0.0, Fy, Fz, T, 0.0, 0.0))
    r = static(project, PlainLoadPattern(id=1, name="P", time_series_id=1, nodal_loads=[load]))
    tip = r.node_disp[2][-1]
    # A beam along X has local y = global Y and local z = global Z (vecxz = Z):
    # a load along Y bends about local z (Iz), a load along Z about local y (Iy).
    return [
        Check("Deflection along Y (Iz)", "m", tip[1], Fy * L**3 / (3 * E * Iz), 1e-9),
        Check("Deflection along Z (Iy)", "m", tip[2], Fz * L**3 / (3 * E * Iy), 1e-9),
        Check("Twist", "rad", tip[3], T * L / (G * J), 1e-9),
    ]


def _two_bar_truss() -> list[Check]:
    from opensees_studio.core import (
        ElasticUniaxial,
        NodalLoad,
        Node,
        PlainLoadPattern,
        Project,
        TrussElement,
    )

    span, rise, A, P = 4.0, 1.5, 1e-3, 50e3
    length = math.hypot(span / 2, rise)
    sin = rise / length
    project = Project(
        ndm=2,
        ndf=2,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True, False, True, False, False, False)),
            Node(id=2, coords=(span, 0.0, 0.0), restraint=(True, False, True, False, False, False)),
            Node(id=3, coords=(span / 2, 0.0, rise)),
        ],
        materials=[ElasticUniaxial(id=1, name="Steel", E=E)],
        elements=[
            TrussElement(id=1, nodes=(1, 3), area=A, material_id=1),
            TrussElement(id=2, nodes=(2, 3), area=A, material_id=1),
        ],
    )
    load = NodalLoad(node_id=3, forces=(0.0, 0.0, -P, 0.0, 0.0, 0.0))
    r = static(project, PlainLoadPattern(id=1, name="P", time_series_id=1, nodal_loads=[load]))
    force = P / (2 * sin)
    return [
        Check(
            "Apex deflection", "m", -r.node_disp[3][-1][1], P * length / (2 * E * A * sin**2), 1e-9
        ),
        Check("Vertical reaction", "N", r.node_reaction[1][-1][1], P / 2, 1e-9),
        Check(
            "Horizontal reaction (bar force × cos θ)",
            "N",
            abs(r.node_reaction[1][-1][0]),
            force * (span / 2) / length,
            1e-9,
        ),
    ]


def _settlement() -> list[Check]:
    from opensees_studio.core import ImposedDisplacement, PlainLoadPattern

    L, A, I, delta = 5.0, 0.01, 8e-5, 0.01  # noqa: E741
    # The midspan joint gives the solver free DOFs (a single member between two
    # fixed ends has none).
    project = frame_2d(
        [(0.0, 0.0), (L / 2, 0.0), (L, 0.0)],
        restraints={1: (True, True, True), 3: (True, True, True)},
        area=A,
        inertia=I,
    )
    settle = ImposedDisplacement(node_id=3, dof=2, value=-delta)
    r = static(
        project,
        PlainLoadPattern(id=1, name="Settle", time_series_id=1, imposed_displacements=[settle]),
    )
    return [
        Check("Settled end displacement", "m", -r.node_disp[3][-1][1], delta, 1e-12),
        Check("Midspan displacement (Δ/2)", "m", -r.node_disp[2][-1][1], delta / 2, 1e-9),
        Check("End shear", "N", abs(r.node_reaction[1][-1][1]), 12 * E * I * delta / L**3, 1e-9),
        Check("End moment", "N·m", abs(r.node_reaction[1][-1][2]), 6 * E * I * delta / L**2, 1e-9),
    ]


def _thermal() -> list[Check]:
    from opensees_studio.core import LinearTimeSeries, PlainLoadPattern, TemperatureLoad
    from opensees_studio.services.element_forces import ForceComponent, extract_diagram_data

    L, A, I, alpha, dt, g = 4.0, 0.01, 1e-4, 1.2e-5, 30.0, 100.0  # noqa: E741

    def solve(restraints: dict[int, tuple[bool, bool, bool]], **load: float) -> tuple[Any, Any]:
        project = frame_2d(
            [(0.0, 0.0), (L / 2, 0.0), (L, 0.0)], restraints=restraints, area=A, inertia=I
        )
        project.time_series.append(LinearTimeSeries(id=1, name="Ramp"))
        pattern = PlainLoadPattern(
            id=1,
            name="Heat",
            time_series_id=1,
            temperature_loads=[TemperatureLoad(element_id=k, alpha=alpha, **load) for k in (1, 2)],
        )
        project.load_patterns.append(pattern)
        from opensees_studio.core import StaticCase

        case = StaticCase(id=1, name="Heat", pattern_ids=[1])
        project.analyses.append(case)
        return project, run_case(project, case)

    _, free_r = solve({1: (True, True, True)}, uniform=dt, gradient_y=g)
    held, held_r = solve({1: (True, True, True), 3: (True, True, True)}, uniform=dt, gradient_y=g)
    # The diagram is tension positive: the compression is minus its value.
    axial = -extract_diagram_data(held, held_r, ForceComponent.N).values_i[0]
    moment = extract_diagram_data(held, held_r, ForceComponent.M3).values_i[0]
    return [
        Check("Free end: elongation α ΔT L", "m", free_r.node_disp[3][-1][0], alpha * dt * L, 1e-9),
        Check(
            "Free end: deflection α g L²/2",
            "m",
            -free_r.node_disp[3][-1][1],
            alpha * g * L**2 / 2,
            1e-9,
        ),
        Check("Held: axial compression EA α ΔT", "N", float(axial), E * A * alpha * dt, 1e-9),
        Check("Held: moment EI α g", "N·m", abs(float(moment)), E * I * alpha * g, 1e-9),
    ]


def _two_span_end_reaction(x: float, span: float) -> float:
    """End reaction of a two-span continuous beam, unit load at x in the first span."""
    middle = x * (3 * span**2 - x**2) / (2 * span**3)
    # Moments about the far support C (at 2L): 2L R_A + L R_B = 2L - x.
    return 1.0 - x / (2 * span) - middle / 2


def _influence_lines() -> list[Check]:
    from opensees_studio.core import InfluenceLineCase
    from opensees_studio.core.analysis import Axle
    from opensees_studio.services.influence import influence_line, vehicle_envelope

    span, A, I = 8.0, 0.01, 1e-4  # noqa: E741
    project = frame_2d(
        [(k * span / 2, 0.0) for k in range(5)],
        restraints={1: (True, True, False), 3: (False, True, False), 5: (False, True, False)},
        area=A,
        inertia=I,
    )
    case = InfluenceLineCase(id=1, name="IL", path=[1, 2, 3, 4], stations=8)
    project.analyses.append(case)
    results = run_case(project, case)
    middle = influence_line(project, results, "reaction", 3, "Uz")
    at = {round(float(d), 9): k for k, d in enumerate(results.distances)}
    quarter = middle[at[span / 2]]
    first = influence_line(project, results, "reaction", 1, "Uz")
    # Two 100 kN axles 2 m apart: R_A peaks with one axle on the support and the
    # other 2 m into the first span.
    a = 2.0
    r_a = first[at[0.0]]
    found = vehicle_envelope(results, first, [Axle(load=100.0), Axle(load=100.0, offset=a)])
    exact_two = 100.0 * (1.0 + _two_span_end_reaction(a, span))
    return [
        Check(
            "Middle reaction, load at mid first span (11/16)", "-", float(quarter), 11 / 16, 1e-9
        ),
        Check("End reaction, load on that support", "-", float(r_a), 1.0, 1e-9),
        Check(
            "End reaction under two 100 kN axles 2 m apart", "kN", found.maximum, exact_two, 1e-9
        ),
    ]


def _plate_of(kind: str) -> list[Check]:
    from opensees_studio.core import (
        QUAD_SHELL_CLASSES,
        TRI_SHELL_CLASSES,
        ElasticMembranePlateSection,
        LinearTimeSeries,
        Node,
        PlainLoadPattern,
        Project,
        StaticCase,
        SurfaceLoad,
    )

    a, h, q, n = 2.0, 0.02, 1e3, 16
    step = a / n
    nodes = []
    for j in range(n + 1):
        for i in range(n + 1):
            edge = i in (0, n) or j in (0, n)
            nodes.append(
                Node(
                    id=j * (n + 1) + i + 1,
                    coords=(i * step, j * step, 0.0),
                    restraint=(edge, edge, edge, False, False, False),
                )
            )
    elements: list[Any] = []
    for j in range(n):
        for i in range(n):
            first = j * (n + 1) + i + 1
            c0, c1, c2, c3 = first, first + 1, first + n + 2, first + n + 1
            if kind in TRI_SHELL_CLASSES:
                tri = TRI_SHELL_CLASSES[kind]
                elements.append(tri(id=len(elements) + 1, nodes=(c0, c1, c2), section_id=1))
                elements.append(tri(id=len(elements) + 1, nodes=(c0, c2, c3), section_id=1))
            else:
                quad = QUAD_SHELL_CLASSES[kind]
                elements.append(quad(id=len(elements) + 1, nodes=(c0, c1, c2, c3), section_id=1))
    project = Project(
        ndm=3,
        ndf=6,
        nodes=nodes,
        sections=[ElasticMembranePlateSection(id=1, name="Plate", E=E, nu=NU, h=h)],
        elements=elements,
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="q",
                time_series_id=1,
                surface_loads=[
                    SurfaceLoad(element_id=e.id, value=-q, direction="Z") for e in elements
                ],
            )
        ],
    )
    case = StaticCase(id=1, name="q", pattern_ids=[1])
    project.analyses.append(case)
    r = run_case(project, case)
    centre = (n // 2) * (n + 1) + n // 2 + 1
    D = E * h**3 / (12 * (1 - NU**2))
    label = "" if kind == "ShellMITC4" else f" — {kind}"
    return [
        Check(
            f"Centre deflection (0.00406 q a⁴ / D){label}",
            "m",
            -float(r.node_disp[centre][-1][2]),
            navier_plate_coefficient() * q * a**4 / D,
            1e-2,
        )
    ]


def _plate() -> list[Check]:
    return _plate_of("ShellMITC4")


def _plate_dkg() -> list[Check]:
    return _plate_of("ShellDKGQ") + _plate_of("ShellDKGT")


def _scordelis_lo() -> list[Check]:
    from opensees_studio.core import (
        QUAD_SHELL_CLASSES,
        ElasticMembranePlateSection,
        LinearTimeSeries,
        Node,
        PlainLoadPattern,
        Project,
        StaticCase,
        SurfaceLoad,
    )

    radius, length, half_angle, t, n = 25.0, 50.0, math.radians(40.0), 0.25, 16

    def node_id(i: int, j: int) -> int:
        return j * (n + 1) + i + 1

    checks: list[Check] = []
    for kind, tolerance in (("ShellDKGQ", 2e-2), ("ShellMITC4", 5e-2)):
        nodes = []
        for j in range(n + 1):
            theta = -half_angle + 2 * half_angle * j / n
            for i in range(n + 1):
                end = i in (0, n)
                # Rigid diaphragms at both ends (Uy, Uz); one node holds Ux.
                hold_x = i == 0 and j == n // 2
                nodes.append(
                    Node(
                        id=node_id(i, j),
                        coords=(
                            length * i / n,
                            radius * math.sin(theta),
                            radius * math.cos(theta),
                        ),
                        restraint=(hold_x, end, end, False, False, False),
                    )
                )
        cls = QUAD_SHELL_CLASSES[kind]
        elements: list[Any] = [
            cls(
                id=j * n + i + 1,
                nodes=(node_id(i, j), node_id(i + 1, j), node_id(i + 1, j + 1), node_id(i, j + 1)),
                section_id=1,
            )
            for j in range(n)
            for i in range(n)
        ]
        project = Project(
            ndm=3,
            ndf=6,
            nodes=nodes,
            sections=[ElasticMembranePlateSection(id=1, name="Roof", E=4.32e8, nu=0.0, h=t)],
            elements=elements,
            time_series=[LinearTimeSeries(id=1, name="Ramp")],
            load_patterns=[
                PlainLoadPattern(
                    id=1,
                    name="Weight",
                    time_series_id=1,
                    surface_loads=[
                        SurfaceLoad(element_id=e.id, value=-90.0, direction="Z") for e in elements
                    ],
                )
            ],
        )
        case = StaticCase(id=1, name="Weight", pattern_ids=[1])
        project.analyses.append(case)
        r = run_case(project, case)
        checks.append(
            Check(
                f"Free-edge midspan deflection — {kind}",
                "length",
                -float(r.node_disp[node_id(n // 2, 0)][-1][2]),
                0.3024,
                tolerance,
            )
        )
    return checks


def _staged_column() -> list[Check]:
    from opensees_studio.core import (
        ConstructionStage,
        ElasticBeamColumn,
        ElasticSection,
        LinearTimeSeries,
        NodalLoad,
        Node,
        PlainLoadPattern,
        Project,
        StagedCase,
    )
    from opensees_studio.core.groups import Group

    n, h, area, load = 4, 3.0, 0.16, 500e3
    project = Project(
        ndm=2,
        ndf=3,
        nodes=[
            Node(
                id=k + 1,
                coords=(0.0, 0.0, h * k),
                restraint=(True,) * 6 if k == 0 else (False,) * 6,
            )
            for k in range(n + 1)
        ],
        sections=[ElasticSection(id=1, E=E, A=area, Iz=1e-3, Iy=1e-3, G=E / 2.6, J=1e-3)],
        elements=[
            ElasticBeamColumn(id=k + 1, nodes=(k + 1, k + 2), section_id=1) for k in range(n)
        ],
        groups=[Group(id=k + 1, name=f"Storey {k + 1}", element_ids=[k + 1]) for k in range(n)],
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
        load_patterns=[
            PlainLoadPattern(
                id=k + 1,
                name=f"Level {k + 1}",
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=k + 2, forces=(0, 0, -load, 0, 0, 0))],
            )
            for k in range(n)
        ],
    )
    case = StagedCase(
        id=1,
        name="Storey by storey",
        stages=[
            ConstructionStage(name=f"Storey {k + 1}", add_group_ids=[k + 1], pattern_ids=[k + 1])
            for k in range(n)
        ],
    )
    project.analyses.append(case)
    r = run_case(project, case)
    unit = load * h / (E * area)
    return [
        Check(
            f"Shortening of level {k} since it was built (k (N - k + 1) P h / EA)",
            "m",
            -float(r.node_disp[k + 1][-1][1]),
            k * (n - k + 1) * unit,
            1e-3,
        )
        for k in (1, 2, 4)
    ]


def _chained_cases() -> list[Check]:
    from opensees_studio.core import LinearTimeSeries, NodalLoad, PlainLoadPattern, StaticCase

    L, A, I = 4.0, 0.01, 8e-5  # noqa: E741
    forces = (100e3, 20e3, 1e3)
    project = frame_2d(
        [(0.0, 0.0), (L, 0.0)], restraints={1: (True, True, True)}, area=A, inertia=I
    )
    project.time_series.append(LinearTimeSeries(id=1, name="Ramp"))
    for k, force in enumerate(forces, start=1):
        load = NodalLoad(node_id=2, forces=(0.0, 0.0, -force, 0.0, 0.0, 0.0))
        project.load_patterns.append(
            PlainLoadPattern(id=k, name=f"P{k}", time_series_id=1, nodal_loads=[load])
        )
        project.analyses.append(
            StaticCase(
                id=k,
                name=f"Case {k}",
                pattern_ids=[k],
                preload_case_ids=[k - 1] if k > 1 else [],
            )
        )
    r = run_case(project, project.analyses[-1])
    total = sum(forces)
    return [
        Check("Base shear of the third case", "N", r.node_reaction[1][-1][1], total, 1e-9),
        Check(
            "Tip deflection of the third case",
            "m",
            -r.node_disp[2][-1][1],
            total * L**3 / (3 * E * I),
            1e-9,
        ),
    ]


def _factored_combination() -> list[Check]:
    from opensees_studio.core import (
        LinearTimeSeries,
        NodalLoad,
        PlainLoadPattern,
        StaticCase,
        UniformElementLoad,
    )
    from opensees_studio.core.combinations import CombinationTerm, LoadCombination
    from opensees_studio.services.combination import combine_results

    L, A, I, w, P = 4.0, 0.01, 8e-5, 5e3, 10e3  # noqa: E741
    project = frame_2d(
        [(0.0, 0.0), (L, 0.0)], restraints={1: (True, True, True)}, area=A, inertia=I
    )
    project.time_series.append(LinearTimeSeries(id=1, name="Ramp"))
    tip = NodalLoad(node_id=2, forces=(0.0, 0.0, -P, 0.0, 0.0, 0.0))
    project.load_patterns += [
        PlainLoadPattern(
            id=1,
            name="D",
            time_series_id=1,
            element_loads=[UniformElementLoad(element_id=1, wy=-w)],
        ),
        PlainLoadPattern(id=2, name="L", time_series_id=1, nodal_loads=[tip]),
    ]
    dead = StaticCase(id=1, name="D", pattern_ids=[1])
    live = StaticCase(id=2, name="L", pattern_ids=[2])
    reduced = StaticCase(
        id=3, name="0.8E", pattern_ids=[1, 2], pattern_factors=[1.2, 1.6], stiffness_factor=0.8
    )
    project.analyses += [dead, live, reduced]
    combination = LoadCombination(
        id=1,
        name="1.2D+1.6L",
        terms=[CombinationTerm(ref_id=1, factor=1.2), CombinationTerm(ref_id=2, factor=1.6)],
    )
    project.combinations.append(combination)
    results = {case.id: run_case(project, case) for case in (dead, live)}
    combined = combine_results(project, combination.id, results).max
    softer = run_case(project, reduced)
    moment = 1.2 * w * L**2 / 2 + 1.6 * P * L
    drop = 1.2 * w * L**4 / (8 * E * I) + 1.6 * P * L**3 / (3 * E * I)
    return [
        Check(
            "1.2D + 1.6L: base moment", "N·m", abs(combined.node_reaction[1][-1][2]), moment, 1e-9
        ),
        Check("1.2D + 1.6L: tip deflection", "m", -combined.node_disp[2][-1][1], drop, 1e-9),
        Check(
            "0.8 E, one case: tip deflection", "m", -softer.node_disp[2][-1][1], drop / 0.8, 1e-9
        ),
        Check(
            "0.8 E, one case: base moment", "N·m", abs(softer.node_reaction[1][-1][2]), moment, 1e-9
        ),
    ]


CASES: list[Case] = [
    Case(
        "V-01",
        "Cantilever with a tip load",
        "Static, beams",
        "Euler-Bernoulli beam theory: δ = PL³/3EI, θ = PL²/2EI.",
        "2D cantilever, L = 4 m, one elastic beam-column; P = 10 kN down at the tip.",
        _cantilever_tip,
        source=(
            Citation(
                AWC_DA6,
                item="Figure 13",
                page="10",
                checked=PLACE_ONLY,
            ),
        ),
        read="case *Static*: displacement Uz and rotation Ry of joint N2; reactions Fz and My of joint N1",
    ),
    Case(
        "V-02",
        "Cantilever with a uniform load",
        "Static, beams",
        "δ = wL⁴/8EI, M = wL²/2.",
        "2D cantilever, L = 4 m in 4 members, w = 5 kN/m as element loads.",
        _cantilever_udl,
        source=(
            Citation(
                AWC_DA6,
                item="Figure 12",
                page="9",
                checked=PLACE_ONLY,
            ),
        ),
        read="case *Static*: displacement Uz of joint N5; reactions Fz and My of joint N1",
    ),
    Case(
        "V-03",
        "Simply supported beam, uniform load",
        "Static, beams",
        "δ = 5wL⁴/384EI, R = wL/2, θ = wL³/24EI.",
        "2D beam, L = 6 m in 2 members, pin and roller, w = 8 kN/m.",
        _simply_supported_udl,
        source=(
            Citation(
                AWC_DA6,
                item="Figure 1",
                page="4",
                checked=PLACE_ONLY,
            ),
        ),
        read="case *Static*: displacement Uz of joint N2; reaction Fz and rotation Ry of joint N1",
    ),
    Case(
        "V-04",
        "Fixed-fixed beam, uniform load",
        "Static, beams",
        "δ = wL⁴/384EI, M = wL²/12.",
        "2D beam, L = 6 m in 2 members, both ends fixed, w = 8 kN/m.",
        _fixed_fixed_udl,
        source=(
            Citation(
                AWC_DA6,
                item="Figure 23",
                page="15",
                checked=PLACE_ONLY,
            ),
        ),
        read="case *Static*: displacement Uz of joint N2; reaction My of joint N1 and Fz of joint N3",
    ),
    Case(
        "V-05",
        "Timoshenko cantilever",
        "Static, beams",
        "δ = PL³/3EI + PL/(G·As), As = 5/6 bh.",
        "2D cantilever 0.2 × 0.5 m, L = 1 m, section with a shear area "
        "(run as `ElasticTimoshenkoBeam`).",
        _timoshenko_cantilever,
        source=(),
        read="case *Static*: displacement Uz of joint N2",
    ),
    Case(
        "V-06",
        "3D cantilever: biaxial bending and torsion",
        "Static, beams",
        "δy = FyL³/3EIz, δz = FzL³/3EIy, φ = TL/GJ.",
        "3D cantilever along X, L = 3 m, Iz = 3 Iy; tip loads along Y and Z and a torque.",
        _cantilever_3d,
        source=(),
        read="case *Static*: displacements Uy and Uz and rotation Rx of joint N2",
    ),
    Case(
        "V-07",
        "Two-bar truss",
        "Static, trusses",
        "Statics: N = P/(2 sin θ); virtual work: δ = PL/(2EA sin²θ).",
        "2D truss (ndf = 2), span 4 m, rise 1.5 m, P = 50 kN at the apex.",
        _two_bar_truss,
        source=(
            Citation(
                TIMOSHENKO_I,
                item="problem 2",
                page="10",
                checked="ANSYS Verification Manual VM4, which cites it for the same kind of problem",
            ),
        ),
        read="case *Static*: displacement Uz of joint N3; reactions Fx and Fz of joint N1",
    ),
    Case(
        "V-08",
        "Support settlement",
        "Static, imposed displacements",
        "V = 12EIΔ/L³, M = 6EIΔ/L².",
        "2D fixed-fixed beam, L = 5 m in 2 members; the right support settles Δ = 10 mm.",
        _settlement,
        source=(),
        read="case *Static*: displacement Uz of joints N2 and N3; reactions Fz and My of joint N1",
    ),
    Case(
        "V-17",
        "Temperature: uniform change and gradient",
        "Static, temperature loads",
        "Free member: δ = α ΔT L, w = α g L²/2. Member held at both ends: N = EA α ΔT, M = EI α g.",
        "2D member, L = 4 m in two members, ΔT = 30 °C and a gradient of 100 °C/m "
        "across local y, α = 1.2e-5; once as a cantilever, once fixed at both ends.",
        _thermal,
        source=(),
        read="case *Heat*: model a, displacements Ux and Uz of joint N3; model b, axial force and moment M3 of member B1",
        models=("free end", "held at both ends"),
    ),
    Case(
        "V-16",
        "Influence lines of a two-span continuous beam",
        "Influence lines, moving loads",
        "Müller-Breslau: R_B = x (3L² - x²)/(2L³), 11/16 at mid first span; "
        "R_A = 1 - x/(2L) - R_B/2 (moments about the far support).",
        "2D beam, two spans of 8 m in four members, a unit load walked over 33 stops; "
        "a vehicle of two 100 kN axles 2 m apart moved across both ways.",
        _influence_lines,
        source=(
            Citation(
                AWC_DA6,
                item="Figures 27 and 28",
                page="17",
                checked=PLACE_ONLY,
            ),
        ),
        read="case *IL*: influence lines of the reaction Fz of joints N1 and N3 (Display → Influence Line), and the vehicle of two axles entered there",
    ),
    Case(
        "V-14",
        "Simply supported square plate, uniform pressure",
        "Shells",
        "Timoshenko & Woinowsky-Krieger, *Theory of Plates and Shells*, Table 8 "
        "(ν = 0.3): w = 0.00406 qa⁴/D; more digits from Navier's double series, summed without OpenSees.",
        "2 × 2 m plate, h = 20 mm, 16 × 16 `ShellMITC4`, all edges simply supported, q = 1 kPa.",
        _plate,
        source=(
            Citation(
                TIMOSHENKO_PLATES,
                item="Table 8",
                checked="BuildSoft Diamonds, *Validation: square plate under uniform load*, which cites the table and the coefficient",
            ),
        ),
        read="case *q*: displacement Uz of joint N145, the centre",
    ),
    Case(
        "V-18",
        "Simply supported plate with DKGQ and DKGT shells",
        "Shells",
        "Timoshenko & Woinowsky-Krieger, Table 8 (ν = 0.3): w = 0.00406 qa⁴/D; more digits from Navier's double series, summed without OpenSees.",
        "The V-14 plate, 16 × 16 `ShellDKGQ`, and the same grid split into 512 `ShellDKGT` "
        "triangles.",
        _plate_dkg,
        source=(
            Citation(
                TIMOSHENKO_PLATES,
                item="Table 8",
                checked="as V-14",
            ),
        ),
        read="case *q*: displacement Uz of joint N145, the centre",
        models=("ShellDKGQ", "ShellDKGT"),
    ),
    Case(
        "V-19",
        "Scordelis-Lo roof",
        "Shells",
        "MacNeal & Harder (1985), *A proposed standard set of problems to test finite "
        "element accuracy*: vertical deflection 0.3024 at the midspan of the free edge.",
        "Any consistent units: cylindrical roof R = 25, L = 50, 80° arc, t = 0.25, E = 4.32e8, ν = 0, weight 90 "
        "per unit area; rigid diaphragms at both ends, free straight edges; 16 × 16 shells, "
        "`ShellDKGQ` (2 %) and `ShellMITC4` (5 %).",
        _scordelis_lo,
        source=(
            Citation(
                MACNEAL_HARDER,
                item="Scordelis-Lo roof",
                checked="Altair OptiStruct verification of the Scordelis-Lo roof, which cites the paper and the value 0.3024",
            ),
        ),
        read="case *Weight*: displacement Uz of joint N9, the middle of a free edge",
        models=("ShellDKGQ", "ShellMITC4"),
    ),
    Case(
        "V-20",
        "Column built storey by storey",
        "Staged construction",
        "Each level is built at its design position after the storeys below have "
        "shortened; it then shortens only under the loads applied after it exists: "
        "Δk = k (N - k + 1) P h / EA, largest at mid-height (a one-shot analysis puts "
        "the largest at the top).",
        "Four storeys of 3 m, EA = 200 GPa × 0.16 m², 500 kN applied at each level as it is "
        "finished; one stage per storey. The 1e-3 tolerance covers each storey being cast "
        "h + Δ long to meet its design level.",
        _staged_column,
        source=(),
        read="case *Storey by storey*, last stage: displacement Uz of joints N2 to N5, measured since each level was built",
    ),
    Case(
        "V-23",
        "Three static cases in a chain",
        "Static, chained cases",
        "Superposition: V = P1 + P2 + P3, δ = VL³/3EI. The oldest load of the chain must still act.",
        "2D cantilever, L = 4 m; case 3 starts from case 2, which starts from case 1; "
        "100, 20 and 1 kN at the tip.",
        _chained_cases,
        source=(),
        read="case *Case 3*: reaction Fz of joint N1 and displacement Uz of joint N2",
    ),
    Case(
        "V-24",
        "Factored combination and reduced stiffness",
        "Static, combinations",
        "M = 1.2 wL²/2 + 1.6 PL, δ = 1.2 wL⁴/8EI + 1.6 PL³/3EI; with 0.8 E the same moment and "
        "δ / 0.8 (AISC 360 C2.3).",
        "2D cantilever, L = 4 m, D = 5 kN/m and L = 10 kN at the tip: as the combination of two "
        "cases, and as one case with pattern factors and a stiffness factor of 0.8.",
        _factored_combination,
        source=(
            Citation(
                AISC_360_16,
                item="Section C2.3",
                page="16.1-26",
                checked=READ,
            ),
        ),
        read="combination *1.2D+1.6L*; case *0.8E*: reaction My of joint N1 and displacement Uz of joint N2",
    ),
]
