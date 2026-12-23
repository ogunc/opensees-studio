"""Cold-formed steel: AISI S100 members and steel deck diaphragms."""

from __future__ import annotations

from typing import Any

from opensees_studio.services.verification.base import Case, Check
from opensees_studio.services.verification.sources import (
    AISI_DSM_GUIDE,
    AISI_MANUAL_2002,
    READ,
    SDI_DDM4,
    Citation,
)


def _c9() -> Any:
    from opensees_studio.core.sections.cold_formed import ColdFormedShape

    return ColdFormedShape(profile="CS", d=9.0, bf=2.5, t=0.059, r=0.1875, lip=0.773)


def _section_properties() -> list[Check]:
    from opensees_studio.core.sections.cold_formed import ColdFormedShape, properties

    zee = ColdFormedShape(
        profile="ZS", d=8.0, bf=2.25, t=0.059, r=0.1875, lip=0.910, lip_angle=50.0
    )
    units = {"A": "in2", "J": "in4", "Cw": "in6", "ro": "in"}
    checks = []
    # Printed with three significant figures.
    for shape, printed, warping in (
        (_c9(), {"A": 0.881, "Ix": 10.3, "Iy": 0.698, "J": 0.00102, "ro": 3.90}, 11.9),
        (zee, {"A": 0.822, "Ix": 7.76, "Iy": 1.08, "I2": 0.481, "J": 0.000954}, 12.7),
    ):
        found = properties(shape)
        checks += [
            Check(
                f"{shape.designation}: {key}",
                units.get(key, "in4"),
                getattr(found, key),
                value,
                1e-2,
            )
            for key, value in printed.items()
        ]
        # The manual's Cw equation has square corners.
        square = properties(shape.model_copy(update={"r": 0.0}))
        name = f"{shape.designation}: Cw, square corners"
        checks.append(Check(name, units["Cw"], square.Cw, warping, 1e-2))
    return checks


def _direct_strength() -> list[Check]:
    from opensees_studio.core.design.aisc360 import Steel
    from opensees_studio.core.design.aisi_s100 import cold_formed_member, flexure_major

    steel = Steel(Fy=55.0, E=29500.0, G=11300.0, Fu=70.0)
    member = cold_formed_member(_c9(), steel.E)
    my, py = 55.0 * member.Sx, 55.0 * member.A
    beam_distortional, column_distortional = (
        member.bending_x.distortional,
        member.axial.distortional,
    )
    assert beam_distortional is not None and column_distortional is not None
    lrfd = flexure_major(member, steel, "LRFD", unbraced=0.0)
    asd = flexure_major(member, steel, "ASD", unbraced=0.0)

    def step(label: str) -> float:
        value = next(s.value for s in lrfd.steps if s.label.startswith(label))
        assert value is not None
        return float(value)

    return [
        Check("My", "kip·in", my, 126.55, 1e-2),
        Check("Py", "kip", py, 48.42, 1e-2),
        # Two finite strip programs, and ratios printed with two decimals.
        Check("Mcrl / My", "-", member.bending_x.local / my, 0.67, 3e-2),
        Check("Mcrd / My", "-", beam_distortional / my, 0.85, 3e-2),
        Check("Pcrl / Py", "-", member.axial.local / py, 0.12, 4e-2),
        Check("Pcrd / Py", "-", column_distortional / py, 0.27, 3e-2),
        Check("Mnl, local buckling", "kip·in", step("F3.2.1 local-global"), 94.0, 1e-2),
        Check("Mnd, distortional", "kip·in", step("F4.1 distortional buckling"), 93.0, 1e-2),
        Check("φMn (LRFD)", "kip·in", lrfd.available, 84.0, 1e-2),
        Check("Mn/Ω (ASD)", "kip·in", asd.available, 56.0, 1e-2),
    ]


def _deck_diaphragm() -> list[Check]:
    from opensees_studio.core.design import deck_diaphragm as dd

    t, fu = 0.0358, 45.0
    weld = dd.arc_spot_weld(0.625, t, fu)
    sidelap = dd.screw_bearing(0.190, t, fu, t, fu)
    edge = dd.screw_bearing(0.216, t, fu, 0.1875, 60.0)
    end, interior = dd.PATTERNS["36/7"], dd.PATTERNS["36/4"]
    found = dd.connection_strength(
        length=18.0,
        lv=6.0,
        h=1.5,
        t=t,
        end=end,
        interior=interior,
        n_interior=2,
        n_sidelap=12,
        n_edge=9,
        pnf=weld,
        pns=sidelap,
        pnfs=edge,
    )
    omega, phi = dd.FACTORS[("wind", "weld")]
    stiffness, _c, _dn = dd.stiffness(
        t=t,
        d=6.0,
        s=8.19,
        pitch_width=36.0,
        length=18.0,
        end=end,
        interior=interior,
        n_interior=2,
        n_sidelap=12,
        sf=dd.flexibility("weld", t),
        ss=dd.flexibility("sidelap_screw", t),
        warping=925.0,
        spans=3,
    )
    asd = dd.available(found.nominal, omega, phi, "ASD")
    return [
        Check("Arc spot weld Pnf", "kip", weld, 2.088, 5e-3),
        Check("Side-lap screw Pns", "kip", sidelap, 0.558, 5e-3),
        Check("Edge screw into the HSS", "kip", edge, 0.940, 5e-3),
        Check("Sni, interior panel", "kip/ft", found.interior, 0.945, 5e-3),
        Check("Snc, corner fasteners", "kip/ft", found.corner, 0.964, 5e-3),
        Check("Sne, edge panel", "kip/ft", found.edge, 1.243, 5e-3),
        Check("φSn, wind (LRFD)", "kip/ft", dd.available(found.nominal, omega, phi), 0.662, 5e-3),
        Check("Sn/Ω, wind (ASD)", "kip/ft", asd, 0.402, 5e-3),
        Check("Stiffness G'", "kip/in", stiffness, 86.1, 5e-3),
    ]


CASES: list[Case] = [
    Case(
        "D-22",
        "Gross properties of a cee and a zee",
        "Design, AISI S100",
        "The printed properties of the full section, three significant figures. The manual takes "
        "Cw with square corners, so it is compared that way; the program designs with the "
        "rounded corners, which give 6 % less for the cee and 2 % less for the zee. The "
        "manual's j is left out: it divides a square-corner integral by the Iy of the "
        "rounded section.",
        "Cee 9CS2.5x059 and zee 8ZS2.25x059 (lips at 50°), inside radius 3/16 in.",
        _section_properties,
        source=(
            Citation(
                AISI_MANUAL_2002,
                item="Tables I-1 and I-4 (C- and Z-sections with lips)",
                page="I-16 and I-29",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-23",
        "Direct Strength Method: buckling loads and a braced beam",
        "Design, AISI S100-16",
        "Elastic local and distortional buckling of the section (the guide uses the finite "
        "strip program CUFSM and prints two decimals), and Mnl, Mnd, φMn and Mn/Ω of the fully braced beam.",
        "9CS2.5x059, Fy = 55 ksi, E = 29500 ksi, bent about its major axis, fully braced.",
        _direct_strength,
        source=(
            Citation(
                AISI_DSM_GUIDE,
                item="Section 3.2.1 and Example 8.1.1",
                page="17 to 18 and from 78",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-24",
        "Steel deck diaphragm: strength and stiffness",
        "Design, AISI S310",
        "Fastener strengths, Sni, Snc, Sne, wind design strength and G'. The panel buckling "
        "strength of the example (11.03 kip/ft) is left out: it takes I where Eq. D2.1-1 "
        "has I³. It governs neither way.",
        "WR 20 gage roof deck, three 6 ft spans: 5/8 in. arc spot welds (36/7 at the ends, "
        "36/4 inside), four #10 side-lap screws and three #12 edge screws per span.",
        _deck_diaphragm,
        source=(Citation(SDI_DDM4, item="Example 17", page="10-81 to 10-92", checked=READ),),
    ),
]
