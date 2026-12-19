"""SEAOC 2012 IBC SSDM Vol. 4, Design Example 6: multi-panel ordinary concentrically braced frame.

Run from the repository root:

    python examples/seaoc_v4_e6_ocbf.py

Produces ``examples/seaoc_v4_e6_ocbf.osmodel``: braced frame BF-1 of the
one-storey warehouse of the example (not the Appendix 1 office), with its
final member sizes, to compare the program's brace, column and beam forces,
drifts and AISC 360 strengths with the manual's. ``docs/validation/seaoc.md``
has the comparison and ``tests/integration/test_seaoc_v4_e6_ocbf.py`` checks
it. Only numbers and page references of the manual are reproduced here.

**Building** (pp. 190-196). 200 x 300 ft, one storey, roof 60 ft above the
top of the footings, flexible roof diaphragm; W = 1770 kips (Table 6-2);
SDS = 1.0, SD1 = 0.6, R = 3.25, Omega0 = 2.0, Cd = 3.25. The manual takes
V = F SDS W / R = 545 kips (Simplified procedure, Eq. 12.14-11) and gives
each of the four north-south frames Fr / 4 = 136.2 kips (tributary areas).

**Frame BF-1** (Figures 6-2 and 6-11, pp. 192 and 208). 20 ft wide, three
panels of 20 ft with X braces; columns W30x211, strong axis in the frame's
plane; beams HSS6x6x3/8 at the top of each panel; braces HSS4-1/2x4-1/2x1/2 in
the two lower panels and HSS4-1/2x4-1/2x3/8 in the top (critical) panel. The
braces are pinned at their ends and continuous where they cross (p. 198);
beams pinned to the columns (the manual's cantilever moment, p. 206, is that
of two free cantilevers); column bases pinned. A992 columns (Fy 50), A500
Gr. B HSS (Fy 46).

The frame carries its tributary weight W / 4 = 442.5 kips as mass at the
roof, so the program's ELF of the model is the frame's force (T = Ta = 0.02 x
60^0.75 = 0.43 s, on the plateau, where ELF and Eq. 12.14-11 coincide: Cs =
SDS / R). ``seaoc_v4_e6_ocbf_cantilever.py`` builds the same frame (nodes and
members named ``BF1-CP-…``) with the braces of the critical (top) panel taken
out, the analysis of p. 205 (Figure 6-9): the columns cantilever above the
middle panel.

**Loads.** ``EQ``: the ELF force at the roof, half at each column. ``DEAD``: roof and cladding, 26.8 kips at the top of each column
(p. 198, the frame's own weight left out as the manual does there). ``SW``:
the frame's self weight (490 pcf), which the cantilever analysis of p. 206
includes. ``LIVE``: 4 kips at the top of each column. Combinations of p. 196
with rho = 1: ``1.4D + 0.5L +/- QE``, ``0.7D +/- QE`` (braces) and with
Omega0 = 2: ``1.4D + 0.5L + 2QE``, ``0.7D - 2QE`` (columns) and
``1.4(D + SW) + 0.5L + 2QE`` (the cantilever analysis). The steel check of
the model envelopes the first four (braces and beams, p. 197); the columns'
Omega0 combinations are checked by the test.
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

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
    StaticCase,
    UnitSystem,
    make_grid_lines,
)
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.combinations import CombinationTerm, LoadCombination
from opensees_studio.core.design.settings import (
    DesignLoadSet,
    DesignSettings,
    SteelMemberDesign,
)
from opensees_studio.core.equivalent_lateral import ElfParameters, equivalent_lateral_forces
from opensees_studio.core.geometry.frame_options import EndRelease, FrameReleases
from opensees_studio.core.storeys import storeys_from_grid
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

FT = 12.0  # in
G = 386.089  # in/s²
E, G_SHEAR = 29_000.0, 11_200.0
STEEL_WEIGHT = portable(490.0 / 1000.0 / FT**3)  # kip/in³
WIDTH = 20.0  # ft
Z_LEVELS = (0.0, 20.0, 40.0, 60.0)  # ft, top of footing, panels 1 and 2, roof
LEVEL_NAMES = ("Base", "P1", "P2", "Roof")

W_BUILDING = 1770.0  # kips, Table 6-2
FRAME_WEIGHT = W_BUILDING / 4.0  # four north-south frames, equal tributary areas (p. 196)
COLUMN_DEAD = 26.8  # kips per column, roof and cladding (p. 198)
COLUMN_LIVE = 4.0  # kips per column (p. 198)

COLUMN = "W30X211"
BEAM = "HSS6X6X3_8"
#: Figure 6-11: braces by panel, bottom to top.
BRACES = ("HSS4_1_2X4_1_2X1_2", "HSS4_1_2X4_1_2X1_2", "HSS4_1_2X4_1_2X3_8")

SDS, SD1, S1, TL, R, IE, CD, OMEGA0 = 1.0, 0.6, 0.6, 12.0, 3.25, 1.0, 3.25, 2.0
TA = 0.43  # s, 0.02 x 60^0.75 (Eq. 12.8-7, p. 194)

#: (key, x of the left column in ft, panels with braces).
AS_DESIGNED = ("BF1", 0.0, (1, 2, 3))
CRITICAL_PANEL_OUT = ("BF1-CP", 0.0, (1, 2))

PIN = EndRelease(released=("M3",))
DEAD, SW, LIVE, EQ = 1, 2, 3, 4


def build_frames(frame: tuple[str, float, tuple[int, ...]]) -> Project:
    """BF-1 (with the braces of the panels listed) and its mass, without loads or cases."""
    nodes: list[Node] = []
    elements: list[ElasticBeamColumn] = []
    shapes = sorted({COLUMN, BEAM, *BRACES})
    section_of = {shape: sid for sid, shape in enumerate(shapes, start=1)}
    design: list[SteelMemberDesign] = []

    def node(name: str, x_ft: float, z_ft: float, mass: float = 0.0, base: bool = False) -> int:
        m = portable(mass)
        nodes.append(
            Node(
                id=len(nodes) + 1,
                name=name,
                coords=(x_ft * FT, 0.0, z_ft * FT),
                mass=(m, 0.0, m, 0.0, 0.0, 0.0),
                restraint=(True, False, True, False, False, False) if base else (False,) * 6,
            )
        )
        return len(nodes)

    def member(name: str, i: int, j: int, shape: str, pin_i: bool, pin_j: bool) -> int:
        elements.append(
            ElasticBeamColumn(
                id=len(elements) + 1,
                name=name,
                nodes=(i, j),
                section_id=section_of[shape],
                releases=FrameReleases(
                    i=PIN if pin_i else EndRelease(), j=PIN if pin_j else EndRelease()
                ),
                auto_mesh=False,
            )
        )
        return len(elements)

    for key, x0, braced in (frame,):
        top = len(Z_LEVELS) - 1
        mass = FRAME_WEIGHT / 2.0 / G
        left = [
            node(f"{key}-L-{n}", x0, z, mass if k == top else 0.0, base=k == 0)
            for k, (n, z) in enumerate(zip(LEVEL_NAMES, Z_LEVELS, strict=True))
        ]
        right = [
            node(f"{key}-R-{n}", x0 + WIDTH, z, mass if k == top else 0.0, base=k == 0)
            for k, (n, z) in enumerate(zip(LEVEL_NAMES, Z_LEVELS, strict=True))
        ]
        for p in range(1, len(Z_LEVELS)):
            for side, col in (("L", left), ("R", right)):
                eid = member(f"{key}-C{side}-{p}", col[p - 1], col[p], COLUMN, False, False)
                design.append(
                    SteelMemberDesign(
                        element_id=eid,
                        role="column",
                        # p. 206: 40 ft in the plane (the cantilever of Figure 6-9),
                        # braced out of the plane at the panel points.
                        length_major=40.0 * FT,
                        length_minor=WIDTH * FT,
                        length_ltb=WIDTH * FT,
                    )
                )
            eid = member(f"{key}-B-{p}", left[p], right[p], BEAM, True, True)
            design.append(SteelMemberDesign(element_id=eid, role="beam", grade="A500-B"))
            if p not in braced:
                continue
            mid = node(f"{key}-X-{p}", x0 + WIDTH / 2.0, (Z_LEVELS[p - 1] + Z_LEVELS[p]) / 2.0)
            shape = BRACES[p - 1]
            half = portable((2.0 * (WIDTH / 2.0) ** 2) ** 0.5 * FT)  # 14.1 ft, p. 198
            for name, a, b in (
                (f"{key}-BR-{p}a1", left[p - 1], mid),
                (f"{key}-BR-{p}a2", mid, right[p]),
                (f"{key}-BR-{p}b1", right[p - 1], mid),
                (f"{key}-BR-{p}b2", mid, left[p]),
            ):
                eid = member(
                    name, a, b, shape, a in (left[p - 1], right[p - 1]), b in (left[p], right[p])
                )
                design.append(
                    SteelMemberDesign(
                        element_id=eid,
                        role="brace",
                        grade="A500-B",
                        length_major=half,
                        length_minor=half,
                    )
                )

    grid = CoordinateGridSystem(
        name="Global",
        grid=GridSystem(
            x_grid_lines=[
                GridLine(id=label, ordinate=x * FT) for label, x in (("1", 0.0), ("2", WIDTH))
            ],
            z_grid_lines=make_grid_lines("Z", [z * FT for z in Z_LEVELS]),
        ),
    )
    sections = [
        shape_to_elastic_section(
            get_shape(shape),
            elastic_modulus=E,
            shear_modulus=G_SHEAR,
            section_id=sid,
            name=shape,
            units=UnitSystem.US_IN_KIP,
            ndm=2,
        ).model_copy(update={"unit_weight": STEEL_WEIGHT})
        for shape, sid in section_of.items()
    ]
    return Project(
        meta=ProjectMeta(
            name="SEAOC 2012 IBC SSDM Vol. 4, Example 6: multi-panel OCBF",
            description=(
                "Braced frame BF-1 of SEAOC Vol. 4 Design Example 6"
                + ("." if len(frame[2]) == 3 else ", the braces of the critical panel out.")
            ),
            location="San Francisco, CA",
            units=UnitSystem.US_IN_KIP,
        ),
        ndm=2,
        ndf=3,
        coord_systems=[grid],
        storeys=storeys_from_grid(grid),
        nodes=nodes,
        sections=sections,
        elements=elements,
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
        design=DesignSettings(members=design),
    )


def elf_parameters() -> ElfParameters:
    return ElfParameters(
        code="asce7_16", period=TA, sds=SDS, sd1=SD1, r=R, importance=IE, tl=TL, s1=S1
    )


def _column_tops(project: Project, fx: float, fz: float) -> list[NodalLoad]:
    return [
        NodalLoad(node_id=n.id, forces=(portable(fx), 0.0, portable(fz), 0.0, 0.0, 0.0))
        for n in project.nodes
        if n.name.endswith("-Roof")
    ]


def build_frame(frame: tuple[str, float, tuple[int, ...]]) -> Project:
    project = build_frames(frame)
    result = equivalent_lateral_forces(project, 0, elf_parameters())
    roof = result.levels[-1].force
    patterns = [
        PlainLoadPattern(
            id=DEAD,
            name="DEAD",
            time_series_id=1,
            nodal_loads=_column_tops(project, 0.0, -COLUMN_DEAD),
        ),
        PlainLoadPattern(id=SW, name="SW", time_series_id=1, self_weight=1.0),
        PlainLoadPattern(
            id=LIVE,
            name="LIVE",
            time_series_id=1,
            nodal_loads=_column_tops(project, 0.0, -COLUMN_LIVE),
        ),
        PlainLoadPattern(
            id=EQ, name="EQ", time_series_id=1, nodal_loads=_column_tops(project, roof / 2.0, 0.0)
        ),
    ]
    cases: list[StaticCase | ModalCase] = [
        StaticCase(id=p.id, name=p.name, pattern_ids=[p.id]) for p in patterns
    ]
    cases.append(ModalCase(id=len(cases) + 1, name="Modal", n_modes=2))

    def combo(cid: int, name: str, *terms: tuple[int, float]) -> LoadCombination:
        return LoadCombination(
            id=cid,
            name=name,
            terms=[CombinationTerm(ref_id=ref, factor=f) for ref, f in terms],
        )

    combos = [
        combo(1, "1.4D + 0.5L + QE", (DEAD, 1.4), (LIVE, 0.5), (EQ, 1.0)),
        combo(2, "1.4D + 0.5L - QE", (DEAD, 1.4), (LIVE, 0.5), (EQ, -1.0)),
        combo(3, "0.7D + QE", (DEAD, 0.7), (EQ, 1.0)),
        combo(4, "0.7D - QE", (DEAD, 0.7), (EQ, -1.0)),
        combo(5, "1.4D + 0.5L + 2QE", (DEAD, 1.4), (LIVE, 0.5), (EQ, OMEGA0)),
        combo(6, "0.7D - 2QE", (DEAD, 0.7), (EQ, -OMEGA0)),
        combo(7, "1.4(D + SW) + 0.5L + 2QE", (DEAD, 1.4), (SW, 1.4), (LIVE, 0.5), (EQ, OMEGA0)),
    ]
    design = project.design.model_copy(
        update={
            "fy": 50.0,
            "fu": 65.0,
            "sds": SDS,
            "seismic_system": "OCBF",
            # The braces and beams are designed with rho = 1 (combinations 1 to 4,
            # p. 196); the Omega0 combinations are the columns' (the test checks
            # them with those).
            "load_sets": [DesignLoadSet(source="combination", ref_id=c.id) for c in combos[:4]],
        }
    )
    return project.model_copy(
        update={
            "load_patterns": patterns,
            "analyses": cases,
            "combinations": combos,
            "design": design,
        }
    )


def build_seaoc_v4_e6() -> Project:
    return build_frame(AS_DESIGNED)


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v4_e6()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
