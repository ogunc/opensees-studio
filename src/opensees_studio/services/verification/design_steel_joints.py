"""Steel joints of AISC 360 Chapters J and K: flange plates, gussets and HSS trusses."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from opensees_studio.services.verification.base import Case, Check
from opensees_studio.services.verification.sources import (
    AISC_DG24,
    AISC_DG29,
    AISC_EXAMPLES_16,
    READ,
    Citation,
)

_E = 29000.0  # ksi


def _shape(name: str) -> Any:
    from opensees_studio.core.units import UnitSystem
    from opensees_studio.services.steel_design import shape_in_units

    return shape_in_units(name, UnitSystem.US_IN_KIP)


def _named(checks: Sequence[Any]) -> dict[str, Any]:
    return {check.name: check for check in checks}


def _capacities(checks: Mapping[str, Any], printed: Mapping[str, float], tol: float) -> list[Check]:
    """The available strengths of ``checks`` beside the printed ones, in kips."""
    return [Check(name, "kip", checks[name].capacity, ref, tol) for name, ref in printed.items()]


def _flange_joint(**changes: Any) -> Any:
    """The connection of Examples II.B-1 and II.B-2: W18X50 on a W14X99."""
    from opensees_studio.core.design.steel_joint_model import FlangePlateJoint

    data: dict[str, Any] = {
        "id": 1,
        "beam_element_id": 1,
        "column_element_id": 2,
        "top_width": 7.0,
        "top_thickness": 0.75,
        "bottom_width": 7.0,
        "bottom_thickness": 0.75,
        "column_weld_leg": 0.375,
        "setback": 0.5,
        "bolt_diameter": 0.875,
        "bolt_rows": 4,
        "bolt_spacing": 3.0,
        "gage": 4.0,
        "edge": 1.5,
        "first_bolt": 2.0,
        "web_thickness": 0.375,
        "web_bolts": 3,
        "web_spacing": 3.0,
        "web_edge_vertical": 1.5,
        "web_edge_horizontal": 2.0,
        "web_weld_leg": 0.25,
        "fexx": 70.0,
    }
    return FlangePlateJoint(**{**data, **changes})


def _flange_checks(joint: Any) -> dict[str, Any]:
    from opensees_studio.core.design import flange_plates as fp

    return _named(
        fp.flange_plate_checks(
            joint,
            fp.SteelMember(_shape("W18X50"), 50.0, 65.0),
            fp.SteelMember(_shape("W14X99"), 50.0, 65.0),
            fp.FlangePlateForces(m=252.0 * 12.0, v=42.0),
            fp.ColumnSite(end_distance=1.0e4),
            plate_steel=(50.0, 65.0),
            fnv=54.0,
            e=_E,
            inch=1.0,
        )
    )


def _bolted_flange_plates() -> list[Check]:
    checks = _flange_checks(_flange_joint())
    printed = {
        "Top plate: bolts, bearing and tearout": 194.0,
        "Top plate: block shear of the beam flange": 294.0,
        "Top plate: tension yielding": 237.0,
        "Top plate: tension rupture": 183.0,
        "Top plate: block shear": 300.0,
        "Top plate: compression": 237.0,
        "Web plate: bolts, bearing and tearout": 71.2,
        "Web plate: shear yielding": 101.0,
        "Web plate: shear rupture": 65.9,
        "Web plate: block shear": 82.2,
        "Column: flange local bending": 171.0,
        "Column: web local crippling": 233.0,
    }
    force = checks["Top plate: tension yielding"].demand
    return [
        Check("Force in the flange plate", "kip", force, 161.0, 0.006),
        *_capacities(checks, printed, 0.006),
    ]


def _welded_flange_plates() -> list[Check]:
    checks = _flange_checks(
        _flange_joint(
            attachment="welded",
            top_width=6.0,
            top_thickness=1.0,
            bottom_width=8.75,
            beam_weld_leg=0.3125,
            top_weld_length=8.94,
            bottom_weld_length=12.5,
            column_weld_leg=0.4375,
        )
    )
    printed = {
        "Top plate: tension yielding": 270.0,
        "Top plate: weld to the beam": 169.0,
        "Bottom plate: compression": 295.0,
    }
    force = checks["Top plate: tension yielding"].demand
    return [
        Check("Force in the flange plate", "kip", force, 160.0, 0.005),
        *_capacities(checks, printed, 0.005),
    ]


def _corner_gusset(**changes: Any) -> Any:
    """The gusset of Design Guide 29, Example 5.1."""
    from opensees_studio.core.design.steel_joint_model import GussetJoint

    data: dict[str, Any] = {
        "id": 1,
        "brace_element_id": 1,
        "end": "j",
        "beam_element_id": 2,
        "column_element_id": 3,
        "thickness": 1.0,
        "bolt_diameter": 0.875,
        "bolt_grade": "A325-X",
        "bolt_lines": 2,
        "bolt_rows": 7,
        "bolt_spacing": 3.0,
        "gage": 3.0,
        "edge": 1.5,
        "side_edge": 2.0,
        "buckling_length": 9.76,
        "beam_length": 31.5,
        "beam_weld_leg": 0.4375,
        "column_length": 20.5,
        "column_weld_leg": 0.375,
        "clip": 0.75,
        "fexx": 70.0,
    }
    return GussetJoint(**{**data, **changes})


def _gusset() -> list[Check]:
    from opensees_studio.core.design import gusset_plate as gp
    from opensees_studio.core.design.double_angle import DoubleAngleShape
    from opensees_studio.core.design.flange_plates import SteelMember

    joint = _corner_gusset()
    # 2L8X6X1 with the long legs on the gusset.
    angles = DoubleAngleShape(
        "2L8X6X1", 26.2, 8.0, 6.0, 1.0, 1.0, 2.65, 161.0, 78.0, 30.0, 25.0, 8.7, 1.28
    )
    brace = gp.brace_end(angles, joint.thickness)
    assert brace is not None
    steel: dict[str, Any] = {"plate_steel": (50.0, 65.0), "e": _E, "inch": 1.0}
    checks = _named(
        gp.brace_checks(
            joint, brace, 840.0, label="Brace", brace_steel=(36.0, 58.0), fnv=68.0, **steel
        )
    )
    forces = gp.uniform_force(
        840.0, math.atan(12.0 / 11.125), eb=10.7, ec=7.0, alpha_bar=17.5, beta=12.0
    )
    edge = _named(
        gp.interface_checks(
            joint,
            label="Beam",
            shear=440.0,
            normal=269.0,
            moment=0.0,
            length=31.5,
            leg=0.4375,
            support=SteelMember(_shape("W21X83"), 50.0, 65.0),
            end_distance=17.5,
            **steel,
        )
    )
    return [
        Check("Width of the Whitmore section", "in", gp.whitmore(joint, brace), 23.8, 3e-3),
        *_capacities(
            checks,
            {
                "Brace: bolts, bearing and tearout": 856.0,
                "Brace: net section of the brace": 879.0,
                "Brace: block shear of the brace": 938.0,
                "Brace: block shear of the gusset": 855.0,
            },
            5e-3,
        ),
        Check("Vertical force on the column, Vc", "kip", forces.vc, 302.0, 3e-3),
        Check("Horizontal force on the column, Hc", "kip", forces.hc, 176.0, 3e-3),
        Check("Vertical force on the beam, Vb", "kip", forces.vb, 269.0, 3e-3),
        Check("Horizontal force on the beam, Hb", "kip", forces.hb, 440.0, 3e-3),
        *_capacities(
            edge,
            {"Beam: gusset shear yielding": 945.0, "Beam: gusset normal yielding": 1420.0},
            3e-3,
        ),
        Check(
            "Fillet leg needed on the beam", "1/16 in", edge["Beam: weld"].ratio * 7.0, 6.20, 3e-3
        ),
    ]


def _slotted_hss() -> list[Check]:
    from opensees_studio.core.design import gusset_plate as gp

    joint = _corner_gusset(
        attachment="welded", thickness=0.5, brace_weld_leg=0.25, brace_weld_length=16.0
    )
    out: list[Check] = []
    for name, shown, u, strength in (
        ("HSS6X4X3/8", "HSS6X4X3/8", 0.919, 248.0),
        ("HSS6.000X0.500", "HSS6.000X0.500", 0.991, 349.0),
    ):
        brace = gp.brace_end(_shape(name), 0.5)
        assert brace is not None
        checks = _named(
            gp.brace_checks(
                joint,
                brace,
                200.0,
                label="Brace",
                brace_steel=(50.0, 62.0),
                plate_steel=(50.0, 65.0),
                fnv=54.0,
                e=_E,
                inch=1.0,
            )
        )
        out += [
            Check(f"{shown}: U", "-", gp.shear_lag(brace, 16.0, welded=True), u, 1e-3),
            Check(
                f"{shown}: φt Pn",
                "kip",
                checks["Brace: net section of the brace"].capacity,
                strength,
                3e-3,
            ),
        ]
    return out


def _tube(size: tuple[float, float] | float, t: float, area: float, fy: float) -> Any:
    """A tube with the areas and walls printed in Design Guide 24."""
    from opensees_studio.core.design.hss_joints import Tube

    if isinstance(size, float):
        modulus = math.pi * (size**4 - (size - 2 * t) ** 4) / (32.0 * size)
        return Tube(True, size, size, t, area, modulus, fy, 58.0)
    h, b = size
    modulus = (b * h**3 - (b - 2 * t) * (h - 2 * t) ** 3) / (6.0 * h)
    return Tube(False, h, b, t, area, modulus, fy, 58.0)


def _joint(chord: Any, branches: list[Any], sides: Any, **options: float) -> dict[str, Any]:
    from opensees_studio.core.design import hss_joints as hj

    return _named(
        hj.hss_joint_checks(
            chord,
            branches,
            hj.ChordState(sides),
            fexx=70.0,
            e=_E,
            inch=1.0,
            ksi=1.0,
            **options,  # type: ignore[arg-type]
        )
    )


def _hss_joints() -> list[Check]:
    from opensees_studio.core.design.hss_joints import Branch

    out: list[Check] = []

    def add(example: str, checks: dict[str, Any], printed: dict[str, float], tol: float) -> None:
        for name, reference in printed.items():
            out.append(Check(f"{example}, {name}", "kip", checks[name].capacity, reference, tol))

    # 8.1: the chord stress behind the printed Qf = 0.915.
    n = 0.2305 * 42.0 * 6.20
    checks = _joint(
        _tube(6.0, 0.349, 6.20, 42.0),
        [Branch("Branch", _tube(4.0, 0.233, 2.76, 42.0), 45.0, 1, 1, -50.0)],
        ((-n, 0.0), (-2 * n, 0.0)),
    )
    add(
        "8.1",
        checks,
        {
            "Branch: chord plastification (T, Y)": 91.8,
            "Branch: chord punching (T, Y)": 180.0,
        },
        1e-2,
    )

    tube = _tube(6.625, 0.349, 6.88, 46.0)
    checks = _joint(
        _tube(10.0, 0.465, 13.9, 46.0),
        [Branch("Post", tube, 90.0, 1, 1, -119.0), Branch("Diagonal", tube, 50.0, 1, -1, 155.0)],
        ((200.0, 0.0), (300.0, 0.0)),
        eccentricity=-2.5,
    )
    add(
        "8.2",
        checks,
        {
            "Post: chord plastification (K)": 194.0,
            "Diagonal: chord plastification (K)": 254.0,
        },
        6e-3,
    )

    # 8.3: e leaves the 0.960 in between the branches of each side.
    lean = math.radians(35.0)
    e = (0.960 + 6.0 / math.sin(lean)) * math.tan(lean) / 2.0 - 4.0
    tube = _tube((6.0, 8.0), 0.349, 8.97, 46.0)
    checks = _joint(
        _tube((8.0, 8.0), 0.233, 7.10, 46.0),
        [
            Branch(
                "Branch" if (side, way) == (1, 1) else f"{side}{way}", tube, 35.0, side, way, -70.0
            )
            for side in (1, -1)
            for way in (1, -1)
        ],
        ((10.0, 0.0), (10.0, 0.0)),
        eccentricity=e,
    )
    add(
        "8.3",
        checks,
        {
            "Branch: chord side walls, yielding (cross)": 442.0,
            "Branch: chord side walls, buckling (cross)": 75.4,
        },
        5e-3,
    )

    checks = _joint(
        _tube((8.0, 8.0), 0.465, 13.5, 46.0),
        [
            Branch("Through", _tube((6.0, 4.0), 0.291, 5.26, 46.0), 45.0, 1, -1, -138.0),
            Branch("Overlapping", _tube((5.0, 3.0), 0.233, 3.37, 46.0), 45.0, 1, 1, 138.0),
        ],
        ((-300.0, 0.0), (-100.0, 0.0)),
        eccentricity=-2.0,
    )
    add(
        "8.4",
        checks,
        {
            "Overlapping: branch, uneven load (K, overlapped)": 151.0,
            "Through: branch, uneven load (K, overlapped)": 236.0,
        },
        5e-3,
    )

    tube = _tube((8.0, 8.0), 0.349, 10.4, 46.0)
    checks = _joint(
        _tube((12.0, 12.0), 0.581, 25.7, 46.0),
        [
            Branch("Branch", tube, 45.0, 1, 1, -240.0),
            Branch("T", tube, 45.0, 1, -1, 127.0),
            Branch("P", tube, 90.0, -1, 1, -113.0 * math.sin(math.radians(45.0))),
        ],
        ((-430.0, 0.0), (-80.0, 0.0)),
        eccentricity=0.907,
    )
    add(
        "8.5",
        checks,
        {
            "Branch: chord wall plastification (K)": 415.0,
            "Branch: chord wall plastification (cross)": 277.0,
        },
        5e-3,
    )
    total = checks["Branch: K + X, sum of ratios"].ratio
    return [*out, Check("8.5, Branch: K + X, sum of ratios", "-", total, 0.714, 6e-3)]


CASES = [
    Case(
        "D-51",
        "AISC 360: bolted flange-plated moment connection",
        "Design, AISC 360-22",
        "Force of the flange plates and available strengths of the plates, their bolts, the web "
        "plate and the column (LRFD).",
        "W18X50 beam on the flange of a W14X99 column, plates of 7 x 3/4 in. with eight 7/8 in. "
        "A325-N bolts, web plate of 3/8 in. with three bolts. Mu = 252 kip-ft, Vu = 42 kip.",
        _bolted_flange_plates,
        source=(
            Citation(AISC_EXAMPLES_16, item="Example II.B-1", page="IIB-2 to IIB-19", checked=READ),
        ),
    ),
    Case(
        "D-52",
        "AISC 360: welded flange-plated moment connection",
        "Design, AISC 360-22",
        "Force of the flange plates and available strengths of the plates and of the weld to "
        "the beam (LRFD).",
        "The members and forces of D-51; top plate of 6 x 1 in. and bottom plate of "
        "8 3/4 x 3/4 in., 5/16 in. fillets to the beam.",
        _welded_flange_plates,
        source=(
            Citation(
                AISC_EXAMPLES_16, item="Example II.B-2", page="IIB-20 to IIB-26", checked=READ
            ),
        ),
    ),
    Case(
        "D-53",
        "AISC 360: gusset of a brace at a beam and a column",
        "Design, AISC 360-22",
        "Whitmore section, bolts, net section, block shear, forces of the uniform force method "
        "and weld to the beam (LRFD).",
        "2L8X6X1 brace with 840 kip and fourteen 7/8 in. A325-X bolts, gusset of 1 in., "
        "W21X83 beam on the flange of a W14X90 column.",
        _gusset,
        source=(Citation(AISC_DG29, item="Example 5.1", page="43 to 58", checked=READ),),
    ),
    Case(
        "D-54",
        "AISC 360: slotted HSS brace on a gusset",
        "Design, AISC 360-22",
        "Shear lag factor U and tensile rupture of the net section (LRFD).",
        "A 1/2 in. gusset slotted 16 in. into a HSS6X4X3/8 and into a HSS6.000X0.500.",
        _slotted_hss,
        source=(
            Citation(
                AISC_EXAMPLES_16,
                item="Examples D.4 and D.5",
                page="D-11 to D-16",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-55",
        "AISC 360 Chapter K: joints of HSS trusses",
        "Design, AISC 360-22",
        "Available strengths of a round Y and an overlapped round K joint, and of a cross, an "
        "overlapped K and an unbalanced gapped K joint of rectangular HSS (LRFD).",
        "The members of the examples, with the wall thicknesses and areas printed there.",
        _hss_joints,
        source=(
            Citation(
                AISC_DG24,
                item="Examples 8.1 to 8.5",
                page="100, 102, 106, 110 and 115",
                checked=READ,
            ),
        ),
    ),
]
