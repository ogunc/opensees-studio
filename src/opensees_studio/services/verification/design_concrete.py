"""Reinforced concrete design: ACI 318."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from opensees_studio.services.verification.base import Case, Check, run_case
from opensees_studio.services.verification.sources import (
    ACI_318_19,
    ACI_318_25,
    ACI_MNL_17_V1,
    READ,
    SEAOC_V3,
    STRUCTUREPOINT_FLAT_PLATE,
    STRUCTUREPOINT_SWAY,
    STRUCTUREPOINT_TORSION,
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


def _handbook_beams() -> list[Check]:
    """Beam Examples 1, 3, 4, 8 and 9 of the handbook: psi, in., lb."""
    from opensees_studio.core.design import aci318_torsion as torsion
    from opensees_studio.core.design.aci318 import (
        RcSection,
        ShearReinforcement,
        check_station,
        design_moment_capacity,
        interaction_curve,
    )
    from opensees_studio.core.design.rc_shapes import RectGeometry

    mpa, mm, fc, fy, ft_kip = 145.0377, 1.0 / 25.4, 5000.0, 60_000.0, 12_000.0

    def floor_beam(d: float, area: float, minus: float, plus: float) -> tuple[Any, Any]:
        """The 18 x 30 in. web with a 7 in. slab reaching ``minus`` and ``plus`` beyond it."""
        n, width = 300, 18.0 + minus + plus
        dy = 30.0 / n
        y = 15.0 - (np.arange(n) + 0.5) * dy
        wide = y > 8.0
        middle = np.where(wide, (plus - minus) / 2.0, 0.0)
        across = np.where(wide, width, 18.0)
        concrete = np.vstack(
            [np.column_stack((y, middle + k * across / 4.0, across * dy / 2.0)) for k in (-1, 1)]
        )
        bars = np.array([[15.0 - d, z, area / 2.0] for z in (-6.0, 6.0)])
        section = RcSection(concrete, bars, fc=fc, fy=fy, es=29e6, mpa=mpa)
        geometry = RectGeometry(30.0, 18.0, 0.0, 0.0, 2.0, hf=7.0, overhangs=(minus, plus))
        return section, geometry

    def moment(d: float, area: float, minus: float, plus: float) -> float:
        section, _ = floor_beam(d, area, minus, plus)
        curve = interaction_curve(section, "y")
        return design_moment_capacity(curve, 0.0, section, 1.0)[0] / ft_kip

    def concrete_shear(d: float, area: float, plus: float, av: float) -> float:
        section, geometry = floor_beam(d, area, plus if plus == 51.0 else 0.0, plus)
        curves = {axis: interaction_curve(section, axis) for axis in ("y", "z")}
        found = check_station(
            section,
            curves,
            pu=0.0,
            m3=1.0,
            m2=0.0,
            v2=1000.0,
            v3=0.0,
            t=0.0,
            shear=ShearReinforcement(av=av, spacing=12.0, fyt=fy),
            geometry=geometry,
        )
        ratio = next(c.ratio for c in found.checks if c.name == "Shear V2")
        return (1000.0 / ratio / 0.75 - av * fy * d / 12.0) / 1000.0

    girder, edge = floor_beam(27.7, 3.0, 51.0, 51.0)[1], floor_beam(27.6, 1.81, 0.0, 34.0)[1]
    ledge = RectGeometry(24.0, 16.0, 0.0, 0.0, 2.0)
    vu, vc, d = 61_000.0, 48_650.0, 21.5

    def steel(tu: float) -> torsion.TorsionSteel:
        return torsion.torsion_steel(tu, ledge, tie=0.5, fc=fc, fy=fy, fyt=fy, mpa=mpa, mm=mm)

    def threshold(shape: RectGeometry) -> float:
        return torsion.PHI * torsion.cracking_torsion(shape, fc, mpa) / 4.0 / ft_kip

    full = steel(torsion.design_torsion(53.0 * ft_kip, ledge, fc, mpa))
    reduced = torsion.design_torsion(53.0 * ft_kip, ledge, fc, mpa, compatibility=True)
    less = steel(reduced)
    # The steel areas are the ones the examples ask for, so φMn has to give back Mu.
    return [
        Check(
            "φMn, T of 120 in., As = 2.49 in2", "kip·ft", moment(27.5, 2.49, 51, 51), 306.0, 1e-2
        ),
        Check(
            "φMn, T of 120 in., As = 2.17 in2", "kip·ft", moment(27.5, 2.17, 51, 51), 267.0, 1e-2
        ),
        Check("φMn, L of 52 in., As = 1.81 in2", "kip·ft", moment(27.6, 1.81, 0, 34), 223.0, 1e-2),
        Check("φMn, L of 52 in., As = 1.57 in2", "kip·ft", moment(27.6, 1.57, 0, 34), 195.0, 1e-2),
        # 0.17 √f'c in MPa is 2.05 √f'c in psi, not 2.
        Check("Vc, T beam", "kip", concrete_shear(27.5, 3.0, 51.0, 0.22), 70.0, 3e-2),
        Check("Vc, L beam", "kip", concrete_shear(27.6, 1.76, 34.0, 0.4), 70.3, 3e-2),
        Check("φTth, T girder", "kip·ft", threshold(girder), 17.5, 1e-2),
        Check("φTth, L beam", "kip·ft", threshold(edge), 15.3, 1e-2),
        Check("At/s, one leg", "in2/in", full.at_s, 0.0324, 5e-3),
        Check(
            "(Av + 2 At)/s",
            "in2/in",
            2.0 * torsion.stirrup_ratio(vu, vc, d, fy, 2, full, 1.0),
            0.0253 + 2.0 * 0.0324,
            5e-3,
        ),
        Check("Al", "in2", full.al, 2.14, 5e-3),
        Check(
            "Shear and torsion stress over its limit",
            "",
            torsion.section_ratio(vu, vc, ledge.b, d, full, fc, mpa),
            0.416 / 0.53,
            1e-2,
        ),
        Check("Tu, reduced to φTcr", "kip·ft", reduced / ft_kip, 32.6, 1e-2),
        Check("Al with the reduced Tu", "in2", less.al, 1.32, 1.5e-2),
    ]


def _handbook_columns() -> list[Check]:
    """Column Examples 2, 3 and 4 of the handbook: psi, in., lb."""
    from opensees_studio.core.design import aci318_ch18 as ch18
    from opensees_studio.core.design.aci318 import RcSection, interaction_curve

    mpa, mm, fc, fy, side = 145.0377, 1.0 / 25.4, 5000.0, 60_000.0, 24.0

    def column(per_face: int, area: float, to_centre: float) -> RcSection:
        n = 400
        y = (np.arange(n) + 0.5) * side / n - side / 2.0
        half = np.full(n, side * side / n / 2.0)
        concrete = np.vstack([np.column_stack((y, 0.0 * y + z, half)) for z in (-6.0, 6.0)])
        at = np.linspace(-side / 2.0 + to_centre, side / 2.0 - to_centre, per_face)
        edges = (at[0], at[-1])
        bars = np.array([(v, z, area) for v in at for z in at if v in edges or z in edges])
        return RcSection(concrete, bars, fc=fc, fy=fy, es=29e6, mpa=mpa)

    def moment(section: RcSection, kips: float) -> float:
        return ch18.nominal_moment(interaction_curve(section, "y"), kips * 1000.0, 1.0) / 1000.0

    eight, twelve = column(3, 0.79, 2.5), column(4, 0.60, 2.4375)
    hoops = ch18.confinement(
        b=side,
        h=side,
        cover=2.0,
        tie=0.5,
        bar=0.875,
        hx=6.375,
        clear_height=186.0,
        fc=fc,
        fyt=fy,
        pu=872_000.0,
        supported=12,
        mpa=mpa,
        mm=mm,
    )
    return [
        Check("Mn, 8 #8, Pn = 2530 kip", "kip·in", moment(eight, 2530.0), 222.0 * 12.0, 1e-2),
        Check("Mn, 8 #8, Pn = 848 kip", "kip·in", moment(eight, 848.0), 9373.0, 1e-2),
        Check("Mn, 12 #7, Pn = 872 kip", "kip·in", moment(twelve, 872.0), 9720.0, 1e-2),
        Check(
            "Mpr, 12 #7, Pn = 872 kip",
            "kip·in",
            moment(ch18.probable_section(twelve), 872.0),
            10284.0,
            1e-2,
        ),
        Check("lo", "in", hoops.length, 31.0, 5e-3),
        Check("so", "in", hoops.spacing_limit, 5.25, 5e-3),
        Check("Ash / (s bc)", "", hoops.ash_per_s[0] / 21.0, 0.0079, 5e-3),
        Check(
            "1.2 ΣMnb / ΣMnc",
            "",
            ch18.strong_column_ratio(2.0 * 8380.0, 6520.0 + 3940.0),
            12550.0 / 16750.0,
            5e-3,
        ),
        Check(
            "Capacity shear 2 Mpr / ln",
            "kip",
            ch18.column_capacity_shear(10284.0, 186.0),
            111.0,
            5e-3,
        ),
    ]


def _torsion_beam() -> list[Check]:
    from opensees_studio.core.design import aci318_torsion as torsion
    from opensees_studio.core.design.rc_shapes import RectGeometry

    inch, kip = 25.4, 4448.2216152605
    ksi, ftkip = kip / inch**2, kip * 12.0 * inch
    fc, fy = 4.0 * ksi, 60.0 * ksi
    # The cover of the outline goes to the bars: 1.5 in. and the #4 stirrup.
    beam = RectGeometry(h=24.0 * inch, b=14.0 * inch, yc=0.0, zc=0.0, cover=2.0 * inch)
    vu, vc, d = 57.14 * kip, 38.07 * kip, 21.5 * inch
    tcr = torsion.cracking_torsion(beam, fc, 1.0)
    tu = torsion.design_torsion(28.0 * ftkip, beam, fc, 1.0)
    steel = torsion.torsion_steel(tu, beam, tie=0.5 * inch, fc=fc, fy=fy, fyt=fy, mpa=1.0, mm=1.0)
    # Both legs with the shear, as the example adds them: (Av + 2 At) / s.
    needed = 2.0 * torsion.stirrup_ratio(vu, vc, d, fy, 2, steel, 1.0)
    # 0.33 and 0.42 √f'c in MPa are 3.97 and 5.06 √f'c in psi, not 4 and 5.
    return [
        Check("φTcr", "kip·ft", torsion.PHI * tcr / ftkip, 23.49, 1e-2),
        Check("Aoh", "in2", steel.aoh / inch**2, 215.25, 1e-3),
        Check("ph", "in", steel.ph / inch, 62.0, 1e-3),
        Check("At/s, one leg", "in2/in", steel.at_s / inch, 0.0204, 5e-3),
        Check("(Av + 2 At)/s", "in2/in", needed / inch, 0.0704, 5e-3),
        Check("Al", "in2", steel.al / inch**2, 1.265, 5e-3),
        Check(
            "Shear and torsion stress over its limit",
            "",
            torsion.section_ratio(vu, vc, beam.b, d, steel, fc, 1.0),
            325.6 / 474.3,
            1e-2,
        ),
        Check("Maximum stirrup spacing ph/8", "in", steel.spacing_limit / inch, 7.75, 1e-3),
    ]


def _ribs_and_openings() -> list[Check]:
    from opensees_studio.core.design.ribbed_strength import (
        Rib,
        rib_cracked_inertia,
        rib_shear_strength,
        rib_strength,
    )
    from opensees_studio.core.design.slab_model import RibbedSlab
    from opensees_studio.core.design.slab_openings import section_with_openings
    from opensees_studio.core.ribbed_slab import RibbedMaterial, rib_section, ribbed_properties

    fc, fy, d, steel = 28.0, 420.0, 260.0, 400.0
    slab = RibbedSlab(
        section_id=1,
        kind="joist_block",
        topping=50.0,
        rib_depth=250.0,
        rib_width=120.0,
        rib_width_top=120.0,
        spacing=600.0,
    )
    section = rib_section(slab)
    rib = Rib(
        600.0, 120.0, 120.0, 50.0, 300.0, section.area, section.centroid, section.inertia
    )  # fmt: skip
    # Flange 600 x 50 at 275 mm and web 120 x 250 at 125 mm: equal areas, so y = 200 mm.
    inertia = 600.0 * 50.0**3 / 12.0 + 120.0 * 250.0**3 / 12.0 + 60_000.0 * 75.0**2
    a = steel * fy / (0.85 * fc * 600.0)
    n = 200_000.0 / (4700.0 * math.sqrt(fc))
    x = (-n * steel + math.sqrt((n * steel) ** 2 + 1200.0 * n * steel * d)) / 600.0
    size = math.sqrt(2.0 / (1.0 + 0.004 * d))
    stress = 0.66 * size * (steel / (120.0 * d)) ** (1.0 / 3.0) * math.sqrt(fc)
    stiffness = ribbed_properties(slab, RibbedMaterial(Ec=25e3, nu=0.2, rho=0.0))

    # Column 400 x 400, d = 170 mm. An opening whose tangents from the centre are the
    # diagonals takes one whole side of the critical section, 570 mm long.
    side = 570.0
    opening = [(300.0, -300.0), (500.0, -300.0), (500.0, 300.0), (300.0, 300.0)]
    cut = section_with_openings(400.0, 400.0, 170.0, 200.0, [opening])
    assert cut is not None
    shift = side / 6.0  # the centroid of the three sides left, from the column's centre
    jc = 2.0 * (side * 170.0**3 / 12.0 + 170.0 * side**3 / 12.0 + 170.0 * side * shift**2)
    jc += 170.0 * side * (side / 2.0 - shift) ** 2
    return [
        Check("Rib: Ig of the T section", "mm4", section.inertia, inertia, 1e-9),
        Check("Slab: EI along the ribs", "N·mm", stiffness.EI_strong, 25e3 * inertia / 600.0, 1e-9),
        Check("Slab: EI across the ribs", "N·mm", stiffness.EI_weak, 25e3 * 50.0**3 / 12.0, 1e-9),
        Check(
            "Rib: φMn",
            "kN·m",
            rib_strength(steel, rib, d, fc, fy, sags=True) / 1e6,
            0.9 * steel * fy * (d - a / 2.0) / 1e6,
            1e-9,
        ),
        Check(
            "Rib: φVc",
            "kN",
            rib_shear_strength(steel, rib, d, fc) / 1e3,
            0.75 * 1.1 * stress * 120.0 * d / 1e3,
            1e-9,
        ),
        Check(
            "Rib: Icr",
            "mm4",
            rib_cracked_inertia(steel, rib, d, fc, sags=True),
            600.0 * x**3 / 3.0 + n * steel * (d - x) ** 2,
            1e-9,
        ),
        Check("Column with an opening: b0", "mm", cut.along_x.b0, 3.0 * side, 1e-9),
        Check("Column with an opening: Jc", "mm4", cut.along_x.jc, jc, 1e-9),
        Check("Column with an opening: shift", "mm", abs(cut.shift_x), shift, 1e-9),
    ]


def _edition_25() -> list[Check]:
    from opensees_studio.core.design.aci318 import RcSection, curve_paths, interaction_curve
    from opensees_studio.core.design.footing import (
        Footing,
        FootingLoad,
        check_footing,
        hooked_development_length,
    )

    # 400 x 600 mm column with 4000 mm2 of compression bars and 1000 mm2 of tension bars.
    b, h, d, inset, fc, fy, es = 400.0, 600.0, 540.0, 60.0, 28.0, 420.0, 200e3
    top, bottom = 4000.0, 1000.0

    def axial(c: float) -> float:
        push = min(fy, 0.003 * (c - inset) / c * es) - 0.85 * fc
        pull = max(-fy, 0.003 * (c - d) / c * es)
        return 0.85 * fc * 0.85 * c * b + top * push + bottom * pull

    balanced = axial(d * 0.003 / (0.003 + fy / es))
    start = 0.1 * fc * b * h
    middle = (start + balanced) / 2.0
    edges = np.linspace(-h / 2.0, h / 2.0, 1201)
    ys = 0.5 * (edges[:-1] + edges[1:])
    concrete = np.column_stack([ys, np.zeros_like(ys), np.diff(edges) * b])
    reach = h / 2.0 - inset
    bars = np.array(
        [(y, z, a / 2.0) for y, a in ((reach, top), (-reach, bottom)) for z in (-140.0, 140.0)]
    )
    section = RcSection(concrete, bars, fc=fc, fy=fy, es=es, mpa=1.0, limit_phi=True)
    path, _other = curve_paths(interaction_curve(section, "y", points=2000))
    near = min(path, key=lambda p: abs(p.pn - middle))

    # A #10 hook in 4000 psi concrete, and a 3 m footing under 2000 kN.
    psi = 0.006894757293168361
    hook = hooked_development_length(1.27 * 25.4, 4000.0 * psi, 60_000.0 * psi, code="ACI 318-25")
    footing = Footing(3000.0, 3000.0, 700.0, 500.0, 500.0, fc=fc, code="ACI 318-25")
    result = check_footing(footing, [], [FootingLoad((0.0, 0.0, 2.0e6))])
    depth = 700.0 - 75.0 - 8.0
    shear = 2.0e6 / 3000.0 * (1500.0 - 250.0 - depth)
    return [
        Check("φ halfway from 0.1 f'c Ag to the balanced point", "-", near.phi, 0.775, 5e-3),
        Check(
            "Hook of a #10 bar",
            "in",
            hook / 25.4,
            60_000.0 * 1.15 / (50.0 * math.sqrt(4000.0)) * 1.27,
            2e-3,
        ),
        Check(
            "One-way shear of a rigid footing, Vu / φVc",
            "-",
            result.ratio("One-way shear (X direction)"),
            shear / (0.75 * 0.17 * math.sqrt(fc) * 3000.0 * depth),
            1e-6,
        ),
    ]


def _slender_column() -> list[Check]:
    from opensees_studio.core.design import aci318_slenderness as slenderness

    # kip and in., as the example.
    ec, ig, es, ise, lu = 3605.0, 8748.0, 29_000.0, 111.5, 186.0
    q = slenderness.stability_index(2293.0, 0.16, 20.0, 216.0)
    sway, second, sixth = (
        slenderness.critical_load(slenderness.stiffness_with_bars(ec, ig, es, ise, beta), k * lu)
        for k, beta in ((1.282, 0.0), (0.656, 0.805), (0.656, 0.899))
    )
    least = slenderness.magnify_along_length(
        pu=426.4,
        ends=(0.0, 1.0),
        middle=0.5,
        h=18.0,
        ig=ig,
        area=324.0,
        length=lu,
        ei=slenderness.effective_stiffness(ec, ig, 0.805, es, ise),
        mm=1.0 / 25.4,
    ).m2_min
    return [
        Check("Stability index Q", "", q, 0.085, 1e-2),
        Check("Pc, sway, βds = 0", "kip", sway, 1655.6, 5e-3),
        Check("Pc, nonsway, βdns = 0.805", "kip", second, 3504.4, 5e-3),
        Check("Pc, nonsway, βdns = 0.899", "kip", sixth, 3331.0, 5e-3),
        # 15 mm is 0.591 in., not 0.6.
        Check("M2,min", "kip·ft", least / 12.0, 40.5, 1.2e-2),
    ]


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
    Case(
        "D-42",
        "Beam with equilibrium torsion",
        "Design, ACI 318",
        "Closed stirrups At/s = Tu / (φ 2 Ao fyt cot θ), longitudinal steel Al and the stress of "
        "shear with torsion. The example is to ACI 318-14; ACI 318-19 gives the same here.",
        "14 x 24 in. beam, 1.5 in. clear cover, #4 stirrups, f'c = 4 ksi, fy = 60 ksi, "
        "Vu = 57.14 kip and Tu = 28 kip·ft at d from the face.",
        _torsion_beam,
        source=(Citation(STRUCTUREPOINT_TORSION, checked=READ),),
    ),
    Case(
        "D-48",
        "Beams of the ACI handbook: flanges and torsion",
        "Design, ACI 318-19",
        "Strength of the steel the examples ask for, shear of a web with a flange, and torsion "
        "in equilibrium or reduced to cracking.",
        "18 x 30 in. floor beams with a 7 in. slab (T and L) and a 16 x 24 in. beam under "
        "61 kip and 53 kip·ft; f'c = 5 ksi, fy = 60 ksi.",
        _handbook_beams,
        source=(
            Citation(
                ACI_MNL_17_V1,
                item="Chapter 7, Beam Examples 1, 3, 4, 8 and 9",
                page="151 to 290",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-49",
        "Columns of the ACI handbook, special moment frame",
        "Design, ACI 318-19",
        "Nominal and probable strength, hoops of the ends under Pu > 0.3 Ag f'c, strong column "
        "and capacity shear. The strengths the handbook reads at 456 and 432 kip are 3 to 6 % "
        "over the exact ones and are left out.",
        "24 x 24 in. column with 8 #8 and with 12 #7, #4 hoops of 4 legs, f'c = 5 ksi, "
        "fy = 60 ksi, 15.5 ft clear.",
        _handbook_columns,
        source=(
            Citation(
                ACI_MNL_17_V1,
                item="Chapter 9, Columns Examples 2, 3 and 4",
                page="403 to 426",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-44",
        "Joist slab and column beside an opening",
        "Design, ACI 318-19",
        "By hand: Ig of the T section by Steiner; φMn = 0.9 As fy (d - a/2) with the block in "
        "the topping; φVc = 0.75 x 1.1 x 0.66 λs ρw^(1/3) √f'c bw d; Icr of the cracked "
        "rectangle; b0, centroid and Jc of the three sides an opening leaves (22.6.4.3).",
        "Ribs 120 mm wide every 600 mm, 250 mm deep under a 50 mm topping, 400 mm² at d = 260 mm; "
        "column 400 x 400 mm, d = 170 mm. f'c = 28 MPa, fy = 420 MPa.",
        _ribs_and_openings,
        source=(
            Citation(ACI_318_19, item="Sections 8.8, 9.8, 22.2, 22.5.5.1, 22.6.4.3 and 24.2.3"),
        ),
    ),
    Case(
        "D-58",
        "Column, hook and footing to ACI 318-25",
        "Design, ACI 318-25",
        "φ of 21.2.2.3 below the balanced point, development of a 90° hook (25.4.3.1) and Vc "
        "of a footing on soil taken as rigid (13.2.6.2), by hand.",
        "400 x 600 mm column with 4000 and 1000 mm2 of bars; #10 bar, f'c = 4 ksi, fy = 60 ksi; "
        "3 x 3 x 0.7 m footing under 2000 kN.",
        _edition_25,
        source=(
            Citation(
                ACI_318_25,
                item="Sections 13.2.6.2, 21.2.2.3 and 25.4.3",
                page="208, 433, 517 and 518",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-43",
        "Slender column in a sway frame",
        "Design, ACI 318-19",
        "Stability index of the storey, critical loads with (EI)eff of 6.6.4.4.4(b) and the "
        "minimum moment. The example takes k from the alignment chart; the program uses k = 1.",
        "18 x 18 in. column with 8 #6, f'c = 4 ksi, lu = 15.5 ft in an 18 ft storey, "
        "ΣPu = 2293 kip, Δo = 0.16 in. under Vus = 20 kip.",
        _slender_column,
        source=(Citation(STRUCTUREPOINT_SWAY, checked=READ),),
    ),
]
