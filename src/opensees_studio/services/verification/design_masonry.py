"""Masonry: TMS 402 reinforced shear walls and the simplified method of RNC-07."""

from __future__ import annotations

from opensees_studio.services.verification.base import Case, Check
from opensees_studio.services.verification.sources import (
    KLINGNER,
    READ,
    RNC_07,
    TALY,
    Citation,
)


def _flexure() -> list[Check]:
    from opensees_studio.core.masonry.tms402 import Bar, Section, nominal_moment

    bars = tuple(Bar(4.0 + 24.0 * i, 0.44) for i in range(10))
    wall = Section(224.0, 7.625, bars, 2.0, 60.0, 29_000.0, 0.0025)
    alone, loaded = nominal_moment(wall, 0.0), nominal_moment(wall, 465.0)
    assert alone is not None and loaded is not None
    return [
        Check("Neutral axis c, no axial load", "in", alone.c, 20.0, 2e-2),
        Check("Mn, no axial load", "kip·ft", alone.mn / 12.0, 2297.0, 1e-2),
        Check("Neutral axis c, 465 kip", "in", loaded.c, 60.0, 1e-2),
        Check("φMn, 465 kip", "kip·ft", 0.9 * loaded.mn / 12.0, 4712.0, 1e-2),
    ]


def _shear() -> list[Check]:
    from opensees_studio.core.masonry.tms402 import shear_strength

    clay = shear_strength(
        an=7.5 * 285.0,
        fm=2500.0,
        mu=36.0e6,
        vu=120_000.0,
        dv=285.0,
        pu=0.9 * 360_000.0,
        av=0.31,
        s=24.0,
        fy=60_000.0,
        psi=1.0,
    )
    block = shear_strength(
        an=7.63 * 96.0,
        fm=2000.0,
        mu=234.0,
        vu=16.69,
        dv=8.0,
        pu=18_600.0,
        av=0.0,
        s=0.0,
        fy=60_000.0,
        psi=1.0,
    )
    return [
        Check("Clay wall, Vnm", "kip", clay.vnm / 1000.0, 321.4, 2e-3),
        Check("Clay wall, Vns (#5 at 24 in.)", "kip", clay.vns / 1000.0, 110.4, 2e-3),
        # The limit of the same section, 4 An √f'm, which the example does not reach.
        Check("Clay wall, Vn at its limit", "kip", clay.vn / 1000.0, 427.5, 1e-9),
        Check("Block wall, Vnm", "lb", block.vnm, 78_354.0, 1e-3),
    ]


def _maximum_steel() -> list[Check]:
    from opensees_studio.core.masonry.tms402 import Bar, Section, critical_axial_capacity

    fm, fy, eps_y, eps_mu, width, depth, count = 2500.0, 60e3, 0.00207, 0.0035, 7.5, 285.0, 2001
    checks = []
    for alpha in (4.0, 3.0):
        strain = alpha * eps_y + eps_mu
        rho = 0.64 * fm * (eps_mu / strain) / (fy * (alpha * eps_y - eps_mu) / strain)
        bars = tuple(
            Bar(depth * i / (count - 1), rho * width * depth / count) for i in range(count)
        )
        section = Section(depth, width, bars, fm, fy, fy / eps_y, eps_mu)
        # At ρmax the section holds no axial load beyond its own equilibrium: 1 + 0.
        held = critical_axial_capacity(section, alpha) / (fm * width * depth)
        checks.append(
            Check(f"1 + N / (f'm b d) at ρmax, α = {alpha:g}", "-", 1.0 + held, 1.0, 2e-3)
        )
    return checks


def _simplified_method() -> list[Check]:
    from opensees_studio.core.masonry import MasonryWall
    from opensees_studio.core.masonry.simplified import SimplifiedCheckSettings, simplified_check

    # The example gives the floor weights, so the walls weigh nothing here.
    area, ton = 63.0, 9.80665  # m2, kN
    roof, floor = 40.64, 43.16  # ton
    corners = [(0.0, 0.0), (9.0, 0.0), (9.0, 7.0), (0.0, 7.0)]
    walls = [
        MasonryWall(
            id=4 * storey + side + 1,
            start=corners[side],
            end=corners[(side + 1) % 4],
            height=2.5,
            thickness=0.15,
            base=2.5 * storey,
        )
        for storey in (0, 1)
        for side in range(4)
    ]

    def check(hollow: bool) -> object:
        settings = SimplifiedCheckSettings(
            hollow_pieces=hollow,
            floor_areas_m2=[area, area],
            unit_weight_kn_m3=1e-9,
            floor_dead_kpa=0.0,
            floor_live_kpa=floor * ton / area,
            roof_live_kpa=roof * ton / area,
        )
        return simplified_check(walls, settings)

    solid, hollow = check(False), check(True)
    newtons = ton * 1000.0
    first, second = solid.storeys  # type: ignore[attr-defined]
    return [
        Check("Coefficient c, solid pieces", "-", solid.coefficient, 0.31, 1e-9),  # type: ignore[attr-defined]
        Check("Coefficient c, hollow pieces", "-", hollow.coefficient, 0.42, 1e-9),  # type: ignore[attr-defined]
        Check("Base shear", "ton", first.shear / newtons, 25.98, 1e-3),
        Check("Force on the roof", "ton", second.force / newtons, 16.97, 1e-3),
        Check("Force on the first level", "ton", first.force / newtons, 9.01, 1e-3),
    ]


CASES: list[Case] = [
    Case(
        "D-25",
        "Reinforced masonry shear wall: flexure with axial load",
        "Design, TMS 402",
        "Mn by strain compatibility. The book stops its trials with 2.5 and 1.2 kip out of "
        "balance; the program solves for the exact neutral axis.",
        "Wall 224 in. long and 7.625 in. thick, ten #6 at 24 in., f'm = 2 ksi, fy = 60 ksi; "
        "without axial load and with 465 kip.",
        _flexure,
        source=(Citation(TALY, item="Examples 7.17 and 7.18", page="7.99 to 7.108", checked=READ),),
    ),
    Case(
        "D-26",
        "Reinforced masonry shear wall: shear",
        "Design, TMS 402",
        "Vnm = (4 - 1.75 Mu/Vu dv) An √f'm + 0.25 Pu and Vns = 0.5 Av/s fy dv. The example "
        "of the clay wall adds them (431.8 kip); the code limits Vn to 4 An √f'm.",
        "Clay wall 285 x 7.5 in., f'm = 2500 psi, Pu = 324 kip, Mu/Vu dv = 1.05; block wall "
        "96 x 7.63 in., f'm = 2000 psi, Pu = 18.6 kip.",
        _shear,
        source=(
            Citation(KLINGNER, item="Section 6.4.3", page="215 to 218", checked=READ),
            Citation(TALY, item="Example 7.16", page="7.94", checked=READ),
        ),
    ),
    Case(
        "D-27",
        "Reinforced masonry shear wall: maximum flexural steel",
        "Design, TMS 402",
        "With evenly spread steel and no axial load, the critical strain condition gives "
        "ρmax = 0.64 f'm εmu / (fy (α εy - εmu)). At that ratio the section must hold no "
        "axial load.",
        "Wall 285 x 7.5 in. with 2001 bars, f'm = 2500 psi, fy = 60 ksi; special (α = 4) and "
        "intermediate (α = 3) walls.",
        _maximum_steel,
        source=(
            Citation(KLINGNER, item="Section 6.4.4, Figure 6.29", page="219 to 222", checked=READ),
        ),
    ),
    Case(
        "D-28",
        "Masonry house by the simplified method",
        "Design, RNC-07",
        "Reduced coefficient of Tabla 3, base shear c W and Ec. 11 for the storey forces.",
        "Two storeys of 2.5 m, 9 x 7 m in plan, in Managua (zone C, soil II, group B), "
        "with the weights of the example: 43.16 and 40.64 ton.",
        _simplified_method,
        source=(Citation(RNC_07, item="Anexo D, Ejemplo I", page="131 to 132", checked=READ),),
    ),
]
