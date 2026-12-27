"""RNC-07 Anexo D, Examples III and IV: the four-storey concrete building of Managua.

Run from the repository root:

    python examples/rnc07_ejemplo_iii.py

Produces ``examples/rnc07_ejemplo_iii.osmodel``: the worked example of the
Nicaraguan building code RNC-07 (Anexo D, pp. 139-156), a four-storey flat
building in Managua, rebuilt so its numbers can be compared with the code's.

Plan (every floor), two bays of 6 m along X (axes A-C) and two of 5 m along Y
(axes 1-3), storeys 2.70 m (10.8 m in all)::

    y
    10 C-1 ── T-2 ── C-1 ── T-2 ── C-1   3     C-1 columns 55 x 55 cm
       T-1           T-1           T-1         T-1 beams 30 x 60 cm, along Y
     5 C-1 ── T-2 ──  ●  ── T-2 ── C-1   2     T-2 beams 25 x 60 cm, along X
       T-1           T-1           T-1         ● retained node of the floor
     0 C-1 ── T-2 ── C-1 ── T-2 ── C-1   1       diaphragm (centre of mass)
       A      6      B      12     C  x

What the code's example gives and where it is here:

- **Weights** (Tablas 1D and 2D): 131.57 t per floor and 101.95 t on the roof,
  the roof weight the force table uses (Tabla 2D adds up to 96.67 t). The
  0.40 m waffle slab is not modelled: each floor is a rigid diaphragm whose
  retained node, at the centre of the 12 x 10 m plan, carries the weight of the
  floor as a typed mass with its polar inertia. The members carry no mass.
  The model is in N and kg and shows tonf, as the code does (Options → Set Display Units).
- **Static method** (Art. 32, Ec. 11): zone C, soil II (S = 1.5, Tabla 2),
  Group B, Q = 2 (Art. 21), Ω = 2, regular. ``EQ X`` and ``EQ Y`` are the
  forces with c = S a0 (the floor of Ec. 3 governs); ``EQ X T ±e`` and ``EQ Y T
  ±e`` the forces reduced with the period (Art. 32 b, Ec. 13, T = 0.39 s and
  0.34 s of the example's Tabla 3D, both on the plateau), with the accidental
  eccentricity of 0.1 b (Ec. 15) to each side: ±1.0 m for X, ±1.2 m for Y.
- **Modal spectral method** (Example IV, Art. 33): ``Modal`` (12 modes) and
  ``RS X`` / ``RS Y``, SRSS as the example combines them, on the reduced
  design spectrum of Art. 33 (``RNC-07 reduced``, a / (Ω Q')).

a0 is 0.31 g, the value the example states (p. 143). The example computes c
with 0.30 (c = 0.45) but the period-reduced forces with 0.31 (a / (Ω Q') =
0.314); with 0.31 throughout, c is 0.465 and the static forces here are 3.3 %
above the example's table. The period-reduced forces, the eccentricities and
the 0.8 a W0 / (Ω Q') = 124.7 t of Art. 33 a match it.

The example gives neither f'c nor E. The frame uses f'c = 280 kg/cm² and
fy = 4200 kg/cm², E = 4700 √f'c (MPa) of the Concrete Section Wizard and the
gross sections, so its periods and displacements are close to the example's,
not equal to them. ``tests/integration/test_rnc07_ejemplo_iii.py`` compares
both.

**Concrete design.** Each member is a section of the Concrete Section Wizard
with its bars (``REINFORCEMENT``): the analysis runs on its elastic twin, and
Design → Concrete Frame Check (ACI 318-19) reads the bars of the fibre section.
The frame carries the dead load (the example's dead weight over the plan, so
the members weigh nothing of their own) and the maximum live loads the example
states (p. 141, Tabla 1: 200 kg/m² on the floors and 200 kg/m² on the roof
slab, a terrace) as two-way floor panels, the wind of Managua (Título IV: zone
1, VR = 30 m/s, urban terrain R3, flat topography T3, closed building) as
``WIND ±X`` and ``WIND ±Y``, and the project has the RNC-07 combinations of
the period cases (``EQ X T ±e``, ``EQ Y T ±e``) with the 100 % + 30 % rule and
of the wind (1.6 Pz), and the elastic combinations (Art. 15 b, ``ASD:``) the
soil of the footings is checked with.

**Footings.** The example gives no soil: the model assumes a gross allowable
bearing qa = 2 kg/cm² and the underside of the footings at Df = 1.5 m below
the column base. Each column stands on an isolated footing (Design →
Footings), saved as a starting 1.5 x 1.5 x 0.5 m that Size makes the smallest
passing one, keeping Df (the column goes down to it as a 55 x 55 pedestal with
fill around it); the soil takes the ``ASD:`` combinations and the concrete the
ultimate ones. With the column bars designed, their development in the footing
is checked too (in compression here). The bars are chosen so every member passes;
``tests/integration/test_ejemplo_iii_concrete_design.py`` checks it.
"""

from __future__ import annotations

from pathlib import Path

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import (
    CoordinateGridSystem,
    ElasticBeamColumn,
    GridLine,
    GridSystem,
    LinearTimeSeries,
    ModalCase,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    ResponseSpectrumCase,
    RigidDiaphragm,
    StaticCase,
    UnitSystem,
    make_grid_lines,
)
from opensees_studio.core.code_combinations import EARTHQUAKE_DIRECTIONS, generate_for_code
from opensees_studio.core.combinations import CombinationTerm, LoadCombination
from opensees_studio.core.design.footing import FootingDesign
from opensees_studio.core.design.settings import ConcreteDesign, DesignLoadSet, DesignSettings
from opensees_studio.core.equivalent_lateral import (
    ElfParameters,
    equivalent_lateral_forces,
    nodal_forces,
)
from opensees_studio.core.loads import FloorLoad
from opensees_studio.core.mass_source import effective_nodal_masses
from opensees_studio.core.project import DesignBasis
from opensees_studio.core.sections.concrete import (
    ConcreteSectionSpec,
    bar_size,
    build_concrete_section,
)
from opensees_studio.core.storeys import storeys_from_grid
from opensees_studio.core.target_spectrum import TargetSpectrum, target_to_case_spectrum
from opensees_studio.core.warehouse import portable
from opensees_studio.core.wind import BuildingShape, rnc07_regional_speed, rnc07_wind_cases
from opensees_studio.services import load_project, save_project

X_LINES = (0.0, 6.0, 12.0)  # axes A, B, C
Y_LINES = (0.0, 5.0, 10.0)  # axes 1, 2, 3
Z_LINES = (0.0, 2.7, 5.4, 8.1, 10.8)
AXIS_X = ("A", "B", "C")
AXIS_Y = ("1", "2", "3")

#: Seismic weight of each floor in tonnes-force (Tabla 1D, and the roof of the
#: force table). The model is in N and kg, so a floor of W tonnes-force has a
#: mass of 1000 W kg; it shows tonnes-force, as the code does.
FLOOR_WEIGHTS = (131.57, 131.57, 131.57, 101.95)

#: Concrete f'c = 280 kg/cm² and bars fy = 4200 kg/cm² (Grade 60), in Pa.
KGF_CM2 = 98_066.5
FC = 280.0 * KGF_CM2
FY = 4200.0 * KGF_CM2

A0 = 0.31
SOIL = "II"
Q = 2.0
#: Periods of the example's Tabla 3D (Rayleigh, Ec. 12), seconds.
PERIOD_X, PERIOD_Y = 0.39, 0.34
ECCENTRICITY = 0.10  # Art. 32 d, Ec. 15: 0.1 b

#: The section each member uses: the elastic twin of the Concrete Section
#: Wizard's fibre section (ids: fibre k, elastic k + 1), so the analysis runs on
#: the gross section while Design → Concrete Frame Check reads the bars.
COLUMN, BEAM_X, BEAM_Y = 2, 4, 6

#: (section id, name, role, b, h, bars top / bottom / per side, bar, stirrup and spacing)
REINFORCEMENT: tuple[tuple[int, str, str, float, float, int, int, int, str, str, float], ...] = (
    (1, "C-1 55x55", "column", 0.55, 0.55, 5, 5, 3, "φ25", "φ10", 0.10),
    (3, "T-2 25x60", "beam", 0.25, 0.60, 3, 3, 1, "φ28", "φ10", 0.10),
    (5, "T-1 30x60", "beam", 0.30, 0.60, 4, 4, 1, "φ28", "φ10", 0.10),
)


#: What the general notes of the drawings state (sheet S-001).
DESIGN_BASIS = DesignBasis(
    seismic_code="RNC-07, TÍTULO II (ARTS. 18-33), ANEXO D EJEMPLOS III Y IV",
    seismic_parameters=(
        "ZONA C, SUELO II (S = 1.5), GRUPO B, a0 = 0.31, Q = 2, Ω = 2, ESTRUCTURA REGULAR"
    ),
    wind_code="RNC-07, TÍTULO IV (ARTS. 44-58)",
    wind_parameters=(
        "ZONA 1, VR = 30 m/s (GRUPO B), TERRENO R3, TOPOGRAFÍA T3 (FTR = 0.88), "
        "CONSTRUCCIÓN CERRADA"
    ),
    combinations="RNC-07, ART. 15",
    live_load=(
        "ENTREPISOS CV = 200 kg/m² (CVR = 80 kg/m²); AZOTEA CV = 200 kg/m² "
        "(CVR = 40 kg/m²), RNC-07 TABLA 1"
    ),
)


def stirrups() -> ConcreteDesign:
    """The ties of the table for Design → Concrete Frame Check: two legs at their spacing."""
    _sid, *_rest, tie, spacing = REINFORCEMENT[0]
    return ConcreteDesign(
        code="ACI 318-19",
        stirrup_area=portable(2.0 * bar_size(tie, UnitSystem.SI_M_N)[1]),
        stirrup_spacing=spacing,
        fyt=FY,
    )


def concrete_sections() -> tuple[list[object], list[object]]:
    """Materials and sections of the three members, by the Concrete Section Wizard.

    Depth along local y (the wizard's convention): the beams are turned 90° about
    their axis so it is vertical. The elastic twin keeps the gross inertia (I =
    1.0 Ig), as the code's example analyses the gross frame.
    """
    materials: list[object] = []
    sections: list[object] = []
    for k, (sid, name, role, b, h, top, bottom, side, bar, tie, spacing) in enumerate(
        REINFORCEMENT
    ):
        spec = ConcreteSectionSpec(
            shape="rect",
            h=h,
            b=b,
            clear_cover=0.04,
            bar=bar,
            tie=tie,
            tie_spacing=spacing,
            n_top=top,
            n_bottom=bottom,
            n_side=side,
            fc=FC,
            fy=FY,
            fyh=FY,
            confined=False,
            role=role,  # type: ignore[arg-type]
            units=UnitSystem.SI_M_N,
            name=name,
        )
        built = build_concrete_section(
            spec, material_id=3 * k + 1, section_id=sid, elastic=True, cracked_factor=1.0
        )
        materials.extend(built.materials)
        sections.extend([built.fiber, built.elastic])
    return materials, sections


def build_frame(floor_weights: tuple[float, ...] = FLOOR_WEIGHTS) -> Project:
    """The frame, the floors and their masses (tonnes-force each), without loads or cases."""
    nodes: list[Node] = []
    joint: dict[tuple[int, int, int], int] = {}
    nid = 1
    for k, z in enumerate(Z_LINES):
        for j, y in enumerate(Y_LINES):
            for i, x in enumerate(X_LINES):
                nodes.append(
                    Node(
                        id=nid,
                        name=f"{AXIS_X[i]}{AXIS_Y[j]}-{k}",
                        coords=(x, y, z),
                        restraint=(True,) * 6 if k == 0 else (False,) * 6,
                    )
                )
                joint[(i, j, k)] = nid
                nid += 1

    # The retained node of each floor at the centre of the plan, with the floor's
    # mass and its polar inertia m (Lx² + Ly²) / 12 over the 12 x 10 m plan.
    lx, ly = X_LINES[-1] - X_LINES[0], Y_LINES[-1] - Y_LINES[0]
    retained: list[int] = []
    for k, (z, weight) in enumerate(zip(Z_LINES[1:], floor_weights, strict=True), start=1):
        m = portable(1000.0 * weight)
        inertia = portable(m * (lx**2 + ly**2) / 12.0)
        nodes.append(
            Node(
                id=nid,
                name=f"CM{k}",
                coords=(X_LINES[1], Y_LINES[1], z),
                mass=(m, m, 0.0, 0.0, 0.0, inertia),
            )
        )
        retained.append(nid)
        nid += 1

    elements: list[ElasticBeamColumn] = []
    eid = 1

    def add(ni: int, nj: int, section: int, name: str) -> None:
        nonlocal eid
        angle = 0.0 if section == COLUMN else 90.0  # beam depth vertical (local y)
        elements.append(
            ElasticBeamColumn(
                id=eid, name=name, nodes=(ni, nj), section_id=section, local_axis_angle=angle
            )
        )
        eid += 1

    nx, ny = len(X_LINES), len(Y_LINES)
    for k in range(1, len(Z_LINES)):
        for j in range(ny):
            for i in range(nx):
                add(joint[(i, j, k - 1)], joint[(i, j, k)], COLUMN, f"C{k}-{AXIS_X[i]}{AXIS_Y[j]}")
        for j in range(ny):
            for i in range(nx - 1):
                add(
                    joint[(i, j, k)],
                    joint[(i + 1, j, k)],
                    BEAM_X,
                    f"T2-{k}-{AXIS_Y[j]}{AXIS_X[i]}{AXIS_X[i + 1]}",
                )
        for i in range(nx):
            for j in range(ny - 1):
                add(
                    joint[(i, j, k)],
                    joint[(i, j + 1, k)],
                    BEAM_Y,
                    f"T1-{k}-{AXIS_X[i]}{AXIS_Y[j]}{AXIS_Y[j + 1]}",
                )

    grid = CoordinateGridSystem(
        name="Global",
        grid=GridSystem(
            x_grid_lines=[GridLine(id=a, ordinate=x) for a, x in zip(AXIS_X, X_LINES, strict=True)],
            y_grid_lines=[GridLine(id=a, ordinate=y) for a, y in zip(AXIS_Y, Y_LINES, strict=True)],
            z_grid_lines=make_grid_lines("Z", list(Z_LINES)),
        ),
    )
    storeys = storeys_from_grid(grid)
    materials, sections = concrete_sections()

    return Project(
        meta=ProjectMeta(
            name="RNC-07 Anexo D, Ejemplo III / IV",
            description=(
                "Edificio de concreto de 4 niveles, Managua (RNC-07 Anexo D, pp. 139-156)."
            ),
            location="Managua",
            units=UnitSystem.SI_M_N,
            display_units=UnitSystem.MKS_M_TONF,
            design_basis=DESIGN_BASIS,
        ),
        ndm=3,
        ndf=6,
        coord_systems=[grid],
        storeys=storeys,
        nodes=nodes,
        materials=materials,  # type: ignore[arg-type]
        sections=sections,  # type: ignore[arg-type]
        elements=elements,
        diaphragms=[
            RigidDiaphragm(id=s.id, name=f"D{s.id}", retained_node=r, storey_id=s.id)
            for s, r in zip(storeys, retained, strict=True)
        ],
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
        design=DesignSettings(concrete=stirrups()),
    )


#: Dead load on the plan (tf/m²): the example's dead weight of a floor (121.40 t,
#: Tabla 1D without its live load) and of the roof (96.58 t) over the 12 x 10 m
#: plan, as two-way floor panels (beams, columns, walls and finishes included).
DEAD_LOAD = (121.40 / 120.0, 96.58 / 120.0)
#: Live load (tf/m²), the maximum load CV of the example (p. 141, Tabla 1):
#: residential 200 kg/m² and the roof slab (slope up to 5 %, a terrace) 200 kg/m².
#: The incidental loads (80 and 40 kg/m²) are only in the seismic weight (Art. 22).
LIVE_LOAD = (0.200, 0.200)
TF = 9806.65  # N per tonne-force


def _panels(project: Project, elevation: float) -> list[tuple[int, int, int, int]]:
    """The four bays of the floor at ``elevation``, corners counter-clockwise."""
    at = {
        (round(n.coords[0], 6), round(n.coords[1], 6)): n.id
        for n in project.nodes
        if abs(n.coords[2] - elevation) < 1e-6 and not n.name.startswith("CM")
    }
    out = []
    for i in range(len(X_LINES) - 1):
        for j in range(len(Y_LINES) - 1):
            x0, x1, y0, y1 = X_LINES[i], X_LINES[i + 1], Y_LINES[j], Y_LINES[j + 1]
            out.append((at[(x0, y0)], at[(x1, y0)], at[(x1, y1)], at[(x0, y1)]))
    return out


def gravity_loads(
    project: Project, first_pattern: int, first_case: int
) -> tuple[list[PlainLoadPattern], list[StaticCase]]:
    """``DEAD``, ``LIVE`` (floors) and ``ROOF LIVE``, two-way panels on every bay."""
    floors, roof = Z_LINES[1:-1], Z_LINES[-1]

    def panels(levels: tuple[float, ...], value: float) -> list[FloorLoad]:
        return [
            FloorLoad(nodes=corners, value=portable(value * TF))
            for z in levels
            for corners in _panels(project, z)
        ]

    dead = panels(floors, DEAD_LOAD[0]) + panels((roof,), DEAD_LOAD[1])
    rows = (("DEAD", dead), ("LIVE", panels(floors, LIVE_LOAD[0])))
    rows += (("ROOF LIVE", panels((roof,), LIVE_LOAD[1])),)
    patterns = [
        PlainLoadPattern(id=first_pattern + k, name=name, time_series_id=1, floor_loads=loads)
        for k, (name, loads) in enumerate(rows)
    ]
    cases = [
        StaticCase(id=first_case + k, name=p.name, pattern_ids=[p.id])
        for k, p in enumerate(patterns)
    ]
    return patterns, cases


#: Wind of RNC-07 Título IV in Managua: zone 1 (Tabla 5, VR = 30 m/s for Group
#: B), urban terrain R3 (Tabla 6), flat topography T3 (Tabla 7, FTR = 0.88), and
#: a closed building (Art. 55: no internal pressure).
WIND_ZONE = 1
WIND_ROUGHNESS = "R3"
WIND_TOPOGRAPHY = "T3"


def wind_loads(
    project: Project, first_pattern: int, first_case: int
) -> tuple[list[PlainLoadPattern], list[StaticCase]]:
    """``WIND +X``, ``-X``, ``+Y`` and ``-Y``: RNC-07 wind on the closed building.

    The walls (Tabla 8: windward 0.8, leeward -0.4 at mid height) load each floor
    over its band of height, between the mid heights of the storeys above and
    below, as one force at the retained node of the floor's diaphragm; the side
    walls cancel. The flat roof's suction (-0.8) lifts the roof panels.
    """
    lx, ly = X_LINES[-1] - X_LINES[0], Y_LINES[-1] - Y_LINES[0]
    shape = BuildingShape(width=lx, length=ly, eave_height=Z_LINES[-1], roof="flat")
    winds = rnc07_wind_cases(
        shape,
        regional_speed=rnc07_regional_speed(WIND_ZONE, "B"),
        roughness=WIND_ROUGHNESS,
        topography=WIND_TOPOGRAPHY,
        openings="closed",
    )
    retained = {round(n.coords[2], 6): n.id for n in project.nodes if n.name.startswith("CM")}
    levels = Z_LINES[1:]
    tops = [0.5 * (a + b) for a, b in zip(levels, levels[1:], strict=False)] + [levels[-1]]
    bottoms = [0.5 * (a + b) for a, b in zip(Z_LINES, levels, strict=False)]
    patterns: list[PlainLoadPattern] = []
    for k, wind in enumerate(winds):
        axis = 0 if wind.direction[1] == "X" else 1
        sign = 1.0 if wind.direction[0] == "+" else -1.0
        near, far = f"{wind.direction[1].lower()}0", f"{wind.direction[1].lower()}1"
        windward, leeward = (near, far) if sign > 0 else (far, near)
        across = ly if axis == 0 else lx
        nodal = []
        for z, lo, hi in zip(levels, bottoms, tops, strict=True):
            # Both pressures push inwards: windward along the wind, leeward against it.
            net = wind.walls[windward].mean(lo, hi) - wind.walls[leeward].mean(lo, hi)
            force = [0.0] * 6
            force[axis] = portable(sign * net * across * (hi - lo))
            nodal.append(NodalLoad(node_id=retained[round(z, 6)], forces=tuple(force)))  # type: ignore[arg-type]
        suction = portable(wind.roof[0].profile.at(0.5 * lx))  # inwards = downwards
        roof = [FloorLoad(nodes=c, value=suction) for c in _panels(project, Z_LINES[-1])]
        patterns.append(
            PlainLoadPattern(
                id=first_pattern + k,
                name=wind.name,
                time_series_id=1,
                nodal_loads=nodal,
                floor_loads=roof,
            )
        )
    cases = [
        StaticCase(id=first_case + k, name=p.name, pattern_ids=[p.id])
        for k, p in enumerate(patterns)
    ]
    return patterns, cases


#: Footings (assumed, the example gives no soil): gross allowable bearing qa =
#: 2 kg/cm² and the underside at Df = 1.5 m below the column base; the column
#: (55 x 55) goes down to the footing as its pedestal, with fill to the base.
BEARING = portable(2.0 * KGF_CM2)
FOOTING_DEPTH = 1.5
KGF_M3 = 9.80665  # N/m³ per kgf/m³


def footings(project: Project) -> list[FootingDesign]:
    """A starting footing under every column, for Design → Footings to size.

    1.5 x 1.5 x 0.5 m with 16 mm bars at 200 mm; the size, thickness and bars
    come from the results (Size in the dialog), keeping Df.
    """
    side = REINFORCEMENT[0][3]
    thickness = 0.5
    return [
        FootingDesign(
            node_id=n.id,
            length_x=1.5,
            width_y=1.5,
            thickness=thickness,
            column_x=side,
            column_y=side,
            pedestal_height=FOOTING_DEPTH - thickness,
            soil_cover=FOOTING_DEPTH - thickness,
            depth=FOOTING_DEPTH,
            fc=FC,
            fy=FY,
            cover=0.075,
            bar_x_diameter=0.016,
            bar_x_spacing=0.2,
            bar_y_diameter=0.016,
            bar_y_spacing=0.2,
            concrete_weight=portable(2400.0 * KGF_M3),
            soil_weight=portable(1800.0 * KGF_M3),
            bearing_allowable=BEARING,
        )
        for n in project.nodes
        if all(n.restraint)
    ]


def footing_design(
    project: Project, design: DesignSettings, combinations: list[LoadCombination]
) -> DesignSettings:
    """``design`` with the footings, the soil checked with the elastic (ASD) combinations
    and the concrete with the ultimate ones (no envelopes)."""

    def sets(service: bool) -> list[DesignLoadSet]:
        return [
            DesignLoadSet(source="combination", ref_id=c.id)
            for c in combinations
            if c.combination_type != "Envelope" and c.name.startswith("ASD") == service
        ]

    return design.model_copy(
        update={
            "footings": footings(project),
            "footing_service_sets": sets(True),
            "footing_strength_sets": sets(False),
        }
    )


def code_combinations(
    code: str,
    roles: dict[str, list[int]],
    directions: dict[int, str],
    case_names: dict[int, str],
    options: dict[str, object] | None = None,
    peak_cases: tuple[int, ...] = (),
) -> list[LoadCombination]:
    """The combinations of ``code`` with the 100 % + 30 % rule, and an envelope per group.

    ``peak_cases`` (the wind cases) act with their own sign only.
    """
    generated = generate_for_code(
        code,
        roles,
        peak_cases=peak_cases,
        case_names=case_names,
        options={
            EARTHQUAKE_DIRECTIONS: directions,
            "orthogonal": True,
            "allowable": True,  # the soil of the footings is checked with these
            **(options or {}),
        },
    )
    combos = [
        LoadCombination(id=k, name=g.name, terms=list(g.terms))
        for k, g in enumerate(generated, start=1)
    ]
    ids: dict[str, list[int]] = {}
    for combo, g in zip(combos, generated, strict=True):
        ids.setdefault(g.group, []).append(combo.id)
    for group, members in ids.items():
        if len(members) > 1:
            combos.append(
                LoadCombination(
                    id=len(combos) + 1,
                    name=f"{group} envelope",
                    combination_type="Envelope",
                    terms=[CombinationTerm(source="combination", ref_id=i) for i in members],
                )
            )
    return combos


def elf_parameters(period: float | None) -> ElfParameters:
    """RNC-07 Art. 32 for zone C, soil II, Group B, Q = 2, regular; ``period`` for Ec. 13."""
    return ElfParameters(
        code="rnc07",
        period=period or 1.0,
        sds=0.0,
        sd1=0.0,
        r=Q,
        a0=A0,
        soil=SOIL,
        importance_class="B",
        zone="C",
        use_period=period is not None,
        eccentricity_ratio=ECCENTRICITY,
    )


#: (case name, axis 0 = X / 1 = Y, period for Ec. 13 or None, eccentricity sign)
STATIC_CASES: tuple[tuple[str, int, float | None, int], ...] = (
    ("EQ X", 0, None, 0),
    ("EQ Y", 1, None, 0),
    ("EQ X T +e", 0, PERIOD_X, 1),
    ("EQ X T -e", 0, PERIOD_X, -1),
    ("EQ Y T +e", 1, PERIOD_Y, 1),
    ("EQ Y T -e", 1, PERIOD_Y, -1),
)


def build_example() -> Project:
    project = build_frame()
    masses = effective_nodal_masses(project)
    patterns: list[PlainLoadPattern] = []
    cases: list[StaticCase | ModalCase | ResponseSpectrumCase] = []
    for pid, (name, axis, period, sign) in enumerate(STATIC_CASES, start=1):
        result = equivalent_lateral_forces(project, axis, elf_parameters(period), masses=masses)
        forces = nodal_forces(project, result, sign, ECCENTRICITY, masses=masses)
        patterns.append(
            PlainLoadPattern(
                id=pid,
                name=name,
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(node_id=n, forces=tuple(portable(v) for v in f))  # type: ignore[arg-type]
                    for n, f in sorted(forces.items())
                ],
            )
        )
        cases.append(StaticCase(id=pid, name=name, pattern_ids=[pid]))

    target = TargetSpectrum(
        id=1,
        name="RNC-07 reduced",
        kind="rnc07",
        a0=A0,
        zone="C",
        soil=SOIL,
        importance_class="B",
        reduction=Q,
        regularity="regular",
    )
    spectrum = target_to_case_spectrum(target, 1, units=project.meta.units)
    # Sampled ordinates to 12 digits: their last digit differs between CI runners.
    spectrum = spectrum.model_copy(
        update={
            "periods": [portable(v) for v in spectrum.periods],
            "accelerations": [portable(v) for v in spectrum.accelerations],
        }
    )
    modal_id = len(cases) + 1
    cases.append(ModalCase(id=modal_id, name="Modal", n_modes=12))
    cases.append(
        ResponseSpectrumCase(
            id=modal_id + 1,
            name="RS X",
            modal_case_id=modal_id,
            spectrum_id=1,
            direction=1,
            combination="SRSS",
        )
    )
    cases.append(
        ResponseSpectrumCase(
            id=modal_id + 2,
            name="RS Y",
            modal_case_id=modal_id,
            spectrum_id=1,
            direction=2,
            combination="SRSS",
        )
    )
    gravity, gravity_cases = gravity_loads(project, len(patterns) + 1, len(cases) + 1)
    cases.extend(gravity_cases)
    wind, wind_cases = wind_loads(project, len(patterns) + len(gravity) + 1, len(cases) + 1)
    cases.extend(wind_cases)
    period_cases = {c.id: c.name for c in cases if " T " in c.name}
    combinations = code_combinations(
        "rnc07",
        {
            "D": [gravity_cases[0].id],
            "L": [gravity_cases[1].id, gravity_cases[2].id],
            "W": [c.id for c in wind_cases],
            "E": list(period_cases),
        },
        {cid: name.split()[1] for cid, name in period_cases.items()},
        {c.id: c.name for c in cases},
        peak_cases=tuple(c.id for c in wind_cases),
    )
    return project.model_copy(
        update={
            "load_patterns": patterns + gravity + wind,
            "target_spectra": [target],
            "spectra": [spectrum],
            "analyses": cases,
            "combinations": combinations,
            "design": footing_design(project, project.design, combinations),
        }
    )


def main() -> None:
    project = build_example()
    project = Project.model_validate(project.model_dump(by_alias=True))
    project.validate_references()
    print(
        f"Built '{project.meta.name}' — {len(project.nodes)} nodes, "
        f"{len(project.elements)} elements, {len(project.analyses)} cases."
    )
    out_path = Path(__file__).with_suffix(".osmodel")
    save_project(project, out_path)
    print(f"Saved -> {out_path}")
    restored = load_project(out_path)
    restored.validate_references()
    assert restored.model_dump(by_alias=True) == project.model_dump(by_alias=True)
    print("Round-trip OK.")


if __name__ == "__main__":
    use_utf8_streams()
    main()
