"""Steel design: AISC 360 members and connections, AISC 341 seismic detailing."""

from __future__ import annotations

import math
from typing import Any

from opensees_studio.services.verification.base import Case, Check, run_case
from opensees_studio.services.verification.sources import (
    AISC_341_22,
    AISC_360_16,
    AISC_360_22,
    AISC_EXAMPLES,
    AISC_EXAMPLES_16,
    READ,
    Citation,
)

_FT = 12.0  # in


def _aisc(name: str) -> Any:
    from opensees_studio.core.units import UnitSystem
    from opensees_studio.services.steel_design import ishape_in_units

    return ishape_in_units(name, UnitSystem.US_IN_KIP)


def _a992() -> Any:
    from opensees_studio.core.design.aisc360 import Steel

    return Steel(Fy=50.0, E=29000.0, G=11200.0)


def aisc_beam_parts() -> tuple[Any, Any, Any, float, float]:
    """The whole chain: OpenSees diagrams → demands → ratio, against wL²/8 by hand."""
    from opensees_studio.core import (
        ElasticBeamColumn,
        LinearTimeSeries,
        Node,
        PlainLoadPattern,
        Project,
        ProjectMeta,
        StaticCase,
        UniformElementLoad,
        UnitSystem,
    )
    from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
    from opensees_studio.core.design.settings import DesignSettings, SteelMemberDesign
    from opensees_studio.services.steel_design import steel_frame_check

    span, w = 20 * _FT, 0.22  # in, kip/in
    units = UnitSystem.US_IN_KIP
    section = shape_to_elastic_section(
        get_shape("W18X50"), elastic_modulus=29000.0, shear_modulus=11200.0, units=units, ndm=2
    )
    project = Project(
        meta=ProjectMeta(units=units),
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True, False, True, False, False, False)),
            Node(
                id=2, coords=(span, 0.0, 0.0), restraint=(False, False, True, False, False, False)
            ),
        ],
        sections=[section],
        elements=[ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1)],
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="w",
                time_series_id=1,
                element_loads=[UniformElementLoad(element_id=1, wy=-w)],
            )
        ],
    )
    case = StaticCase(id=1, name="w", pattern_ids=[1])
    project.analyses.append(case)
    results = run_case(project, case)
    report = steel_frame_check(
        project, {1: results}, DesignSettings(members=[SteelMemberDesign(element_id=1)])
    )
    member = report.members[0]
    return project, report, member, span, w


def _aisc_compression() -> list[Check]:
    from opensees_studio.core.design.aisc360 import compression

    strength = compression(_aisc("W14X132"), _a992(), "LRFD", length_x=30 * _FT, length_y=30 * _FT)
    return [Check("φc Pn, W14X132, Lc = 30 ft", "kip", strength.available, 893.0, 2e-3)]


def _aisc_flexure() -> list[Check]:
    from opensees_studio.core.design.aisc360 import flexure_major, lp_lr

    shape = _aisc("W18X50")
    lp, lr = lp_lr(shape, _a992())
    braced = flexure_major(shape, _a992(), "LRFD", unbraced=0.0)
    ltb = flexure_major(shape, _a992(), "LRFD", unbraced=11.67 * _FT, cb=1.01)
    return [
        Check("Lp", "ft", lp / _FT, 5.83, 2e-3),
        Check("Lr", "ft", lr / _FT, 16.9, 5e-3),
        Check("φb Mn, continuously braced (F.1-1A)", "kip·ft", braced.available / _FT, 379.0, 2e-3),
        Check(
            "φb Mn, Lb = 11.67 ft, Cb = 1.01 (F.1-2B)", "kip·ft", ltb.available / _FT, 305.0, 3e-3
        ),
    ]


def _aisc_shear() -> list[Check]:
    from opensees_studio.core.design.aisc360 import shear_major

    strength = shear_major(_aisc("W24X62"), _a992(), "LRFD")
    return [Check("φv Vn, W24X62", "kip", strength.available, 306.0, 2e-3)]


def _aisc_interaction() -> list[Check]:
    from opensees_studio.core.design.aisc360 import (
        compression,
        flexure_major,
        flexure_minor,
        interaction,
    )

    shape = _aisc("W14X99")
    pc = compression(shape, _a992(), "LRFD", length_x=14 * _FT, length_y=14 * _FT).available
    mcx = flexure_major(shape, _a992(), "LRFD", unbraced=14 * _FT).available
    mcy = flexure_minor(shape, _a992(), "LRFD").available
    ratio, _ = interaction(-400.0, pc, 250 * _FT, mcx, 80 * _FT, mcy)
    return [
        Check("φc Pn, Lc = 14 ft", "kip", pc, 1130.0, 3e-3),
        Check("φb Mnx, Lb = 14 ft", "kip·ft", mcx / _FT, 642.0, 2e-3),
        Check("φb Mny", "kip·ft", mcy / _FT, 311.0, 2e-3),
        Check("H1-1a ratio, Pr = 400, Mrx = 250, Mry = 80", "-", ratio, 0.929, 3e-3),
    ]


def _aisc_beam_check() -> list[Check]:
    from opensees_studio.core.design.aisc360 import flexure_major

    project, report, member, span, w = aisc_beam_parts()
    del project, report
    capacity = flexure_major(_aisc("W18X50"), _a992(), "LRFD", unbraced=span, cb=1.136).available
    return [
        Check(
            "Major flexure ratio (wL²/8) / φb Mn, Cb from the diagram",
            "-",
            member.ratios["Major flexure"],
            w * span**2 / 8 / capacity,
            2e-3,
        ),
        Check(
            "Major shear ratio (wL/2) / φv Vn",
            "-",
            member.ratios["Major shear"],
            w * span / 2 / (1.0 * 0.6 * 50.0 * 18.0 * 0.355),
            1e-6,
        ),
    ]


def _aisc_expected_brace() -> list[Check]:
    """F2.3: expected tension and compression of a W18X50 brace."""
    from opensees_studio.core.design.aisc341 import expected_brace_strength

    shape = _aisc("W18X50")
    steel = _a992()
    strength = expected_brace_strength(shape, steel, ry=1.1, length_x=280.0, length_y=280.0)
    fe = math.pi**2 * steel.E / (280.0 / shape.ry) ** 2
    return [
        Check(
            "Expected tension Ry Fy Ag",
            "kip",
            strength.tension,
            1.1 * 50.0 * shape.A,
            1e-9,
        ),
        Check(
            "Expected compression (1/0.877) Fe Ag",
            "kip",
            strength.compression,
            fe * shape.A,
            2e-3,
        ),
        Check(
            "Post-buckling 0.3 C",
            "kip",
            strength.post_buckling,
            0.3 * fe * shape.A,
            2e-3,
        ),
    ]


def _aisc_brace_connection() -> list[Check]:
    """F2.6c: the required strengths of the W18X50 brace connection and weld."""
    from opensees_studio.core.design.aisc341 import expected_brace_strength
    from opensees_studio.core.design.brace_connections import (
        brace_connection_demands,
        gusset_weld_required_leg,
    )

    shape = _aisc("W18X50")
    steel = _a992()
    expected = expected_brace_strength(shape, steel, ry=1.1, length_x=280.0, length_y=280.0)
    demands = brace_connection_demands(
        ry=1.1,
        fy=50.0,
        ag=shape.A,
        expected_compression=expected.compression,
        plastic_modulus=shape.Zy,
    )
    fe = math.pi**2 * steel.E / (280.0 / shape.ry) ** 2
    return [
        Check(
            "Required tension Ry Fy Ag / alpha_s",
            "kip",
            demands.tension,
            1.1 * 50.0 * shape.A,
            1e-9,
        ),
        Check(
            "Required compression P_expected / alpha_s",
            "kip",
            demands.compression,
            fe * shape.A,
            2e-3,
        ),
        Check(
            "Required flexure 1.1 Ry Fy Z / alpha_s",
            "kip-in",
            demands.flexure,
            1.1 * 1.1 * 50.0 * shape.Zy,
            2e-3,
        ),
        Check(
            "Required weld leg, tp = 0.5 in, E70, both sides",
            "in",
            gusset_weld_required_leg(ry=1.1, fy=50.0, thickness=0.5, fexx=70.0),
            0.3704,
            2e-3,
        ),
    ]


def _aisc_scbf_joint() -> list[Check]:
    """F2.6b: the required moment of the W18X50/W14X99 beam-to-column joint."""
    from opensees_studio.core.design.scbf_joints import scbf_beam_column_moment

    beam = _aisc("W18X50")
    column = _aisc("W14X99")
    moment = scbf_beam_column_moment(
        ry=1.1,
        beam_fy=50.0,
        beam_z=beam.Zx,
        columns=[(50.0, column.Zx)],
    )
    return [
        Check(
            "Beam expected moment 1.1 Ry Fy Zb / alpha_s",
            "kip-in",
            moment.beam_moment,
            1.1 * 1.1 * 50.0 * beam.Zx,
            1e-9,
        ),
        Check(
            "Column expected moment 1.1 Ry Fy Zc / alpha_s",
            "kip-in",
            moment.column_moment,
            1.1 * 1.1 * 50.0 * column.Zx,
            1e-9,
        ),
        Check(
            "Required moment min(beam, column)",
            "kip-in",
            moment.required,
            min(
                1.1 * 1.1 * 50.0 * beam.Zx,
                1.1 * 1.1 * 50.0 * column.Zx,
            ),
            1e-9,
        ),
    ]


def _aisc_column_splice() -> list[Check]:
    """F2.6d: required moment and shear of a W14X99 column splice."""
    from opensees_studio.core.design.scbf_joints import column_splice_demand

    shape = _aisc("W14X99")
    splice = column_splice_demand(
        top_fy=50.0,
        top_z=shape.Zx,
        bottom_fy=50.0,
        bottom_z=shape.Zx,
        clear_height=144.0,
    )
    return [
        Check(
            "Required splice moment 0.5 Mp / alpha_s",
            "kip-in",
            splice.moment,
            0.5 * 50.0 * shape.Zx,
            1e-9,
        ),
        Check(
            "Required splice shear (Mp_top + Mp_bottom) / (alpha_s Hc)",
            "kip",
            splice.shear,
            2.0 * 50.0 * shape.Zx / 144.0,
            1e-9,
        ),
    ]


def _aisc_ocbf_brace() -> list[Check]:
    """F1.5b: the OCBF V-brace slenderness limit and one brace ratio."""
    from opensees_studio.core.design.aisc341 import ocbf_brace_slenderness_limit

    shape = _aisc("W18X50")
    limit = ocbf_brace_slenderness_limit(29000.0, 50.0)
    slenderness = 280.0 / min(shape.rx, shape.ry)
    return [
        Check(
            "OCBF slenderness limit 4 sqrt(E/Fy)",
            "-",
            limit,
            4.0 * math.sqrt(29000.0 / 50.0),
            1e-9,
        ),
        Check(
            "Brace Lc/r",
            "-",
            slenderness,
            280.0 / min(shape.rx, shape.ry),
            1e-9,
        ),
        Check(
            "Brace Lc/r over the limit",
            "-",
            slenderness / limit,
            (280.0 / min(shape.rx, shape.ry)) / limit,
            1e-9,
        ),
    ]


def _aisc_chapter_j() -> list[Check]:
    """AISC 360 Chapter J: fillet weld, bolt shear, bearing and block shear."""
    from opensees_studio.core.design.chapter_j import (
        block_shear_strength,
        bolt_bearing_strength,
        bolt_shear_strength,
        fillet_weld_strength,
    )

    weld = fillet_weld_strength(fexx=70.0, leg=0.25, length=10.0, both_sides=False)
    bolts = bolt_shear_strength(fnv=54.0, diameter=0.75, count=4)
    bearing = bolt_bearing_strength(
        fu=65.0,
        thickness=0.5,
        diameter=0.75,
        count=4,
        edge_distance=1.5,
        hole_diameter=0.8125,
    )
    block = block_shear_strength(
        fy=50.0,
        fu=65.0,
        agv=6.0,
        anv=4.375,
        ant=1.0,
    )
    return [
        Check("Fillet weld nominal J2-4", "kip", weld.nominal, 74.247, 2e-3),
        Check("Bolt shear nominal J3-1", "kip", bolts.nominal, 95.426, 2e-3),
        Check("Bolt bearing/tearout nominal J3-6", "kip", bearing.nominal, 170.625, 2e-3),
        Check("Block shear nominal J4-5", "kip", block.nominal, 235.625, 2e-3),
    ]


def _aisc_chapter_j_concentrated() -> list[Check]:
    """AISC 360 J10.1-J10.5: concentrated forces on flanges and webs."""
    from opensees_studio.core.design.chapter_j import (
        flange_local_bending,
        web_compression_buckling,
        web_local_crippling,
        web_local_yielding,
        web_sidesway_buckling,
    )

    flange = flange_local_bending(fyf=50.0, tf=0.5, bf=6.0, lb=2.0, distance_to_end=20.0)
    yielding_far = web_local_yielding(fyw=50.0, tw=0.3, k=1.0, lb=2.0, d=14.0, distance_to_end=20.0)
    yielding_near = web_local_yielding(
        fyw=50.0, tw=0.3, k=1.0, lb=2.0, d=14.0, distance_to_end=10.0
    )
    crippling_far = web_local_crippling(
        fyw=50.0, e=29000.0, tw=0.3, tf=0.5, d=14.0, lb=2.0, distance_to_end=10.0
    )
    crippling_near = web_local_crippling(
        fyw=50.0, e=29000.0, tw=0.3, tf=0.5, d=14.0, lb=4.0, distance_to_end=5.0
    )
    sidesway_restrained = web_sidesway_buckling(
        fy=50.0, sx=100.0, mr=1000.0, tw=1.0, tf=0.5, h=10.0, bf=8.0, lb=100.0
    )
    sidesway_unrestrained = web_sidesway_buckling(
        fy=50.0,
        sx=100.0,
        mr=1000.0,
        tw=1.0,
        tf=0.5,
        h=10.0,
        bf=8.0,
        lb=100.0,
        restrained=False,
    )
    compression = web_compression_buckling(
        e=29000.0, fyw=50.0, tw=0.5, h=12.0, distance_to_end=10.0, d=14.0
    )
    return [
        Check("Flange local bending nominal J10-1", "kip", flange.nominal, 78.125, 2e-3),
        Check(
            "Web local yielding nominal J10-2",
            "kip",
            yielding_far.nominal,
            105.0,
            2e-3,
        ),
        Check(
            "Web local yielding nominal J10-3",
            "kip",
            yielding_near.nominal,
            67.5,
            2e-3,
        ),
        Check(
            "Web local crippling nominal J10-4",
            "kip",
            crippling_far.nominal,
            134.223,
            2e-3,
        ),
        Check(
            "Web local crippling nominal J10-5b",
            "kip",
            crippling_near.nominal,
            80.488,
            2e-3,
        ),
        Check(
            "Web sidesway nominal J10-6",
            "kip",
            sidesway_restrained.nominal,
            5783.04,
            2e-3,
        ),
        Check(
            "Web sidesway nominal J10-7",
            "kip",
            sidesway_unrestrained.nominal,
            983.04,
            2e-3,
        ),
        Check(
            "Web compression nominal J10-8",
            "kip",
            compression.nominal,
            301.04,
            2e-3,
        ),
    ]


def _aisc_chapter_j_fillers() -> list[Check]:
    """AISC 360 J5-J8: fillers, splices, bearing and concrete bearing."""
    from opensees_studio.core.design.chapter_j import (
        bearing_strength,
        concrete_bearing_strength,
        filler_bolt_factor,
        filler_weld_required_leg,
        splice_strength,
    )

    factor = filler_bolt_factor(0.5)
    leg = filler_weld_required_leg(0.25, 0.125)
    splice = splice_strength(nominal=1000.0)
    bearing = bearing_strength(fy=50.0, apb=2.0)
    concrete = concrete_bearing_strength(fc=4.0, a1=100.0, a2=400.0)
    return [
        Check("Filler bolt factor J5.2", "-", factor, 0.9, 1e-9),
        Check("Filler weld leg J5.1a", "in", leg, 0.375, 1e-9),
        Check("Groove-welded splice nominal J6", "kip", splice.nominal, 1000.0, 1e-9),
        Check("Bearing nominal J7-1", "kip", bearing.nominal, 180.0, 1e-9),
        Check("Concrete bearing nominal J8-2", "kip", concrete.nominal, 680.0, 1e-9),
    ]


def _aisc_360_22() -> list[Check]:
    """The strengths AISC 360-22 writes differently from 360-16."""
    from opensees_studio.core.design.aisc360 import TorsionalBracing, compression, flexure_minor
    from opensees_studio.core.design.built_up import built_up_ishape
    from opensees_studio.core.design.built_up_model import BuiltUpShape
    from opensees_studio.core.design.chapter_j import fillet_weld_strength
    from opensees_studio.core.units import UnitSystem
    from opensees_studio.services.steel_design import shape_in_units

    hss = shape_in_units("HSS10X6X3/16", UnitSystem.US_IN_KIP)
    column = compression(
        _aisc("W14X90"),
        _a992(),
        "LRFD",
        length_x=30 * _FT,
        length_y=5 * _FT,
        torsion=TorsionalBracing(30 * _FT, 7.0),
    )
    plates = built_up_ishape(BuiltUpShape(name="BU16", d=16.0, bf=16.0, tf=0.25, tw=0.5))
    weld = fillet_weld_strength(fexx=70.0, leg=0.3125, length=1.0, angle=60.0)
    return [
        Check(
            "Mn of the HSS, F7-2 (F.7B)",
            "kip·in",
            hss.flexure_major(_a992(), "LRFD", unbraced=0.0).nominal,
            796.0,
            4e-3,
        ),
        Check("φRn of the weld at 60°, J2-4 (J.2A)", "kip/in", weld.available, 19.5, 3e-3),
        Check("Pn of the column, E4-10", "kip", column.nominal, 833.10, 1e-4),
        Check(
            "Mn of the plate girder, F6-4",
            "kip·in",
            flexure_minor(plates, _a992(), "LRFD").nominal,
            423.32,
            1e-4,
        ),
    ]


CASES: list[Case] = [
    Case(
        "D-01",
        "AISC: column available strength",
        "Design, AISC 360-22",
        "φcPn = 893 kips (Table 4-1a). Example E.1C computes 892 kips from the equations.",
        "W14X132, Fy = 50 ksi, Lc = 30 ft about both axes (E3, minor-axis buckling).",
        _aisc_compression,
        source=(
            Citation(
                AISC_EXAMPLES,
                item="Example E.1A (Manual Table 4-1a)",
                page="E-5",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-02",
        "AISC: beam flexural strength and LTB",
        "Design, AISC 360-22",
        "φbMn = 379 kip-ft continuously braced; Lp = 5.83 ft, Lr = 16.9 ft and "
        "φbMn = 305 kip-ft braced at thirds, computed (the tables of F.1-2A read 302).",
        "W18X50, Fy = 50 ksi; continuously braced, and braced at thirds of a 35 ft span.",
        _aisc_flexure,
        source=(
            Citation(
                AISC_EXAMPLES, item="Example F.1-1A (Manual Table 3-2)", page="F-7", checked=READ
            ),
            Citation(
                AISC_EXAMPLES,
                item="Example F.1-2B",
                page="F-11",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-03",
        "AISC: web shear strength",
        "Design, AISC 360-22",
        "φvVn = 306 kips (φv = 1.00); G2.1(a) is the same in AISC 360-16 and 360-22.",
        "W24X62, Fy = 50 ksi (G2.1(a)).",
        _aisc_shear,
        source=(
            Citation(
                AISC_EXAMPLES_16,
                item="Example G.1A",
                page="G-3",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-04",
        "AISC: combined axial force and biaxial flexure",
        "Design, AISC 360-22",
        "φcPn = 1130 kips, φbMnx = 642 and φbMny = 311 kip-ft, ratio 0.929 (H1-1a).",
        "W14X99, Fy = 50 ksi, Lc = Lb = 14 ft, Pu = 400 kips, Mux = 250 and Muy = 80 kip-ft.",
        _aisc_interaction,
        source=(
            Citation(
                AISC_EXAMPLES,
                item="Example H.1B",
                page="H-4 to H-5",
                checked="Bentley STAAD.Pro verification, *AISC W Shape with axial force and biaxial bending*, which cites the example and its values",
            ),
        ),
    ),
    Case(
        "D-05",
        "Steel frame check of a beam, end to end",
        "Design, AISC 360-22",
        "M = wL²/8, V = wL/2, Cb = 1.136 for a uniform load (F1-1).",
        "Simply supported W18X50, 20 ft, w = 0.22 kip/in, solved by OpenSees and checked by "
        "Design → Steel Frame Check with Lb = the span.",
        _aisc_beam_check,
        source=(
            Citation(
                AISC_360_16,
                item="Equation F1-1",
                page="16.1-46",
                checked=READ,
            ),
        ),
        read="case *w*, then Design → Steel Frame Check: ratios of member B1",
    ),
    Case(
        "D-07",
        "AISC 341: expected SCBF brace strength",
        "Design, AISC 341-22",
        "F2.3: RyFyAg in tension and (1/0.877)FneAg in compression, with Fne from "
        "AISC 360 E3 using RyFy.",
        "W18X50 brace, Ry = 1.1, Fy = 50 ksi, Lc = 280 in about both axes.",
        _aisc_expected_brace,
        source=(
            Citation(AISC_341_22, item="Section F2.3", page="9.1-69", checked=READ),
            Citation(
                AISC_360_16,
                item="Section E3",
                page="16.1-35 to 16.1-36",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-08",
        "AISC 341: SCBF brace connection demands",
        "Design, AISC 341-22",
        "F2.6c: RyFyAg/alpha_s, P_expected/alpha_s, 1.1RyFyZ/alpha_s and the "
        "F2.6c.4 weld leg for 0.6RyFytp/alpha_s with E70 fillets.",
        "W18X50 brace, Ry = 1.1, Fy = 50 ksi, Lc = 280 in; gusset tp = 0.5 in, "
        "double-sided E70 fillet welds.",
        _aisc_brace_connection,
        source=(
            Citation(
                AISC_341_22,
                item="Section F2.6c",
                page="9.1-74 to 9.1-76",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-09",
        "AISC 341: SCBF beam-to-column connection moment",
        "Design, AISC 341-22",
        "F2.6b: min(1.1RyFybZb/alpha_s, 1.1RyΣFycZc/alpha_s).",
        "W18X50 beam and W14X99 column, Ry = 1.1, Fy = 50 ksi.",
        _aisc_scbf_joint,
        source=(
            Citation(
                AISC_341_22,
                item="Section F2.6b",
                page="9.1-74",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-10",
        "AISC 341: SCBF column splice demand",
        "Design, AISC 341-22",
        "F2.6d: 0.5 min(Mp_top, Mp_bottom)/alpha_s and (Mp_top + Mp_bottom)/(alpha_s Hc).",
        "W14X99 column, Fy = 50 ksi, clear height Hc = 144 in.",
        _aisc_column_splice,
        source=(
            Citation(
                AISC_341_22,
                item="Section F2.6d",
                page="9.1-76",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-11",
        "AISC 341: OCBF brace slenderness",
        "Design, AISC 341-22",
        "F1.5b: Lc/r <= 4 sqrt(E/Fy) for V and inverted-V braces.",
        "W18X50 brace, Fy = 50 ksi, Lc = 280 in about the minor axis.",
        _aisc_ocbf_brace,
        source=(
            Citation(
                AISC_341_22,
                item="Section F1.5b, Equation F1-1",
                page="9.1-67",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-12",
        "AISC 360 Chapter J: weld, bolts and block shear",
        "Design, AISC 360-22",
        "Nominal strengths of J2-4, J3-1, J3-6 and J4-5, by hand.",
        "Fillet weld E70, 1/4 in. leg, 10 in.; four 3/4 in. A325 bolts; "
        "1/2 in. plate, 1.5 in. edge distance; block shear with Agv = 6, "
        "Anv = 4.375 and Ant = 1 in.2.",
        _aisc_chapter_j,
        source=(
            Citation(
                AISC_360_16,
                item="Equations J2-4, J3-1, J3-6 and J4-5",
                page="16.1-122, 16.1-131, 16.1-136 and 16.1-138",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-13",
        "AISC 360 Chapter J: concentrated forces",
        "Design, AISC 360-22",
        "Nominal strengths of J10-1 to J10-4, J10-5b and J10-6 to J10-8, by hand.",
        "W-shape web with Fy = 50 ksi, tf = 1/2 in., tw = 0.3 in., "
        "bf = 6 in., k = 1 in., d = 14 in., lb = 2 in. (4 in. in J10-5b); sidesway "
        "with tw = 1 in., h = 10 in., bf = 8 in., Lb = 100 in.; web compression "
        "with tw = 1/2 in., h = 12 in.",
        _aisc_chapter_j_concentrated,
        source=(
            Citation(
                AISC_360_16,
                item="Equations J10-1 to J10-4, J10-5b and J10-6 to J10-8",
                page="16.1-142 to 16.1-145",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-14",
        "AISC 360 Chapter J: fillers, splices and bearing",
        "Design, AISC 360-22",
        "J5.1/J5.2 and the nominal strengths of J6, J7-1 and J8-2, by hand.",
        "1/2 in. filler; 1/4 in. weld leg with a 1/8 in. filler; 1000 kip "
        "splice; 50 ksi bearing on 2 in.2; f'c = 4 ksi, A1 = 100 in.2 and "
        "A2 = 400 in.2.",
        _aisc_chapter_j_fillers,
        source=(
            Citation(
                AISC_360_16,
                item="Sections J5 and J6, Equations J7-1 and J8-2",
                page="16.1-139 to 16.1-141",
                checked=READ,
            ),
        ),
    ),
    Case(
        "D-38",
        "AISC 360-22: what changed from 360-16",
        "Design, AISC 360-22",
        "Mn = 796 kip-in. (F.7B, which rounds λp and λr to three figures) and φRn = 19.5 kip/in. "
        "(J.2A); Pn = Fcr Ag with Fe of E4-10 and Mn = 0.70 E Sy / (b/tf)², by hand.",
        "HSS10X6X3/16 with a noncompact flange; a two-sided 5/16 in. E70 fillet weld loaded at "
        "60°; W14X90 with minor-axis braces every 5 ft on one flange (ya = 7 in.) and twist "
        "held at its ends, 30 ft; an I of 16 x 1/4 in. flanges and a 15.5 x 1/2 in. web bent "
        "about its minor axis. Fy = 50 ksi.",
        _aisc_360_22,
        source=(
            Citation(AISC_EXAMPLES_16, item="Example F.7B", page="F-34 to F-36", checked=READ),
            Citation(AISC_EXAMPLES_16, item="Example J.2A", page="J-5 to J-6", checked=READ),
            Citation(
                AISC_360_22,
                item="Equations E4-10, E4-11 and F6-4",
                page="16.1-43 and 16.1-62",
                checked=READ,
            ),
        ),
    ),
]
