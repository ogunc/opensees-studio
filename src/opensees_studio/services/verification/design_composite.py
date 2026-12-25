"""Composite steel and concrete: AISC 360 Chapter I beams, floor vibration and joists."""

from __future__ import annotations

from typing import Any

from opensees_studio.services.verification.base import Case, Check
from opensees_studio.services.verification.sources import (
    AISC_DG11,
    AISC_EXAMPLES_16,
    READ,
    VULCRAFT,
    Citation,
)

_FT = 12.0  # in
_ROUNDED = 1e-2
"""The publications round their intermediate values to three figures."""


def _shape(name: str) -> Any:
    from opensees_studio.core.units import UnitSystem
    from opensees_studio.services.steel_design import shape_in_units

    return shape_in_units(name, UnitSystem.US_IN_KIP)


def _slab(orientation: str) -> Any:
    from opensees_studio.core.design.composite_beam import Slab, concrete_modulus

    return Slab(
        tc=4.5,
        fc=4.0,
        Ec=concrete_modulus(145.0, 4.0),
        orientation=orientation,  # type: ignore[arg-type]
        hr=3.0,
        wr=6.0,
        pitch=12.0,
    )


def _composite_beam() -> list[Check]:
    from opensees_studio.core.design.composite_beam import (
        Studs,
        lower_bound_inertia,
        plastic_moment,
        stud_strength,
    )

    shape, slab = _shape("W21X50"), _slab("perpendicular")
    one, two = (
        stud_strength(slab, Studs(diameter=0.75, Fu=65.0, height=4.5, per_rib=count, strong=False))[
            0
        ]
        for count in (1, 2)
    )
    plastic = plastic_moment(shape, 50.0, slab, 120.0, 386.0)
    inertia, _ = lower_bound_inertia(shape, 50.0, slab, 120.0, 386.0)
    return [
        Check("Stud strength Qn, one per rib", "kip", one, 17.2, _ROUNDED),
        Check("Stud strength Qn, two per rib", "kip", two, 14.6, _ROUNDED),
        Check("Compression block a", "in", plastic.a, 0.946, _ROUNDED),
        Check("φMn with ΣQn = 386 kip", "kip·ft", 0.9 * plastic.Mn / _FT, 769.0, _ROUNDED),
        Check("Lower bound inertia ILB", "in4", inertia, 2520.0, _ROUNDED),
    ]


def _composite_girder() -> list[Check]:
    from opensees_studio.core.design.composite_beam import (
        Studs,
        equivalent_inertia,
        lower_bound_inertia,
        plastic_moment,
        stud_strength,
        transformed_section,
    )

    shape, slab = _shape("W24X76"), _slab("parallel")
    plastic = plastic_moment(shape, 50.0, slab, 90.0, 560.0)
    stud, _ = stud_strength(slab, Studs(diameter=0.75, Fu=65.0, height=4.5))
    transformed = transformed_section(shape, slab, 90.0, 29000.0)
    lower, _ = lower_bound_inertia(shape, 50.0, slab, 90.0, 581.0)
    equivalent = equivalent_inertia(shape.Ix, transformed.Itr, 581.0 / (50.0 * shape.A))
    return [
        Check("Stud strength Qn", "kip", stud, 21.5, _ROUNDED),
        Check("Compression block a", "in", plastic.a, 1.83, _ROUNDED),
        Check("Mn at 50 % composite action", "kip·ft", plastic.Mn / _FT, 1420.0, _ROUNDED),
        Check("Transformed inertia Itr", "in4", transformed.Itr, 6790.0, _ROUNDED),
        Check("Lower bound inertia ILB", "in4", lower, 4730.0, _ROUNDED),
        Check("Equivalent inertia", "in4", equivalent, 5480.0, _ROUNDED),
    ]


def _vibration_checks(result: Any, printed: dict[str, float]) -> list[Check]:
    found = {
        "Beam inertia Ij": ("in4", result.beam.inertia),
        "Beam deflection": ("in", result.beam.deflection),
        "Beam frequency": ("Hz", result.beam.frequency),
        "Beam panel width": ("ft", result.beam.width / _FT),
        "Beam panel weight": ("lb", result.beam.weight),
        "Girder inertia Ig": ("in4", result.girder.inertia),
        "Girder deflection": ("in", result.girder.deflection),
        "Girder frequency": ("Hz", result.girder.frequency),
        "Girder panel width": ("ft", result.girder.width / _FT),
        "Girder panel weight": ("lb", result.girder.weight),
        "Floor frequency fn": ("Hz", result.fn),
        "Equivalent weight W": ("lb", result.weight),
        "Peak acceleration ap/g": ("-", result.acceleration),
    }
    return [
        Check(name, unit, value, printed[name], _ROUNDED) for name, (unit, value) in found.items()
    ]


def _office_bay() -> list[Check]:
    from opensees_studio.core.design.composite_beam import concrete_modulus
    from opensees_studio.core.design.floor_vibration import (
        FloorInput,
        FloorMember,
        FloorSlab,
        floor_vibration,
    )

    floor = FloorInput(
        FloorSlab(tc=3.25, hr=2.0, Ec=concrete_modulus(110.0, 4.0) * 1000.0, weight=41.0 / 144),
        FloorMember(
            span=35 * _FT,
            spacing=10 * _FT,
            area=10.3,
            inertia=510.0,
            depth=17.7,
            weight=35 / _FT,
            factor=1.5,
        ),
        FloorMember(
            span=30 * _FT, spacing=35 * _FT, area=14.7, inertia=984.0, depth=20.8, weight=50 / _FT
        ),
        es=29e6,
        live=11 / 144,
        superimposed=4 / 144,
        damping=0.03,
        floor_width=150 * _FT,
        floor_length=105 * _FT,
        g=386.0,
        po=65.0,
    )
    return _vibration_checks(
        floor_vibration(floor),
        {
            "Beam inertia Ij": 1840.0,
            "Beam deflection": 0.376,
            "Beam frequency": 5.77,
            "Beam panel width": 32.2,
            "Beam panel weight": 101_000.0,
            "Girder inertia Ig": 3280.0,
            "Girder deflection": 0.408,
            "Girder frequency": 5.54,
            "Girder panel width": 63.8,
            "Girder panel weight": 116_000.0,
            "Floor frequency fn": 3.99,
            "Equivalent weight W": 109_000.0,
            "Peak acceleration ap/g": 0.0049,
        },
    )


def _joist_bay() -> list[Check]:
    from opensees_studio.core.design.composite_beam import concrete_modulus
    from opensees_studio.core.design.floor_vibration import (
        FloorInput,
        FloorMember,
        FloorSlab,
        Joist,
        floor_vibration,
    )

    floor = FloorInput(
        FloorSlab(tc=3.5, hr=1.5, Ec=concrete_modulus(145.0, 3.0) * 1000.0, weight=53.4 / 144),
        FloorMember(
            span=30 * _FT,
            spacing=4 * _FT,
            area=1.91,
            inertia=0.0,
            depth=30.0,
            weight=17.6 / _FT,
            c_top=13.4,
            joist=Joist(i_chords=384.0, depth=30.0),
        ),
        FloorMember(
            span=20 * _FT,
            spacing=30 * _FT,
            area=16.2,
            inertia=1350.0,
            depth=23.6,
            weight=55 / _FT,
            seat=2.5,
        ),
        es=29e6,
        live=11 / 144,
        superimposed=4 / 144,
        damping=0.03,
        floor_width=60 * _FT,
        floor_length=90 * _FT,
        g=386.0,
        po=65.0,
        cg=1.6,
        girder_on_seats=True,
    )
    return _vibration_checks(
        floor_vibration(floor),
        {
            "Beam inertia Ij": 587.0,
            "Beam deflection": 0.312,
            "Beam frequency": 6.33,
            "Beam panel width": 31.2,
            "Beam panel weight": 68_100.0,
            "Girder inertia Ig": 2300.0,
            "Girder deflection": 0.121,
            "Girder frequency": 10.2,
            "Girder panel width": 37.7,
            "Girder panel weight": 56_300.0,
            "Floor frequency fn": 5.37,
            "Equivalent weight W": 65_700.0,
            "Peak acceleration ap/g": 0.00503,
        },
    )


def _joist_inertia() -> list[Check]:
    from opensees_studio.core.design.sji_joist import joist_inertia

    return [Check("Joist inertia IJ", "in4", joist_inertia(148.0, 40.0), 247.0, 5e-3)]


CASES: list[Case] = [
    Case(
        "D-29",
        "Composite beam with the deck across it",
        "Design, AISC 360-22",
        "Stud strength, flexural strength of the partially composite section and lower "
        "bound moment of inertia, as printed (three figures).",
        "W21x50, Fy = 50 ksi, 45 ft span at 10 ft; 4 1/2 in. of 4 ksi concrete over a 3 in. "
        "deck; 3/4 in. studs in the weak position.",
        _composite_beam,
        source=(Citation(AISC_EXAMPLES_16, item="Example I.1", page="I-10 to I-11", checked=READ),),
    ),
    Case(
        "D-30",
        "Composite girder with the deck along it",
        "Design, AISC 360-22",
        "The direct calculation of the example: Mn, Qn, Itr, ILB and the equivalent inertia.",
        "W24x76, Fy = 50 ksi, 30 ft span, effective width 90 in.; the slab of D-29; "
        "ΣQn = 560 kip for strength and 581 kip for deflection.",
        _composite_girder,
        source=(Citation(AISC_EXAMPLES_16, item="Example I.2", page="I-26 to I-34", checked=READ),),
    ),
    Case(
        "D-31",
        "Walking vibration of an office bay with hot-rolled beams",
        "Design, AISC Design Guide 11",
        "Every step the example prints, from the transformed inertias to ap/g.",
        "Exterior bay: W18x35 beams of 35 ft at 10 ft on a W21x50 girder of 30 ft, 5 1/4 in. "
        "of lightweight concrete, 3 % damping.",
        _office_bay,
        source=(Citation(AISC_DG11, item="Example 4.1", page="30 to 37", checked=READ),),
    ),
    Case(
        "D-32",
        "Walking vibration of an office bay with open web joists",
        "Design, AISC Design Guide 11",
        "Every step the example prints, with the joist shear reduction (3-9a) and the joist "
        "seats on the girder (3-11).",
        "Interior bay: 30K12 joists of 30 ft at 4 ft on a W24x55 girder of 20 ft, 5 in. of "
        "normal weight concrete, 3 % damping.",
        _joist_bay,
        source=(Citation(AISC_DG11, item="Example 4.2", page="37 to 45", checked=READ),),
    ),
    Case(
        "D-33",
        "Moment of inertia of a K-series joist",
        "Design, SJI",
        "IJ = 26.767 W (L - 0.33)³ 10⁻⁶ from the L/360 load of the load table.",
        "24K7 of 40 ft, with 148 lb/ft for L/360.",
        _joist_inertia,
        source=(
            Citation(
                VULCRAFT, item="Joist moment of inertia and deflection", page="21", checked=READ
            ),
        ),
    ),
]
