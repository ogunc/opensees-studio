"""Concrete walls of shells designed by their pier label: ACI 318-19 Chapters 11 and 18.

Both walls are statically determinate, so what the shells give at each storey can be
compared with statics and with a published example whatever the mesh.
"""

from __future__ import annotations

import math
from typing import Any

from opensees_studio.services.verification.base import Case, Check, run_case
from opensees_studio.services.verification.sources import (
    ACI_318_19,
    ACI_318_25,
    READ,
    SEAOC_V3,
    Citation,
)

FT = 12.0


def shell_wall(
    *,
    name: str,
    units: Any,
    length: float,
    thickness: float,
    heights: tuple[float, ...],
    e: float,
    columns: int,
    rows: int,
    loads: dict[str, tuple[tuple[float, float], ...]],
    label: str = "P1",
) -> Any:
    """A cantilever wall in the X-Z plane of ``columns`` x ``rows`` shells per storey.

    ``loads`` holds, per static case, the horizontal and the vertical (downwards)
    force at the top of each storey, spread along the wall.
    """
    from opensees_studio.core import (
        ElasticMembranePlateSection,
        LinearTimeSeries,
        NodalLoad,
        Node,
        PlainLoadPattern,
        Project,
        ProjectMeta,
        ShellMITC4Element,
        StaticCase,
        Storey,
    )

    levels = [0.0]
    for height in heights:
        levels += [levels[-1] + height * (r + 1) / rows for r in range(rows)]
    across = columns + 1
    nodes = [
        Node(
            id=row * across + k + 1,
            coords=(round(length * k / columns, 9), 0.0, round(z, 9)),
            restraint=(True,) * 6 if row == 0 else (False, True, False, True, False, True),
        )
        for row, z in enumerate(levels)
        for k in range(across)
    ]
    elements: list[Any] = [
        ShellMITC4Element(
            id=row * columns + k + 1,
            nodes=(
                row * across + k + 1,
                row * across + k + 2,
                (row + 1) * across + k + 2,
                (row + 1) * across + k + 1,
            ),
            section_id=1,
            pier=label,
        )
        for row in range(len(levels) - 1)
        for k in range(columns)
    ]
    patterns: list[Any] = []
    for number, (case, forces) in enumerate(loads.items(), start=1):
        nodal = []
        for storey, (horizontal, down) in enumerate(forces, start=1):
            for k in range(across):
                share = (0.5 if k in (0, columns) else 1.0) / columns
                nodal.append(
                    NodalLoad(
                        node_id=storey * rows * across + k + 1,
                        forces=(horizontal * share, 0.0, -down * share, 0.0, 0.0, 0.0),
                    )
                )
        patterns.append(PlainLoadPattern(id=number, name=case, time_series_id=1, nodal_loads=nodal))
    return Project(
        meta=ProjectMeta(name=name, units=units),
        ndm=3,
        ndf=6,
        nodes=nodes,
        sections=[ElasticMembranePlateSection(id=1, name="Wall", E=e, nu=0.2, h=thickness)],
        elements=elements,
        storeys=[
            Storey(id=k, name=f"Story{k}", elevation=round(sum(heights[:k]), 9))
            for k in range(1, len(heights) + 1)
        ],
        time_series=[LinearTimeSeries(id=1, name="Linear")],
        load_patterns=patterns,
        analyses=[StaticCase(id=k, name=case, pattern_ids=[k]) for k, case in enumerate(loads, 1)],
    )


def _designed(project: Any, terms: dict[str, tuple[tuple[int, float], ...]], pier: Any) -> Any:
    """``project`` with its combinations and the one wall of its design settings."""
    from opensees_studio.core.combinations import CombinationTerm, LoadCombination
    from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings

    project.combinations = [
        LoadCombination(
            id=k,
            name=name,
            terms=[CombinationTerm(ref_id=case, factor=factor) for case, factor in parts],
        )
        for k, (name, parts) in enumerate(terms.items(), start=1)
    ]
    project.design = DesignSettings(concrete=ConcreteDesign(code="ACI 318-19", walls=[pier]))
    return project


def _checked(project: Any) -> Any:
    from opensees_studio.services.concrete_walls import concrete_wall_check

    results = {case.id: run_case(project, case) for case in project.analyses}
    return concrete_wall_check(project, results, project.design).walls[0]


def special_wall_project() -> Any:
    """SEAOC 2012 IBC SSDM Vol. 3, Design Example 1, with the wall of shells."""
    from opensees_studio.core.design.wall_model import BarLine, WallPier, WallSection
    from opensees_studio.core.units import UnitSystem

    def steps(cumulative: tuple[float, ...]) -> list[float]:
        return [a - b for a, b in zip(cumulative, (*cumulative[1:], 0.0), strict=True)]

    # Table 1-1, level 2 to the roof: PD, PL and VE, kips, cumulative.
    dead = steps((1540.0, 1310.0, 1130.0, 945.0, 758.0, 573.0, 388.0, 193.0))
    live = steps((290.0, 253.0, 217.0, 181.0, 144.0, 108.0, 72.0, 37.0))
    shear = steps((1420.0, 1220.0, 987.0, 785.0, 595.0, 414.0, 244.0, 84.0))
    project = shell_wall(
        name="Special wall of shells, SEAOC 2012 Vol. 3 Example 1",
        units=UnitSystem.US_IN_KIP,
        length=366.0,
        thickness=20.0,
        heights=(17.9 * FT, *(11.07 * FT,) * 7),
        e=4030.0,
        columns=6,
        rows=2,
        loads={
            "DEAD": tuple((0.0, p) for p in dead),
            "LIVE": tuple((0.0, p) for p in live),
            "EQ X": tuple((v, 0.0) for v in shear),
        },
    )
    section = WallSection(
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
        tie="#4",
        tie_spacing=6.0,
        tie_legs_long=7,
        tie_legs_thick=3,
    )
    combinations = {
        "1.41D + 0.5L + E": ((1, 1.41), (2, 0.5), (3, 1.0)),
        "1.41D + 0.5L - E": ((1, 1.41), (2, 0.5), (3, -1.0)),
        "0.686D + E": ((1, 0.686), (3, 1.0)),
        "0.686D - E": ((1, 0.686), (3, -1.0)),
    }
    return _designed(
        project,
        combinations,
        WallPier(name="P1", pier_label="P1", section=section, fc=5.0, fy=60.0, delta_u=7.75),
    )


def _special_wall_of_shells() -> list[Check]:
    wall = _checked(special_wall_project())
    base = wall.members[0]
    return [
        Check("Pu at the base, 0.686 PD", "kip", base.pu, 1060.0, 5e-3),
        Check("Mu at the base", "kip·ft", abs(base.mu) / FT, 73_000.0, 1e-2),
        Check("Vu at the base", "kip", abs(base.vu), 1420.0, 1e-3),
        Check("φMn at the base", "kip·ft", base.phi_mn / FT, 77_900.0, 1.5e-2),
        Check("ωv, eight storeys", "-", wall.omega_dyn, 1.57, 5e-3),
        Check("Web steel ratio ρl", "-", base.rho_l, 0.0088, 5e-3),
    ]


#: The ordinary wall: 4.0 x 0.20 m, two storeys of 3.5 m, one combination.
O_LENGTH, O_THICKNESS, O_HEIGHT = 4.0, 0.20, 3.5
O_FC, O_FY = 28e6, 420e6
O_SHEAR, O_LOAD = 700e3, 900e3
"""The horizontal and the vertical force at each floor, factored."""


def ordinary_wall_project() -> Any:
    from opensees_studio.core.design.wall_model import WallPier, WallSection
    from opensees_studio.core.units import UnitSystem

    project = shell_wall(
        name="Ordinary wall of shells",
        units=UnitSystem.SI_M_N,
        length=O_LENGTH,
        thickness=O_THICKNESS,
        heights=(O_HEIGHT, O_HEIGHT),
        e=24.87e9,
        columns=8,
        rows=4,
        loads={"WIND X": ((O_SHEAR, 0.0),) * 2, "DEAD": ((0.0, O_LOAD),) * 2},
    )
    section = WallSection(
        length=O_LENGTH,
        thickness=O_THICKNESS,
        cover=0.04,
        web_bar="φ16",
        web_spacing=0.2,
        horizontal_bar="φ12",
        horizontal_spacing=0.2,
    )
    return _designed(
        project,
        {"D + W": ((1, 1.0), (2, 1.0))},
        WallPier(
            name="P1",
            pier_label="P1",
            category="ordinary",
            section=section,
            fc=O_FC,
            fy=O_FY,
        ),
    )


def _ordinary_wall() -> list[Check]:
    wall = _checked(ordinary_wall_project())
    base = wall.members[0]
    ratios = {c.name: c.ratio for c in wall.checks}
    acv = O_LENGTH * O_THICKNESS
    root = math.sqrt(28.0) * 1e6
    hw_lw = 2.0 * O_HEIGHT / O_LENGTH  # 1.75: αc halfway between 0.25 and 0.17
    alpha = 0.21
    rho_t = 2.0 * math.pi * 0.012**2 / 4.0 / (O_THICKNESS * 0.2)
    vu, pu = 2.0 * O_SHEAR, 2.0 * O_LOAD
    phi_vn = 0.75 * (alpha * root + rho_t * O_FY) * acv
    required = (vu / (0.75 * acv) - alpha * root) / O_FY
    phi_pn = 0.65 * 0.55 * O_FC * acv * (1.0 - (O_HEIGHT / (32.0 * O_THICKNESS)) ** 2)
    slope = 0.0025 + 0.5 * (2.5 - hw_lw) * (rho_t - 0.0025)
    # Bars of 16 mm at 0.2 m from 0.04 to 3.96 m: 21 per curtain, 0.196 m apart.
    rho_l = 2.0 * math.pi * 0.016**2 / 4.0 / (O_THICKNESS * 3.92 / 20.0)
    return [
        Check("Pu at the base", "N", base.pu, pu, 1e-6),
        Check("Mu at the base", "N·m", abs(base.mu), O_SHEAR * 3.0 * O_HEIGHT, 1e-6),
        Check("Vu at the base", "N", abs(base.vu), vu, 1e-6),
        Check("φVn", "N", base.phi_vn, phi_vn, 1e-6),
        Check("ρt the shear needs", "-", base.rho_t_required, required, 1e-6),
        Check(
            "ρl,min / ρl",
            "-",
            ratios["Vertical steel ρl, Story1"],
            max(min(slope, required), 0.0025) / rho_l,
            1e-6,
        ),
        Check(
            "Pu / φPn, out of plane",
            "-",
            ratios["Axial force, out of plane, Story1"],
            pu / phi_pn,
            1e-6,
        ),
        Check(
            "Horizontal bar spacing / its limit",
            "-",
            ratios["Horizontal bar spacing, Story1"],
            0.2 / 0.45,
            1e-6,
        ),
    ]


#: The T wall: web 4.0 m to the middle of a flange 3.0 m wide, both 0.25 m thick,
#: two storeys of 3.5 m. Forces at the top, factored: along the web, across it, down.
T_WEB, T_FLANGE, T_THICKNESS = 4.0, 3.0, 0.25
T_ALONG, T_ACROSS, T_DOWN = 300e3, 60e3, 1200e3
T_COVER = 0.05


def t_wall_project(sign: float = 1.0) -> Any:
    """A T wall of shells pushed along its web, towards the flange when ``sign`` is 1."""
    from opensees_studio.core import (
        ElasticMembranePlateSection,
        LinearTimeSeries,
        NodalLoad,
        Node,
        PlainLoadPattern,
        Project,
        ProjectMeta,
        ShellMITC4Element,
        StaticCase,
        Storey,
    )
    from opensees_studio.core.design.wall_model import BarLine, WallPier, WallSection
    from opensees_studio.core.units import UnitSystem

    plan = [(0.5 * k, 0.0) for k in range(9)]
    plan += [(T_WEB, -0.5 * k) for k in (3, 2, 1)] + [(T_WEB, 0.5 * k) for k in (1, 2, 3)]
    legs = [(k, k + 1) for k in range(8)] + [(9, 10), (10, 11), (11, 8), (8, 12), (12, 13)]
    legs.append((13, 14))
    rows, step = 14, 0.5
    nodes = [
        Node(
            id=row * len(plan) + k + 1,
            coords=(x, y, row * step),
            restraint=(True,) * 6 if row == 0 else (False,) * 6,
        )
        for row in range(rows + 1)
        for k, (x, y) in enumerate(plan)
    ]
    elements: list[Any] = []
    for row in range(rows):
        low, high = row * len(plan) + 1, (row + 1) * len(plan) + 1
        for a, b in legs:
            elements.append(
                ShellMITC4Element(
                    id=len(elements) + 1,
                    nodes=(low + a, low + b, high + b, high + a),
                    section_id=1,
                    pier="T1",
                )
            )
    top = rows * len(plan) + 1
    loads = [
        NodalLoad(
            node_id=top + k,
            forces=(
                sign * T_ALONG / len(plan),
                T_ACROSS / len(plan),
                -T_DOWN / len(plan),
                0.0,
                0.0,
                0.0,
            ),
        )
        for k in range(len(plan))
    ]
    patterns: list[Any] = [
        PlainLoadPattern(id=1, name="WIND X", time_series_id=1, nodal_loads=loads)
    ]
    project = Project(
        meta=ProjectMeta(name="T wall of shells", units=UnitSystem.SI_M_N),
        ndm=3,
        ndf=6,
        nodes=nodes,
        sections=[ElasticMembranePlateSection(id=1, name="Wall", E=24.87e9, nu=0.2, h=T_THICKNESS)],
        elements=elements,
        storeys=[Storey(id=k, name=f"Story{k}", elevation=3.5 * k) for k in (1, 2)],
        time_series=[LinearTimeSeries(id=1, name="Linear")],
        load_patterns=patterns,
        analyses=[StaticCase(id=1, name="WIND X", pattern_ids=[1])],
    )
    section = WallSection(
        length=T_WEB,
        thickness=T_THICKNESS,
        cover=T_COVER,
        boundary_bar="φ25",
        boundary_lines=[BarLine(distance=T_COVER), BarLine(distance=0.2)],
        web_bar="φ12",
        web_spacing=0.25,
        horizontal_bar="φ12",
        horizontal_spacing=0.25,
    )
    pier = WallPier(
        name="T1", pier_label="T1", category="ordinary", section=section, fc=28e6, fy=420e6
    )
    return _designed(project, {"W": ((1, 1.0),)}, pier)


def _t_wall_by_hand(pu: float, *, flange_compressed: bool) -> float:
    """φMn along the web about the centroid of the T: exact rectangles and a list of bars."""
    fc, fy, es, t = 28e6, 420e6, 200e9, T_THICKNESS
    length = T_WEB + t / 2.0  # to the outer face of the flange
    phi_bar = {d: math.pi * d**2 / 4.0 for d in (0.025, 0.012)}
    web, out = length * t, (T_FLANGE - t) * t
    centroid = (web * length / 2.0 + out * T_WEB) / (web + out)
    bars = [(x, 2 * phi_bar[0.025]) for x in (0.05, 0.2, length - 0.2, length - 0.05)]
    gap = length - 0.4
    count = math.ceil(gap / 0.25 - 1e-9)
    bars += [(0.2 + gap * k / count, 2 * phi_bar[0.012]) for k in range(1, count)]
    each_side = (T_FLANGE - t) / 2.0
    per_side = math.ceil(each_side / 0.25 - 1e-9)
    bars += [(T_WEB + s * (t / 2.0 - T_COVER), 2 * per_side * phi_bar[0.012]) for s in (-1, 1)]
    top = length if flange_compressed else 0.0

    def forces(c: float) -> tuple[float, float, float]:
        a = 0.85 * c
        blocks = [(0.0, a, t)]
        if flange_compressed:
            blocks.append((0.0, min(a, t), T_FLANGE - t))
        elif a > length - t:
            blocks.append((length - t, a, T_FLANGE - t))
        axial = moment = 0.0
        for near, far, width in blocks:
            force = 0.85 * fc * (far - near) * width
            axial += force
            moment += force * (abs(top - centroid) - (near + far) / 2.0)
        least = 1.0
        for x, area in bars:
            depth = abs(top - x)
            strain = 0.003 * (c - depth) / c
            least = min(least, strain)
            stress = max(-fy, min(fy, strain * es)) - (0.85 * fc if depth <= a else 0.0)
            axial += stress * area
            moment += stress * area * (abs(top - centroid) - depth)
        phi = min(0.90, max(0.65, 0.65 + 0.25 * (-least - fy / es) / 0.003))
        return phi * axial, phi * moment, phi

    low, high = 1e-3, length
    for _ in range(80):
        middle = 0.5 * (low + high)
        low, high = (middle, high) if forces(middle)[0] < pu else (low, middle)
    return forces(low)[1]


def _t_wall() -> list[Check]:
    from opensees_studio.core.design.aci318 import design_moment_capacity
    from opensees_studio.core.units import UnitSystem
    from opensees_studio.services.concrete_design import load_set_demands
    from opensees_studio.services.wall_members import ShellForces, wall_members

    project = t_wall_project()
    results = {case.id: run_case(project, case) for case in project.analyses}
    demands = load_set_demands(project, results, project.design)
    members, _notes = wall_members(
        project,
        project.design.concrete.walls[0],
        demands,
        ShellForces(project, results),
        fy=420e6,
        es=200e9,
        units=UnitSystem.SI_M_N,
        mpa=1e6,
    )
    base = members[0]
    at = base.read(demands.alternatives[0][1])[0]
    t, height = T_THICKNESS, 7.0
    length = T_WEB + t / 2.0
    web, out = length * t, (T_FLANGE - t) * t
    centroid = (web * length / 2.0 + out * T_WEB) / (web + out)
    # The loads act at the mean of the joints of the top.
    x_load = (sum(0.5 * k for k in range(9)) + 6 * T_WEB) / 15.0
    moment = T_ALONG * height + T_DOWN * (x_load - centroid)
    area = base.section.gross_area
    pushed = design_moment_capacity(base.curve, T_DOWN, base.section, 1.0)[0]
    pulled = design_moment_capacity(base.curve, T_DOWN, base.section, -1.0)[0]
    return [
        Check("Area of the T", "m2", area, web + out, 1e-9),
        Check("Mu along the web, about the centroid", "N·m", -at.mu, moment, 1e-6),
        Check("Mu across the web", "N·m", abs(at.out_of_plane), T_ACROSS * height, 1e-6),
        Check(
            "φMn, flange in compression",
            "N·m",
            pushed,
            _t_wall_by_hand(T_DOWN, flange_compressed=True),
            1e-2,
        ),
        Check(
            "φMn, flange in tension",
            "N·m",
            pulled,
            _t_wall_by_hand(T_DOWN, flange_compressed=False),
            1e-2,
        ),
    ]


def tall_wall_25_project() -> Any:
    """The wall of :func:`special_wall_project` designed to ACI 318-25."""
    project = special_wall_project()
    project.design.concrete.code = "ACI 318-25"
    return project


def t_wall_25_project() -> Any:
    """The T wall, special and to ACI 318-25: the same forces once as permanent load and
    once as earthquake, so that only half of the shear is amplified."""
    from opensees_studio.core import StaticCase

    project = t_wall_project()
    (pattern,) = project.load_patterns
    project.load_patterns = [
        pattern.model_copy(update={"id": k, "name": name}) for k, name in ((1, "DEAD"), (2, "EQ X"))
    ]
    project.analyses = [
        StaticCase(id=k, name=name, pattern_ids=[k]) for k, name in ((1, "DEAD"), (2, "EQ X"))
    ]
    pier = project.design.concrete.walls[0]
    section = pier.section.model_copy(update={"horizontal_bar": "φ16", "horizontal_spacing": 0.15})
    pier = pier.model_copy(update={"category": "special", "section": section})
    project = _designed(project, {"D + E": ((1, 1.0), (2, 1.0))}, pier)
    project.design.concrete.code = "ACI 318-25"
    return project


def _shear_to_318_25() -> list[Check]:
    tall = _checked(tall_wall_25_project())
    flanged = _checked(t_wall_25_project())
    # The tall wall: hwcs / lw = 3.1, 95.39 ft high; all its shear is the earthquake's.
    dynamic = 0.8 + 0.09 * (17.9 + 7 * 11.07) ** (1.0 / 3.0)
    # The T: hwcs / lw = 7 / 4.125; the flange in compression is effective in full.
    length = T_WEB + T_THICKNESS / 2.0
    acv = length * T_THICKNESS
    overstrength = 1.0 + 0.5 * (7.0 / length - 1.0)
    alpha_sh = min(0.7 * (1.0 + T_FLANGE * T_THICKNESS / acv) ** 2, 1.2)
    limit = 0.75 * alpha_sh * 0.66 * math.sqrt(28.0) * 1e6 * acv
    base = flanged.members[0]
    return [
        Check("Tall wall: Ωv", "-", tall.omega_v, 1.5, 1e-9),
        Check("Tall wall: ωv", "-", tall.omega_dyn, dynamic, 1e-6),
        Check("Tall wall: Ve", "kip", tall.members[0].ve, 1.5 * dynamic * 1420.0, 1e-3),
        Check("T wall: Ωv", "-", flanged.omega_v, overstrength, 1e-6),
        Check("T wall: Vu", "N", abs(base.vu), 2.0 * T_ALONG, 1e-6),
        Check("T wall: Ve", "N", base.ve, (1.0 + overstrength) * T_ALONG, 1e-6),
        Check("T wall: φVn at its limit", "N", base.phi_vn, limit, 1e-6),
    ]


CASES: list[Case] = [
    Case(
        "D-39",
        "Special wall of shells, by its pier label",
        "Design, ACI 318-19",
        "The forces at the base, φMn, ωv and the web steel ratio printed in the example.",
        "The wall of D-19, 366 x 20 in. and eight storeys, modelled with 96 shells under one "
        "pier label, with the storey loads of Table 1-1.",
        _special_wall_of_shells,
        source=(Citation(SEAOC_V3, item="Design Example 1", page="4, 6, 10 and 19", checked=READ),),
        read="Design → Concrete Walls, tab Check: wall P1, member Story1",
    ),
    Case(
        "D-40",
        "Ordinary wall of shells",
        "Design, ACI 318-19",
        "Statics for the forces at the base; Vn = (αc √f'c + ρt fyt) Acv with αc = 0.21 for "
        "hw/lw = 1.75; Eq. (11.6.2) and Eq. (11.5.3.1) by hand.",
        "Cantilever of 4.0 x 0.20 m and two storeys of 3.5 m, 700 kN sideways and 900 kN down "
        "at each floor, f'c = 28 MPa, fy = 420 MPa; two curtains of φ16 and φ12 at 0.20 m.",
        _ordinary_wall,
        source=(
            Citation(
                ACI_318_19,
                item="Sections 11.5.3, 11.5.4, 11.6 and 11.7",
                page="174 to 176 of the Spanish edition",
                checked=READ,
            ),
        ),
        read="Design → Concrete Walls, tab Check: wall P1, member Story1",
    ),
    Case(
        "D-41",
        "T wall of shells",
        "Design, ACI 318-19",
        "Statics about the centroid of the T, and φMn for both senses by strain compatibility "
        "with exact rectangles and a list of bars.",
        "Web of 4.0 m to the middle of a flange 3.0 m wide, 0.25 m thick, 7 m high; 300 kN along "
        "the web, 60 kN across it and 1200 kN down at the top. Four φ25 at each end of the web, "
        "φ12 at 0.25 m in two curtains in the rest.",
        _t_wall,
        source=(
            Citation(
                ACI_318_19,
                item="Sections 18.10.5.2, 21.2.2 and 22.2",
                page="334, 405 to 406 and 412 to 415 of the Spanish edition",
                checked=READ,
            ),
        ),
        read="Design → Concrete Walls, tab Check: wall T1, member Story1",
    ),
    Case(
        "D-50",
        "Shear of special walls to ACI 318-25",
        "Design, ACI 318-25",
        "Table 18.10.3.3.3 and Eq. (18.10.4.4) by hand: Ωv = 1.5 and ωv = 0.8 + 0.09 hn^(1/3) "
        "(hn in feet) for the tall wall; for the T, Ωv between 1.0 and 1.5 on the earthquake's "
        "half of the shear, and the limit of Vn times αsh = 1.2.",
        "The wall of D-39, and the T of D-41 as a special wall with φ16 at 0.15 m horizontally "
        "and its forces twice, as permanent load and as earthquake.",
        _shear_to_318_25,
        source=(
            Citation(
                ACI_318_25,
                item="Sections 18.10.3.3, 18.10.4 and 21.2.4.1",
                page="352, 354 and 435",
                checked=READ,
            ),
        ),
        read="Design → Concrete Walls, tab Check: walls P1 and T1, member Story1",
        models=("tall wall", "T wall"),
    ),
]
