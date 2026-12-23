"""Reinforced concrete design: ACI 318."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from opensees_studio.services.verification.base import Case, Check, run_case
from opensees_studio.services.verification.sources import (
    ACI_318_19,
    READ,
    SEAOC_V3,
    STRUCTUREPOINT_FLAT_PLATE,
    Citation,
)

ACI_B, ACI_H, ACI_COVER, ACI_SPAN, ACI_W = 0.3, 0.5, 0.06, 6.0, -60e3
ACI_FC, ACI_FY = 28e6, 420e6
ACI_AS = 3 * math.pi * 0.02**2 / 4


def aci_beam_project() -> Any:
    """The D-15 beam: 300 x 500 mm, 3 φ20 at d = 440 mm, 6 m span, 60 kN/m factored."""
    from opensees_studio.core import (
        Concrete02,
        ElasticBeamColumn,
        ElasticSection,
        FiberSection,
        LinearTimeSeries,
        Node,
        PlainLoadPattern,
        Project,
        RectangularPatch,
        StaticCase,
        Steel02,
        StraightLayer,
        UniformElementLoad,
    )

    B, H, COVER, SPAN, W = ACI_B, ACI_H, ACI_COVER, ACI_SPAN, ACI_W
    FC, FY, AS = ACI_FC, ACI_FY, ACI_AS
    fibre = FiberSection(
        id=1,
        name="Beam 300x500",
        GJ=1e8,
        patches=[
            RectangularPatch(
                material_id=1, n_fib_y=100, n_fib_z=10, y_i=-H / 2, z_i=-B / 2, y_j=H / 2, z_j=B / 2
            )
        ],
        layers=[
            StraightLayer(
                material_id=2,
                n_bars=3,
                bar_area=AS / 3,
                y_start=-H / 2 + COVER,
                z_start=-0.1,
                y_end=-H / 2 + COVER,
                z_end=0.1,
            )
        ],
    )
    elastic = ElasticSection(
        id=2,
        name="Beam 300x500 (elastic, 0.35 Ig)",
        E=25e9,
        A=B * H,
        Iz=0.35 * B * H**3 / 12,
        Iy=H * B**3 / 12,
        G=10e9,
        J=1e-3,
    )
    pin, roller = (
        (True, False, True, False, False, False),
        (False, False, True, False, False, False),
    )
    return Project(
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=pin),
            Node(id=2, coords=(SPAN / 2, 0.0, 0.0)),
            Node(id=3, coords=(SPAN, 0.0, 0.0), restraint=roller),
        ],
        materials=[
            Concrete02.model_validate(
                {
                    "id": 1,
                    "fpc": -FC,
                    "epsc0": -0.002,
                    "fpcu": 0.0,
                    "epsU": -0.005,
                    "lambda": 0.1,
                    "ft": 2e6,
                    "Ets": 1e9,
                }
            ),
            Steel02(id=2, Fy=FY, E0=200e9, b=0.01),
        ],
        sections=[fibre, elastic],
        elements=[
            ElasticBeamColumn(id=1, nodes=(1, 2), section_id=2),
            ElasticBeamColumn(id=2, nodes=(2, 3), section_id=2),
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                element_loads=[UniformElementLoad(element_id=k, wy=W) for k in (1, 2)],
            )
        ],
        analyses=[StaticCase(id=1, name="1.2D+1.6L", pattern_ids=[1])],
    )


def _aci_beam_and_column() -> list[Check]:
    AS, COVER, FC, FY, SPAN, W, B, H = (
        ACI_AS,
        ACI_COVER,
        ACI_FC,
        ACI_FY,
        ACI_SPAN,
        ACI_W,
        ACI_B,
        ACI_H,
    )
    _beam = aci_beam_project

    from opensees_studio.core.design.aci318 import RcSection, interaction_curve
    from opensees_studio.services.concrete_design import concrete_frame_check

    project = _beam()
    case = project.analyses[0]
    report = concrete_frame_check(project, {case.id: run_case(project, case)})
    ratios = next(m for m in report.members if m.element_id == 1).ratios
    d = H - COVER
    a = AS * FY / (0.85 * FC * B)
    flexure = abs(W) * SPAN**2 / 8 / (0.9 * AS * FY * (d - a / 2))
    vc = 0.17 * math.sqrt(28.0) * 1e6 * B * d
    vs = 157e-6 * 420e6 * d / 0.150
    shear = abs(W) * SPAN / 2 / (0.75 * (vc + vs))
    # Column by strain compatibility, against the hand balanced point.
    ny, nz = 100, 30
    ys = (np.arange(ny) + 0.5) / ny * H - H / 2
    zs = (np.arange(nz) + 0.5) / nz * B - B / 2
    grid_y, grid_z = np.meshgrid(ys, zs, indexing="ij")
    concrete = np.column_stack(
        [grid_y.ravel(), grid_z.ravel(), np.full(grid_y.size, B * H / (ny * nz))]
    )
    bar = math.pi * 0.02**2 / 4
    bars = np.array([[y, z, bar] for y in (-H / 2 + 0.06, H / 2 - 0.06) for z in (-0.09, 0.09)])
    section = RcSection(concrete=concrete, bars=bars, fc=FC, fy=FY, es=200e9)
    eps_y = FY / 200e9
    c = d * 0.003 / (0.003 + eps_y)
    block = section.beta1 * c
    fs = min(0.003 * (c - 0.06) / c * 200e9, FY)
    p_b = 0.85 * FC * block * B + (fs - 0.85 * FC) * 2 * bar - FY * 2 * bar
    curve = interaction_curve(section, "y", points=2000)
    balanced = min(curve, key=lambda p: abs(p.eps_t - eps_y))
    p0 = 0.85 * FC * (B * H - 4 * bar) + FY * 4 * bar
    return [
        Check(
            "Beam flexure ratio Mu / φMn", "-", ratios["Flexure M3 with axial force"], flexure, 1e-2
        ),
        Check("Beam shear ratio Vu / φVn", "-", ratios["Shear V2"], shear, 2e-2),
        Check("Column P0", "N", section.p0, p0, 1e-9),
        Check("Column balanced Pb", "N", balanced.pn, p_b, 1e-3),
    ]


def _special_wall() -> list[Check]:
    from opensees_studio.core.design import aci318_walls as walls
    from opensees_studio.core.design.aci318 import interaction_curve
    from opensees_studio.core.design.aci318_ch18 import nominal_moment
    from opensees_studio.core.design.wall_model import BarLine, WallSection
    from opensees_studio.core.units import UnitSystem, stress_scale

    units = UnitSystem.US_IN_KIP
    mpa = stress_scale(UnitSystem.SI_MM_N, units)
    wall = WallSection(
        length=366.0,
        thickness=20.0,
        cover=3.0,
        boundary_bar="#11",
        boundary_lines=[BarLine(distance=3.0, bars=3)]
        + [BarLine(distance=d) for d in (12.0, 21.0, 30.0, 39.0, 48.0, 57.0)],
        web_bar="#8",
        web_spacing=9.0,
        horizontal_bar="#7",
        horizontal_spacing=6.0,
    )
    section = walls.wall_section(wall, fc=5.0, fy=60.0, es=29000.0, units=units, mpa=mpa)
    moment = nominal_moment(interaction_curve(section, "y"), 1180.0, 1.0)
    friction = walls.shear_friction(
        avf=89.5, fy=60.0, nu=1060.0, ac=7320.0, fc=5.0, lam=1.0, mpa=mpa
    )
    steel = float(walls.wall_bars(wall, units).all[:, 2].sum())
    return [
        Check("Neutral axis c", "in", walls.neutral_axis_depth(section, 1060.0), 57.6, 5e-3),
        Check("Mn with Pn = 1180 kip", "kip·ft", moment / 12.0, 86_600.0, 1e-2),
        Check("Steel across the joint Avf", "in2", steel, 89.5, 1e-3),
        Check("Shear friction Vn", "kip", friction / 0.75, 6430.0, 2e-3),
    ]


def _coupling_beams() -> list[Check]:
    from opensees_studio.core.design import aci318_coupling as coupling
    from opensees_studio.core.units import UnitSystem, stress_scale

    mpa = stress_scale(UnitSystem.SI_MM_N, UnitSystem.US_IN_KIP)
    checks = []
    for avd, alpha, printed in (
        (3.16, 37.9, 175.0),
        (6.24, 37.9, 345.0),
        (9.36, 36.0, 495.0),
        (4.0, 53.1, 288.0),
    ):
        strength = coupling.diagonal_strength(
            avd=avd, fy=60.0, alpha=math.radians(alpha), fc=4.0, acw=16.0 * 72.0, mpa=mpa
        )
        checks.append(Check(f"0.75 Vn, Avd = {avd:g} in2", "kip", 0.75 * strength, printed, 1e-2))
    group = (10.5 * 16.0, 9.0 * 14.5)
    whole = (16.0 * 120.0, 14.0 * 118.0)
    for name, bc, (ag, ach), printed in (
        ("each group, short side", 9.0, group, 0.216),
        ("each group, long side", 14.5, group, 0.348),
        ("whole section, short side", 14.0, whole, 0.336),
        ("whole section, long side", 118.0, whole, 2.83),
    ):
        ash = coupling.required_ash(s=4.0, bc=bc, ag=ag, ach=ach, fc=4.0, fyt=60.0)
        checks.append(Check(f"Ash, {name}", "in2", ash, printed, 5e-3))
    return checks


def _flat_plate() -> list[Check]:
    from opensees_studio.core.design import slab, two_way_shear

    inch, kip = 25.4, 4448.2216152605
    psi = kip / inch**2 / 1000.0
    foot = 12.0 * inch
    ftkip = kip * foot
    fc, fy, d, column = 4000.0 * psi, 60_000.0 * psi, 5.75 * inch, 16.0 * inch
    mo = slab.static_moment(193.0 * kip / 1000.0 / foot**2, 14.0 * foot, 18.0 * foot - column)
    strips = {m.section: m for m in slab.ddm_moments(mo, "end")}
    steel = slab.strip_steel(
        49.25 * ftkip, 84.0 * inch, 7.0 * inch, d, fc, fy, 0.20 * inch**2
    ).required
    exterior, positive = strips["exterior_negative"], strips["positive"]
    interior = strips["interior_negative"]
    checks = [
        Check("Static moment Mo", "kip·ft", mo / ftkip, 93.82, 1e-3),
        Check(
            "Exterior negative, column strip", "kip·ft", exterior.column_strip / ftkip, 24.39, 1e-3
        ),
        Check("Positive, column strip", "kip·ft", positive.column_strip / ftkip, 29.27, 1e-3),
        Check("Positive, middle strip", "kip·ft", positive.middle_strip / ftkip, 19.52, 1e-3),
        Check(
            "Interior negative, column strip", "kip·ft", interior.column_strip / ftkip, 49.25, 1e-3
        ),
        Check(
            "Interior negative, middle strip", "kip·ft", interior.middle_strip / ftkip, 16.42, 1e-3
        ),
        Check("Steel for 49.25 kip·ft", "in2", steel / inch**2, 1.98, 5e-3),
    ]
    columns: tuple[tuple[two_way_shear.Position, float, float, float, float, float], ...] = (
        ("interior", 50.08, 7.70, 87.0, 40131.0, 110.12),
        ("edge", 21.70, 37.81, 59.50, 14109.0, 137.20),
        ("corner", 11.71, 20.07, 37.75, 8354.0, 108.37),
    )
    for position, vu, msc, b0, jc, stress in columns:
        found = two_way_shear.check_punching(
            column, column, d, position, vu=vu * kip, msc=msc * ftkip, fc=fc
        )
        name = f"{position.capitalize()} column"
        checks += [
            Check(f"{name}: b0", "in", found.section.b0 / inch, b0, 1e-3),
            Check(f"{name}: Jc", "in4", found.section.jc / inch**4, jc, 1e-3),
            Check(f"{name}: vu", "psi", found.vu / psi, stress, 1e-3),
        ]
    # 0.33 √f'c in MPa is 3.97 √f'c in psi, not 4.
    checks.append(Check("φvc", "psi", found.phi_vc / psi, 189.74, 1e-2))
    return checks


CASES: list[Case] = [
    Case(
        "D-15",
        "ACI 318: reinforced concrete beam and column",
        "Design, ACI 318-19",
        "Beam: φMn = 0.9 As fy (d - a/2), a = As fy / (0.85 f'c b); Vc = 0.17 √f'c bw d, "
        "Vs = Av fyt d / s. Column: P0 = 0.85 f'c (Ag - Ast) + fy Ast and the balanced "
        "point of strain compatibility, by hand.",
        "300 x 500 mm, f'c = 28 MPa, fy = 420 MPa; beam with 3 φ20 at d = 440 mm, simply "
        "supported over 6 m under 60 kN/m, solved and checked by Design → Concrete Frame "
        "Check; column with 4 φ20 at 60 mm from the faces.",
        _aci_beam_and_column,
        source=(
            Citation(
                ACI_318_19,
                item="Sections 21.2, 22.2, 22.4 and 22.5",
                page="405 to 406, 412 to 415, 419 and 424 of the Spanish edition",
                checked=READ,
            ),
        ),
        read="case *1.2D+1.6L*, then Design → Concrete Frame Check: ratios of member B1 (the column has no model)",
    ),
    Case(
        "D-19",
        "Special structural wall",
        "Design, ACI 318-19",
        "Neutral axis and Mn of the base section by strain compatibility, and shear friction "
        "at the construction joint.",
        "Wall of 366 x 20 in., f'c = 5 ksi, fy = 60 ksi, fifteen #11 at each end and #8 at "
        "9 in. in two curtains, Pu = 1060 kip.",
        _special_wall,
        source=(Citation(SEAOC_V3, item="Design Example 1", page="10, 11 and 24", checked=READ),),
    ),
    Case(
        "D-20",
        "Coupling beams with diagonal bars",
        "Design, ACI 318-19",
        "Vn = 2 Avd fy sin α and the confinement of the diagonals. The example takes φ = 0.75, "
        "so that factor is used here; the program designs with the 0.85 of ACI 318-19.",
        "Coupling beams 16 in. wide and 72 or 120 in. deep, f'c = 4 ksi, fy = 60 ksi.",
        _coupling_beams,
        source=(
            Citation(
                SEAOC_V3,
                item="Design Example 2, Table 2-1 and Part 9",
                page="33, 64 and 67",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-21",
        "Two-way flat plate: direct design and punching",
        "Design, ACI 318",
        "Moments of the strips, steel, and the punching stresses at an interior, an edge and "
        "a corner column. The example is to ACI 318-14; ACI 318-19 gives the same here.",
        "Panels of 18 x 14 ft, 7 in. slab, 16 in. columns, f'c = 4 ksi, fy = 60 ksi, qu = 193 psf.",
        _flat_plate,
        source=(
            Citation(
                STRUCTUREPOINT_FLAT_PLATE,
                page="9, 11 and 37 to 42",
                checked=READ,
            ),
        ),
    ),
]
