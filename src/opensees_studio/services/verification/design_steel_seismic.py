"""Steel seismic systems and connections: AISC Design Guides 4 and 20."""

from __future__ import annotations

import math
from typing import Any

from opensees_studio.services.verification.base import Case, Check
from opensees_studio.services.verification.sources import AISC_DG4, AISC_DG20, READ, Citation

_ROUNDED = 5e-3
"""The guides print three or four figures and round their intermediate values."""


def _beam_and_column() -> tuple[Any, Any]:
    from opensees_studio.core.design import end_plate as ep

    beam = ep.Member(d=20.8, bf=8.22, tf=0.522, tw=0.375, fy=50.0, fu=65.0, zx=126.0, k=1.02)
    column = ep.Member(d=14.3, bf=14.6, tf=0.860, tw=0.525, fy=50.0, fu=65.0, zx=192.0, k=1.46)
    return beam, column


def _four_bolts() -> list[Check]:
    from opensees_studio.core.design import end_plate as ep

    beam, column = _beam_and_column()
    plate = ep.EndPlate(
        "4E",
        bp=9.0,
        tp=1.25,
        g=5.5,
        pfi=2.0,
        pfo=2.0,
        de=1.625,
        fyp=50.0,
        fup=65.0,
        db=1.25,
        fnt=113.0,
        fnv=68.0,
        weld=5 / 16,
    )
    outer, inner = ep.bolt_heights(plate, beam)
    result = ep.check_end_plate(
        plate, beam, column, mpr=7623.0, vh=40.0, vu=40.0, e=29000.0, inch=1.0
    )
    yielding = next(c for c in result.checks if c.name == "Column web local yielding Ffu")
    # The guide's bearing length is the flange and its two welds, without the plate.
    crippling = ep.web_crippling(beam, column, 0.522 + 2 * 5 / 16, near_end=False, e=29000.0)
    unstiffened = ep.column_yield_parameter(plate, beam, column, stiffened=False)
    return [
        Check("Outer bolts h0", "in", outer, 22.54, _ROUNDED),
        Check("Inner bolts h1", "in", inner, 18.02, _ROUNDED),
        Check("Plate yield line Yp", "in", ep.plate_yield_parameter(plate, beam), 148.2, _ROUNDED),
        Check("Column flange yield line Yc", "in", unstiffened, 170.1, _ROUNDED),
        Check("Moment at the column face", "kip·in", result.mf, 8039.0, _ROUNDED),
        Check("Flange force Ffu", "kip", result.ffu, 396.0, _ROUNDED),
        Check("Column web local yielding φRn", "kip", yielding.capacity, 326.0, _ROUNDED),
        Check("Column web crippling φRn", "kip", 0.75 * crippling, 284.0, _ROUNDED),
    ]


def _eight_bolts() -> list[Check]:
    from opensees_studio.core.design import end_plate as ep

    beam, column = _beam_and_column()
    plate = ep.EndPlate(
        "8ES",
        bp=9.0,
        tp=0.875,
        g=5.5,
        pfi=1.75,
        pfo=1.75,
        de=1.25,
        pb=3.0,
        fyp=50.0,
        fup=65.0,
        db=1.0,
        fnt=90.0,
        fnv=54.0,
        ts=0.5,
        tcp=0.5,
    )
    heights = ep.bolt_heights(plate, beam)
    checks = [
        Check(f"Bolt row h{i}", "in", found, printed, _ROUNDED)
        for i, (found, printed) in enumerate(
            zip(heights, (25.29, 22.29, 18.27, 15.27), strict=True), start=1
        )
    ]
    outside, _inside = ep.continuity_pitches(plate, beam)
    bare = ep.column_yield_parameter(plate, beam, column, stiffened=False)
    stiffened = ep.column_yield_parameter(plate, beam, column, stiffened=True)
    return [
        *checks,
        Check("Plate yield line Yp", "in", ep.plate_yield_parameter(plate, beam), 277.6, _ROUNDED),
        Check("Column flange Yc, unstiffened", "in", bare, 224.6, _ROUNDED),
        Check("Bolt pitch to the stiffener pso", "in", outside, 1.76, _ROUNDED),
        Check("Column flange Yc, stiffened", "in", stiffened, 377.7, _ROUNDED),
    ]


def _plate_wall() -> list[Check]:
    from opensees_studio.core.aisc import get_shape
    from opensees_studio.core.design import spsw

    degree = math.pi / 180.0
    checks = []
    for tw, height, above, vbe, printed in (
        (0.0673, 156.0, "W30X108", "W14X283", 43.0),
        (0.1046, 156.0, "W27X94", "W14X283", 41.9),
        (0.25, 216.0, "W27X94", "W14X665", 37.2),
    ):
        column = get_shape(vbe)
        angle = spsw.tension_field_angle(
            tw=tw,
            length=240.0,
            height=height,
            ab=get_shape(above).area,
            ac=column.area,
            ic=column.ix,
        )
        checks.append(
            Check(f"Tension field angle, tw = {tw:g} in", "deg", angle / degree, printed, _ROUNDED)
        )
    beam = get_shape("W27X94")
    loads = spsw.hbe_loads(
        1.3 * 36.0,
        spsw.Panel(tw=0.1046, alpha=41.9 * degree, lcf=223.0, height=129.0),
        spsw.Panel(tw=0.0673, alpha=43.0 * degree, lcf=223.0, height=126.0),
    )
    py = 50.0 * beam.area
    return [
        *checks,
        Check("Load on the beam wu", "kip/in", loads.w, 1.03, _ROUNDED),
        Check("Axial force from the columns", "kip", loads.axial_vbe, 233.0, _ROUNDED),
        Check("Axial force from the webs", "kip", loads.axial_web, 192.0, _ROUNDED),
        Check("Largest axial force", "kip", loads.axial_max, 329.0, _ROUNDED),
        Check("Smallest axial force", "kip", loads.axial_min, 137.0, 1e-2),
        Check(
            "Hinge moment with 329 kip",
            "kip·in",
            spsw.hinge_moment(11200.0, 329.0, py),
            9620.0,
            1e-2,
        ),
        Check(
            "Hinge moment with 137 kip",
            "kip·in",
            spsw.hinge_moment(11200.0, 137.0, py),
            10700.0,
            1e-2,
        ),
    ]


CASES: list[Case] = [
    Case(
        "D-16",
        "Four-bolt extended end plate",
        "Design, AISC Design Guide 4",
        "Bolt heights, yield line parameters and column web strengths. Only what the 2003 "
        "procedure of the guide shares with AISC 358-22 is compared.",
        "W21x55 beam on a W14x109 column, plate of 9 x 1 1/4 in., 1 1/4 in. A490 bolts.",
        _four_bolts,
        source=(
            Citation(
                AISC_DG4,
                item="Chapter 4, example of the 4E connection",
                page="32 to 34",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-17",
        "Eight-bolt stiffened end plate",
        "Design, AISC Design Guide 4",
        "Bolt heights and yield line parameters of the plate and of the column flange, "
        "without and with continuity plates.",
        "W21x55 beam on a W14x109 column, plate of 9 x 7/8 in., 1 in. bolts.",
        _eight_bolts,
        source=(
            Citation(
                AISC_DG4,
                item="Chapter 4, example of the 8ES connection",
                page="43 to 45",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-18",
        "Special plate shear wall: tension field and beam forces",
        "Design, AISC 341",
        "Tension field angles of three storeys, and the load, axial forces and reduced hinge "
        "moments of the ninth floor beam.",
        "A36 webs in a 20 ft bay, storeys of 13 ft over a first one of 18 ft.",
        _plate_wall,
        source=(
            Citation(
                AISC_DG20,
                item="Design Example II, Tables 5-9 and 5-10",
                page="101 to 104",
                checked=READ,
            ),
        ),
    ),
]
