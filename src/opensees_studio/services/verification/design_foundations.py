"""Base plates (AISC Design Guide 1), footings and piles (ACI 318)."""

from __future__ import annotations

import math
from typing import Any

from opensees_studio.services.verification.base import Case, Check
from opensees_studio.services.verification.sources import (
    ACI_318_19,
    AISC_DG1,
    READ,
    SEAOC_V3,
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
]
