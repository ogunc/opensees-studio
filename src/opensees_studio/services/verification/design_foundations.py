"""Base plates (AISC Design Guide 1), footings and piles (ACI 318)."""

from __future__ import annotations

import math
import re
from typing import Any

from opensees_studio.services.verification.base import Case, Check
from opensees_studio.services.verification.sources import (
    ACI_318_19,
    ACI_MNL_17,
    AISC_DG1,
    READ,
    SEAOC_V3,
    STRUCTUREPOINT_PILE_CAP,
    Citation,
)


def _plate(size: tuple[float, float], fc: float, **options: Any) -> Any:
    """A W12x96 on an A36 plate one inch thick, so a thickness ratio is the thickness."""
    from opensees_studio.core.design.base_plate import BasePlate

    length, width = size
    return BasePlate(
        d=12.7, bf=12.2, n_length=length, b_width=width, tp=1.0, fy=36.0, fc=fc, **options
    )


def _ratio(result: Any, name: str) -> float:
    return float(next(c.ratio for c in result.checks if c.name == name))


def _axial_plates() -> list[Check]:
    from opensees_studio.core.design.base_plate import bearing_limit, check_base_plate

    bare = _plate((22.0, 20.0), 3.0)
    confined = _plate((20.0, 18.0), 3.0, a2=24.0 * 21.6)
    checks = []
    for name, plate, strength, thickness in (
        ("22 x 20 in.", bare, 729.0, 1.60),
        ("20 x 18 in. confined", confined, 716.0, 1.43),
    ):
        area = plate.n_length * plate.b_width
        required = _ratio(check_base_plate(plate, pu=700.0), "Plate thickness (bearing)")
        checks += [
            Check(f"{name}: φcPp", "kip", bearing_limit(plate) * area, strength, 5e-3),
            Check(f"{name}: plate thickness", "in", required, thickness, 5e-3),
        ]
    return checks


def _moment_plates() -> list[Check]:
    from opensees_studio.core.design.base_plate import check_base_plate

    small = check_base_plate(_plate((19.0, 19.0), 4.0), pu=376.0, mu=940.0)
    large = check_base_plate(
        _plate((22.0, 22.0), 4.0, rod_offset=9.5, rod_diameter=1.5, rod_futa=58.0),
        pu=376.0,
        mu=3600.0,
    )
    return [
        Check("Small moment: eccentricity e", "in", small.eccentricity, 2.50, 5e-3),
        Check("Small moment: bearing length Y", "in", small.bearing_length, 14.0, 5e-3),
        Check("Small moment: plate thickness", "in", _ratio(small, "Plate thickness"), 1.36, 5e-3),
        Check("Large moment: eccentricity e", "in", large.eccentricity, 9.57, 5e-3),
        Check("Large moment: bearing length Y", "in", large.bearing_length, 9.30, 5e-3),
        # A small difference of large numbers: the guide rounds Y to three figures.
        Check("Large moment: rod tension Tu", "kip", large.anchor_tension, 76.0, 2e-2),
        Check("Large moment: plate thickness", "in", _ratio(large, "Plate thickness"), 2.26, 5e-3),
    ]


def _footing() -> list[Check]:
    from opensees_studio.core.design.footing import Footing, FootingLoad, check_footing

    side, h, column, bar, cover, pu = 2500.0, 600.0, 400.0, 16.0, 75.0, 1.5e6
    fc, fy = 21.0, 420.0
    footing = Footing(
        length_x=side,
        width_y=side,
        thickness=h,
        cx=column,
        cy=column,
        bar_x_spacing=150.0,
        bar_y_spacing=150.0,
    )
    result = check_footing(footing, [], [FootingLoad((0.0, 0.0, pu), label="U")])
    qu = pu / side**2
    arm = (side - column) / 2.0
    steel = math.pi * bar**2 / 4.0 * side / 150.0
    d = h - cover - bar / 2.0

    def size(depth: float) -> float:
        return min(1.0, math.sqrt(2.0 / (1.0 + 0.004 * depth)))

    shear = qu * side * (arm - d)
    vc = 0.66 * size(d) * (steel / (side * d)) ** (1 / 3) * math.sqrt(fc) * side * d
    block = steel * fy / (0.85 * fc * side)
    flexure = qu * side * arm**2 / 2.0 / (0.9 * steel * fy * (d - block / 2.0))
    depth = d - bar / 2.0  # mean of the two layers
    edge = column + depth
    punching = (pu - qu * edge**2) / (4.0 * edge * depth)
    return [
        Check(
            "One-way shear ratio",
            "-",
            _ratio(result, "One-way shear (X direction)"),
            shear / (0.75 * vc),
            1e-3,
        ),
        Check("Flexure ratio", "-", _ratio(result, "Flexure (X bars)"), flexure, 1e-3),
        Check(
            "Punching ratio",
            "-",
            _ratio(result, "Two-way shear (punching)"),
            punching / (0.75 * 0.33 * size(depth) * math.sqrt(fc)),
            2e-3,
        ),
    ]


def _pile() -> list[Check]:
    from opensees_studio.core.design import aci318_piles as piles
    from opensees_studio.core.design.wall_model import PileDesign
    from opensees_studio.core.units import UnitSystem, length_scale, stress_scale

    units = UnitSystem.US_IN_KIP
    mpa = stress_scale(UnitSystem.SI_MM_N, units)
    mm = length_scale(UnitSystem.SI_MM_N, units)
    pile = PileDesign(
        name="P16",
        element_ids=[1],
        diameter=16.0,
        cover=3.0,
        bar="#6",
        bars=6,
        spiral="#3",
        pitch=4.0,
        fc=5.0,
        fy=60.0,
    )
    section = piles.pile_section(pile, es=29_000.0, units=units, mpa=mpa, mm=mm)
    shear = 0.75 * piles.shear_strength(pile, 0.0, 1.0, units, mpa)
    return [
        Check("φPn,max", "kip", section.pn_max, 521.0, 2e-3),
        Check("φVn without axial load", "kip", shear, 53.4, 1.5e-2),
        Check("3 √f'c S", "kip·in", 0.4 * piles.cracking_moment(pile, 1.0, mpa), 85.0, 1e-2),
        Check("Volumetric ratio of the spiral", "-", piles.spiral_ratio(pile, units), 0.011, 1e-2),
        Check("Required volumetric ratio", "-", piles.zone_ratio(pile), 0.005, 1e-9),
    ]


_IN, _KIP, _PSI = 25.4, 4448.2216, 0.00689476


def _value(result: Any, name: str, symbol: str) -> float:
    """``symbol = number`` in what the check called ``name`` says (kN, m, MPa)."""
    text = next(c.value for c in result.checks if c.name == name)
    found = re.search(rf"{re.escape(symbol)} = ([-\d.]+)", text)
    return float(found.group(1)) if found else math.nan


def _five_pile_cap() -> list[Check]:
    from opensees_studio.core.design.footing import FootingLoad
    from opensees_studio.core.design.pile_cap import PileCap, check_pile_cap, strut_and_tie

    s, bar = 42.0 * _IN, 1.128 * _IN
    cap = PileCap(
        piles=((-s, -s), (s, -s), (0.0, 0.0), (-s, s), (s, s)),
        pile_size=14.0 * _IN,
        pile_shape="square",
        edge=18.0 * _IN,
        thickness=53.0 * _IN,
        cx=24.0 * _IN,
        cy=24.0 * _IN,
        fc=4000.0 * _PSI,
        fy=60_000.0 * _PSI,
        embedment=6.0 * _IN,
        # The ties at 7.5 in. above the piles, d = 39.5 in.
        bar_clearance=7.5 * _IN - bar,
        bar_x_diameter=bar,
        bar_y_diameter=bar,
        with_weight=False,
        confinement=False,
    )
    axial = FootingLoad((0.0, 0.0, 1100.0 * _KIP), label="I")
    moment = FootingLoad((0.0, 0.0, 940.0 * _KIP), (0.0, -560.0 * 12.0 * _IN * _KIP, 0.0), "II")
    first, second = (check_pile_cap(cap, [], [load]) for load in (axial, moment))
    forces = [p.strength_max / _KIP for p in second.piles]
    truss = strut_and_tie(cap, [220.0 * _KIP] * 5, node=(7.0 * _IN, 7.0 * _IN), z=29.5 * _IN)
    assert truss is not None
    strut = truss.struts[0]
    kip_ft = _KIP * 12.0 * _IN / 1e6
    return [
        Check("Axial load: factored pile force", "kip", first.piles[0].strength_max / _KIP,
              220.0, 1e-3),
        Check("With moment: largest pile force", "kip", max(forces), 228.0, 1e-3),
        Check("With moment: smallest pile force", "kip", min(forces), 148.0, 1e-3),
        Check("Mu at the face of the column", "kip·ft",
              _value(second, "Flexure (X bars)", "Mu") / kip_ft, 1140.0, 1e-3),
        Check("φvc of the punching section", "psi",
              _value(first, "Two-way shear at the column", "φvc") / _PSI, 120.0, 1e-2),
        Check("Strut angle", "°", strut.angle, 30.8, 2e-3),
        Check("Strut force", "kip", strut.force / _KIP, 430.0, 2e-3),
        Check("Strut strength at the pile, φFns", "kip", strut.strength / _KIP, 430.5, 5e-3),
        Check("Tie force, two piles", "kip", truss.tie_x / _KIP, 522.0, 1e-3),
    ]  # fmt: skip


def _eight_pile_cap() -> list[Check]:
    from opensees_studio.core.design.footing import FootingLoad
    from opensees_studio.core.design.pile_cap import PileCap, check_pile_cap

    s, r = 36.0 * _IN, 31.5 * _IN
    plan = [(-1, -1), (0, -1), (1, -1), (-0.5, 0), (0.5, 0), (-1, 1), (0, 1), (1, 1)]
    load = FootingLoad((0.0, 0.0, 910.0 * _KIP), label="U")

    def check(lift: float) -> Any:
        """The example has one depth, 26 in.; ``lift`` puts either layer there."""
        return check_pile_cap(
            PileCap(
                piles=tuple((x * s, y * r) for x, y in plan),
                pile_size=12.0 * _IN,
                edge=15.0 * _IN,
                thickness=33.0 * _IN,
                cx=22.0 * _IN,
                cy=22.0 * _IN,
                fc=4000.0 * _PSI,
                fy=60_000.0 * _PSI,
                embedment=4.0 * _IN,
                bar_clearance=(2.5 - lift) * _IN,
                bar_x_diameter=_IN,
                bar_y_diameter=_IN,
                with_weight=False,
                method="sectional",
            ),
            [],
            [load],
        )

    x_layer, y_layer = check(0.0), check(1.0)
    kip, kip_ft = _KIP / 1e3, _KIP * 12.0 * _IN / 1e6
    return [
        Check("Factored pile force", "kip", x_layer.piles[0].strength_max / _KIP, 114.0, 5e-3),
        Check("One-way shear, long direction", "kip",
              _value(x_layer, "One-way shear (X direction)", "Vu") / kip, 96.0, 2e-2),
        # 1/24 of three piles: the example rounds it to a whole kip.
        Check("One-way shear, short direction", "kip",
              _value(y_layer, "One-way shear (Y direction)", "Vu") / kip, 15.0, 6e-2),
        Check("Mu, long direction", "kip·ft",
              _value(x_layer, "Flexure (X bars)", "Mu") / kip_ft, 541.5, 5e-3),
        Check("Mu, short direction", "kip·ft",
              _value(y_layer, "Flexure (Y bars)", "Mu") / kip_ft, 584.3, 5e-3),
    ]  # fmt: skip


def _stiff_mat() -> list[Check]:
    from opensees_studio.core import (
        AreaSpring,
        ElasticMembranePlateSection,
        LinearTimeSeries,
        NodalLoad,
        Node,
        PlainLoadPattern,
        Project,
        ShellMITC4Element,
        StaticCase,
    )
    from opensees_studio.core.design.mat_model import MatColumnSpec
    from opensees_studio.core.design.settings import DesignLoadSet, DesignSettings
    from opensees_studio.core.design.slab_model import SlabStripSpec
    from opensees_studio.services import mat_design
    from opensees_studio.services.opensees_runner import OpenSeesRunner

    n, side, h, c, p, m = 24, 6.0, 0.8, 0.5, 2.0e6, 4.0e5
    ids = {(i, j): 1 + i + j * (n + 1) for j in range(n + 1) for i in range(n + 1)}
    size = side / n
    shells = [
        ShellMITC4Element(
            id=1000 + i + j * n,
            nodes=(ids[i, j], ids[i + 1, j], ids[i + 1, j + 1], ids[i, j + 1]),
            section_id=1,
        )
        for j in range(n)
        for i in range(n)
    ]
    centre = ids[n // 2, n // 2]
    project = Project(
        nodes=[
            Node(
                id=nid,
                coords=(i * size, j * size, 0.0),
                restraint=(True, True, False, False, False, True),
            )
            for (i, j), nid in ids.items()
        ],
        # A thousand times as stiff as concrete: the soil pressure is then a plane.
        sections=[ElasticMembranePlateSection(id=1, E=2.5e13, nu=0.2, h=h)],
        elements=[*shells],
        area_springs=[AreaSpring(element_id=e.id, stiffness=2e7, direction="Z") for e in shells],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="P",
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=centre, forces=(0.0, 0.0, -p, 0.0, m, 0.0))],
            )
        ],
        analyses=[StaticCase(id=1, name="P", pattern_ids=[1])],
    )
    results = {1: OpenSeesRunner(project).run(project.analyses[0])}
    sets = [DesignLoadSet(source="case", ref_id=1)]
    settings = DesignSettings(footing_service_sets=sets, footing_strength_sets=sets)
    half = side / 2.0
    mat = mat_design.default_mat(project).model_copy(
        update={
            "strips": [
                SlabStripSpec(
                    name="X", start=(0.0, half), end=(side, half), width_left=half,
                    width_right=half,
                )
            ],
            "columns": [MatColumnSpec(node_id=centre, c_x=c, c_y=c)],
        }
    )  # fmt: skip
    report = mat_design.check_mat(project, results, settings, mat)
    # By hand: q(x) = P/A + M x / I, x from the centre, and statics on each piece.
    area, slope = side**2, m / (side**4 / 12.0)
    even = p / area
    d = h - mat.cover_bottom - mat.bar_bottom

    def beyond(x: float) -> tuple[float, float]:
        """Shear and moment at ``x`` of the soil between it and the edge."""
        q0, q1, arm = even + slope * x, even + slope * half, half - x
        return side * arm * (q0 + q1) / 2.0, side * arm**2 * (q0 + 2.0 * q1) / 6.0

    b = c + d
    net = even - 1.2 * 24.0e3 * h
    vu = p - net * b**2
    polar = d * b**3 / 6.0 + b * d**3 / 6.0 + d * b**3 / 2.0
    stress = vu / (4.0 * b * d) + 0.4 * m * (b / 2.0) / polar
    mm = 1e6
    return [
        Check("Largest soil pressure", "kPa", 1e3 * report.soil[0].q_max,
              (even + slope * half) / 1e3, 1e-3),
        Check("Smallest soil pressure", "kPa", 1e3 * report.soil[0].q_min,
              (even - slope * half) / 1e3, 1e-3),
        Check("Mu at the face of the column", "kN·m", report.strips[0].mu / mm,
              beyond(c / 2.0)[1] / 1e3, 1e-2),
        Check("One-way shear at d", "kN", report.shear[0].vu / 1e3, beyond(c / 2.0 + d)[0] / 1e3,
              1e-2),
        Check("Two-way shear force", "kN", report.punching[0].check.vu / 1e3, vu / 1e3, 1e-3),
        Check("Two-way shear stress", "MPa", report.punching[0].check.stress, stress / 1e6, 1e-3),
    ]  # fmt: skip


CASES: list[Case] = [
    Case(
        "D-34",
        "Base plate under axial load, with and without confinement",
        "Design, AISC Design Guide 1",
        "φcPp and the required plate thickness (LRFD).",
        "W12x96 with Pu = 700 kip, f'c = 3 ksi, Fy = 36 ksi: a 22 x 20 in. plate with "
        "A2 = A1, and a 20 x 18 in. plate on a 24 x 24 in. pedestal.",
        _axial_plates,
        source=(Citation(AISC_DG1, item="Examples 4.1 and 4.2", page="31 to 33", checked=READ),),
    ),
    Case(
        "D-35",
        "Base plate with a small and a large moment",
        "Design, AISC Design Guide 1",
        "Eccentricity, bearing length, tension of the rods and plate thickness (LRFD).",
        "W12x96 with Pu = 376 kip, f'c = 4 ksi, Fy = 36 ksi: 19 x 19 in. with "
        "Mu = 940 kip·in, and 22 x 22 in. with Mu = 3600 kip·in and the rods 1.5 in. from "
        "the edge.",
        _moment_plates,
        source=(Citation(AISC_DG1, item="Examples 4.6 and 4.7", page="37 to 40", checked=READ),),
    ),
    Case(
        "D-36",
        "Isolated footing: shear, flexure and punching",
        "Design, ACI 318-19",
        "By hand from the uniform pressure Pu / A: one-way shear at d from the column, flexure "
        "at its face, and two-way shear at d/2 around it.",
        "Square footing of 2.5 m and 600 mm, column of 400 mm, φ16 at 150 mm both ways, "
        "f'c = 21 MPa, fy = 420 MPa, Pu = 1500 kN.",
        _footing,
        source=(
            Citation(
                ACI_318_19,
                item="Tables 22.5.5.1 and 22.6.5.2, Equation 22.5.5.1.3",
                page="419 and 430",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-37",
        "Cast-in-place concrete pile",
        "Design, ACI 318-19",
        "φPn,max, φVn, the moment 3 √f'c S that sets the reinforced length, and the "
        "volumetric ratio of the spiral.",
        "Pile of 16 in. with six #6 and a #3 spiral at 4 in., f'c = 5 ksi, fy = 60 ksi.",
        _pile,
        source=(Citation(SEAOC_V3, item="Design Example 5", page="183 to 186", checked=READ),),
    ),
    Case(
        "D-45",
        "Pile cap on five piles, with strut-and-tie",
        "Design, ACI 318-19",
        "Pile forces with and without moment, flexure at the face, punching strength with "
        "the size effect, and the strut and ties to a corner pile.",
        "Five 14 in. square piles at ±42 in. under a 120 in. square cap, d = 39.5 in., column of "
        "24 in., f'c = 4 ksi, fy = 60 ksi. Pu = 1100 kip, and Pu = 940 kip with "
        "Mu = 560 kip·ft. The truss has the example's node and depth.",
        _five_pile_cap,
        source=(
            Citation(ACI_MNL_17, item="Strut-and-tie Example 5", page="246 to 259", checked=READ),
        ),
    ),
    Case(
        "D-46",
        "Pile cap on eight piles",
        "Design, ACI 318-14 13.4.2",
        "Pile force, one-way shear with the piles that cross the section, and the moments at "
        "the face of the column.",
        "Eight 12 in. piles in rows of 3, 2 and 3 at 3 ft, cap of 8.5 x 7.75 ft, d = 26 in., "
        "column of 22 in., f'c = 4 ksi, Pu = 910 kip.",
        _eight_pile_cap,
        source=(Citation(STRUCTUREPOINT_PILE_CAP, checked=READ),),
    ),
    Case(
        "D-47",
        "Mat foundation on soil springs, with a moment",
        "Design, ACI 318-19",
        "By hand from the plane of pressures P/A + M x / I: the soil, the moment at the face of "
        "the column, the one-way shear at d, and the two-way shear with the moment and the soil "
        "inside the section.",
        "Mat of 6 x 6 m and 800 mm on springs of 20 MN/m³, 24 x 24 ShellMITC4 a thousand times as "
        "stiff as concrete, central column of 500 mm with P = 2000 kN and M = 400 kN·m.",
        _stiff_mat,
        source=(
            Citation(
                ACI_318_19, item="Tables 22.5.5.1 and 22.6.5.2", page="419 and 430", checked=READ
            ),
        ),
    ),
]
