"""SEAOC 2012 IBC SSDM Vol. 4, Design Example 5: eccentrically braced frames (EBF).

Run from the repository root:

    python examples/seaoc_v4_e5_ebf.py

Produces ``examples/seaoc_v4_e5_ebf.osmodel``, the inverted-V elevation of the
example as a 2D frame; ``seaoc_v4_e5_ebf_x.py`` builds the two-storey X
elevation the same way. They compare the program's periods, storey drifts and
member forces with the manual's.
``docs/validation/seaoc.md`` has the comparison and
``tests/integration/test_seaoc_v4_e5_ebf.py`` checks it. Only numbers and page
references of the manual are reproduced here.

The manual sizes the frames by hand and then analyses each elevation as a 2D
frame (p. 168, Section 4.8); that is what is rebuilt here, with the
preliminary sizes of Figure 5-8 (p. 167), which are the ones the manual's
analysis and Tables 5-13 to 5-18 use.

**Frames** (Figures 5-3, p. 149, and 5-8). Six storeys of 12 ft, one bay of
30 ft.

- *Inverted V* (grid A, bays 2-3): a link at mid-span of
  every beam, braces from the joints of the storey below. Links and beams
  W10x68 at the 2nd to 4th floors, BU13x53 at the 5th, BU9x34 at the 6th and
  roof; link lengths e = 48, 48, 48, 64, 42, 42 in (Table 5-20, p. 186).
  Braces W10x77 / W10x77 / W10x77 / W10x54 / W10x45 / W10x45, storeys 1 to 6
  (Table 5-11, p. 165).
- *Two-storey X* (grid 1, bays C-D): links at the 2nd, 4th
  and 6th floors (W18x86, W18x86, BU12x37; e = 50, 50, 42 in), W16x26 beams
  without a link at the 3rd, 5th floors and roof, braces W10x68 / W10x68 /
  W10x68 / W10x54 / W10x45 / W10x45.
- Columns W12x96 in storeys 1 to 4 and W12x50 in storeys 5 and 6 (Table 5-12),
  strong axis in the frame's plane; splices continuous.
- Built-up links of Table 5-8 (p. 162): BU13x53 (d 13, tw 1/4, bf 10, tf 5/8
  in), BU12x37 (12, 1/4, 8, 1/2), BU9x34 (9, 1/4, 8, 1/2).
- Beam-to-column joints fixed, braces fixed at the link and pinned at the
  column, column bases pinned (pp. 147, 149 and 176). Every member deforms in
  shear (shear area of the web), which a short link needs.
- Steel E = 29,000 ksi, G = 11,200 ksi; A992 / A572 Gr. 50, Fy = 50 ksi.

**Mass.** Half of each floor's weight (Table 5-1, p. 155: 1315 kips, roof
656) on the frame, split between its two columns: the building has two
frames in each direction.

**Earthquake.** ELF of ASCE 7 with SDS = 1.0, SD1 = 0.6, S1 = 0.6, R = 8,
Ie = 1, T = Tmax = Cu Ta = 1.4 x 0.74 = 1.04 s (p. 150): Cs = 0.072,
V = 521 kips, k = 1.27 (Table 5-1); the frame's ELF is half of it. The
manual gives each frame 0.52 Fi of the building (direct shear plus accidental
torsion on a rigid diaphragm, Tables 5-2 and 5-3, p. 156); case ``EQ`` loads
the frame with 0.52 x 2 of its own Fx, split between its two columns. No gravity: the manual's member tables give
D and L apart from QE, and only QE is compared.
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
    ElasticSection,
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
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.equivalent_lateral import ElfParameters, equivalent_lateral_forces
from opensees_studio.core.geometry.frame_options import EndRelease, FrameReleases
from opensees_studio.core.section_materials import with_shear_areas
from opensees_studio.core.sections import WideFlangeShape
from opensees_studio.core.storeys import storeys_from_grid
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

FT = 12.0  # in
G = 386.089  # in/s²
E, G_SHEAR = 29_000.0, 11_200.0
Z_LEVELS = (0.0, 12.0, 24.0, 36.0, 48.0, 60.0, 72.0)  # ft
FLOOR_NAMES = ("Base", "2nd", "3rd", "4th", "5th", "6th", "Roof")
BAY = 30.0  # ft

#: Table 5-1: floor weights, 2nd floor to roof, kips.
FLOOR_WEIGHTS = (1315.0, 1315.0, 1315.0, 1315.0, 1315.0, 656.0)
#: Tables 5-2 / 5-3: the share of Fi of the more loaded frame of each direction.
FRAME_SHARE = 0.52

#: Table 5-8 (p. 162): built-up I shapes, (d, tw, bf, tf) in.
BUILT_UP = {
    "BU13X53": (13.0, 0.25, 10.0, 0.625),
    "BU12X37": (12.0, 0.25, 8.0, 0.5),
    "BU9X34": (9.0, 0.25, 8.0, 0.5),
}
#: Table 5-12, storeys 1 to 6.
COLUMNS = ("W12X96", "W12X96", "W12X96", "W12X96", "W12X50", "W12X50")


class Frame:
    """One elevation: where it stands, its beams, links and braces."""

    def __init__(
        self,
        key: str,
        x0: float,
        beams: tuple[str, ...],
        links: tuple[float, ...],
        braces: tuple[str, ...],
        inverted_v: tuple[bool, ...],
        grid: tuple[str, str],
        title: str,
    ) -> None:
        self.key = key
        #: Grid labels of the two columns and the frame's description.
        self.grid = grid
        self.title = title
        self.x0 = x0
        #: Beam section by floor, 2nd to roof.
        self.beams = beams
        #: Link length e by floor (in), 0 for a beam without a link.
        self.links = links
        #: Brace section by storey, 1st to 6th.
        self.braces = braces
        #: Storey braces rise from the columns to the beam above (inverted V)
        #: or fall from the columns above to the beam below (V).
        self.inverted_v = inverted_v


#: Figure 5-8 (a), grid A: links at every floor (Tables 5-11 and 5-20).
INVERTED_V = Frame(
    "V",
    0.0,
    beams=("W10X68", "W10X68", "W10X68", "BU13X53", "BU9X34", "BU9X34"),
    links=(48.0, 48.0, 48.0, 64.0, 42.0, 42.0),
    braces=("W10X77", "W10X77", "W10X77", "W10X54", "W10X45", "W10X45"),
    inverted_v=(True,) * 6,
    grid=("A2", "A3"),
    title="the inverted-V EBF on grid A",
)
#: Figure 5-8 (b), grid 1: links at the 2nd, 4th and 6th floors.
TWO_STOREY_X = Frame(
    "X",
    0.0,
    beams=("W18X86", "W16X26", "W18X86", "W16X26", "BU12X37", "W16X26"),
    links=(50.0, 0.0, 50.0, 0.0, 42.0, 0.0),
    braces=("W10X68", "W10X68", "W10X68", "W10X54", "W10X45", "W10X45"),
    inverted_v=(True, False, True, False, True, False),
    grid=("1C", "1D"),
    title="the two-storey X EBF on grid 1",
)

SDS, SD1, S1, TL, R, IE, CD = 1.0, 0.6, 0.6, 12.0, 8.0, 1.0, 4.0
TA = 0.74  # s, 0.03 x 72^0.75 (Eq. 12.8-7, p. 150)
TMAX = 1.04  # s, Cu Ta = 1.4 x 0.74 (p. 150); the analysis periods exceed it

PINNED_END = EndRelease(released=("M3",))


def _built_up(name: str, sid: int) -> ElasticSection:
    d, tw, bf, tf = BUILT_UP[name]
    hw = d - 2.0 * tf
    area = 2.0 * bf * tf + hw * tw
    iz = (bf * d**3 - (bf - tw) * hw**3) / 12.0
    iy = (2.0 * tf * bf**3 + hw * tw**3) / 12.0
    j = (2.0 * bf * tf**3 + hw * tw**3) / 3.0
    section = ElasticSection(
        id=sid,
        name=name,
        E=E,
        G=G_SHEAR,
        A=portable(area),
        Iz=portable(iz),
        Iy=portable(iy),
        J=portable(j),
        shape=WideFlangeShape(d=d, bf=bf, tw=tw, tf=tf),
    )
    return with_shear_areas(section, 2)


def _section(name: str, sid: int) -> ElasticSection:
    if name in BUILT_UP:
        return _built_up(name, sid)
    return shape_to_elastic_section(
        get_shape(name),
        elastic_modulus=E,
        shear_modulus=G_SHEAR,
        section_id=sid,
        name=name,
        units=UnitSystem.US_IN_KIP,
        ndm=2,
        with_shear_areas=True,
    )


def build_frames(frame: Frame) -> Project:
    """One elevation with its mass, without loads or cases."""
    frames = (frame,)
    nodes: list[Node] = []
    elements: list[ElasticBeamColumn] = []
    shapes = sorted({*COLUMNS, *(s for f in frames for s in (*f.beams, *f.braces))})
    section_of = {shape: sid for sid, shape in enumerate(shapes, start=1)}

    def node(name: str, x_ft: float, z_ft: float, mass: float = 0.0, base: bool = False) -> int:
        m = portable(mass)
        nodes.append(
            Node(
                id=len(nodes) + 1,
                name=name,
                coords=(portable(x_ft * FT), 0.0, z_ft * FT),
                mass=(m, 0.0, m, 0.0, 0.0, 0.0),
                restraint=(True, False, True, False, False, False) if base else (False,) * 6,
            )
        )
        return len(nodes)

    def member(
        name: str, i: int, j: int, shape: str, pin_i: bool = False, pin_j: bool = False
    ) -> int:
        releases = FrameReleases(
            i=PINNED_END if pin_i else EndRelease(), j=PINNED_END if pin_j else EndRelease()
        )
        elements.append(
            ElasticBeamColumn(
                id=len(elements) + 1,
                name=name,
                nodes=(i, j),
                section_id=section_of[shape],
                releases=releases,
            )
        )
        return len(elements)

    for f in frames:
        left: list[int] = []
        right: list[int] = []
        # Link ends, (left, right), by floor index 1..6.
        link_ends: dict[int, tuple[int, int]] = {}
        for k, z in enumerate(Z_LEVELS):
            m = 0.0 if k == 0 else FLOOR_WEIGHTS[k - 1] / 2.0 / 2.0 / G
            fl = FLOOR_NAMES[k]
            left.append(node(f"{f.key}-L-{fl}", f.x0, z, m, base=k == 0))
            right.append(node(f"{f.key}-R-{fl}", f.x0 + BAY, z, m, base=k == 0))
        for k in range(1, len(Z_LEVELS)):
            fl = FLOOR_NAMES[k]
            for side, col in (("L", left), ("R", right)):
                member(f"{f.key}-C{side}-{k}", col[k - 1], col[k], COLUMNS[k - 1])
            shape = f.beams[k - 1]
            e = f.links[k - 1]
            if e > 0.0:
                half = (BAY - e / FT) / 2.0
                a = node(f"{f.key}-LA-{fl}", f.x0 + half, Z_LEVELS[k])
                b = node(f"{f.key}-LB-{fl}", f.x0 + BAY - half, Z_LEVELS[k])
                link_ends[k] = (a, b)
                member(f"{f.key}-BO-{fl}a", left[k], a, shape)
                member(f"{f.key}-LINK-{fl}", a, b, shape)
                member(f"{f.key}-BO-{fl}b", b, right[k], shape)
            else:
                member(f"{f.key}-B-{fl}", left[k], right[k], shape)
        for s in range(1, len(Z_LEVELS)):
            shape = f.braces[s - 1]
            if f.inverted_v[s - 1]:
                a, b = link_ends[s]
                member(f"{f.key}-BR-{s}a", left[s - 1], a, shape, pin_i=True)
                member(f"{f.key}-BR-{s}b", right[s - 1], b, shape, pin_i=True)
            else:
                a, b = link_ends[s - 1]
                member(f"{f.key}-BR-{s}a", a, left[s], shape, pin_j=True)
                member(f"{f.key}-BR-{s}b", b, right[s], shape, pin_j=True)

    grid = CoordinateGridSystem(
        name="Global",
        grid=GridSystem(
            x_grid_lines=[
                GridLine(id=label, ordinate=x * FT)
                for label, x in zip(frame.grid, (frame.x0, frame.x0 + BAY), strict=True)
            ],
            z_grid_lines=make_grid_lines("Z", [z * FT for z in Z_LEVELS]),
        ),
    )
    return Project(
        meta=ProjectMeta(
            name=f"SEAOC 2012 IBC SSDM Vol. 4, Example 5: {frame.title}",
            description=f"SEAOC Vol. 4 Design Example 5: {frame.title}, as a 2D frame.",
            location="San Francisco, CA",
            units=UnitSystem.US_IN_KIP,
        ),
        ndm=2,
        ndf=3,
        coord_systems=[grid],
        storeys=storeys_from_grid(grid),
        nodes=nodes,
        sections=[_section(shape, sid) for shape, sid in section_of.items()],
        elements=elements,
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
    )


def elf_parameters() -> ElfParameters:
    return ElfParameters(
        code="asce7_16", period=TMAX, sds=SDS, sd1=SD1, r=R, importance=IE, tl=TL, s1=S1
    )


def seismic_pattern(project: Project) -> PlainLoadPattern:
    """0.52 Fi on the frame (Table 5-3), half at each column.

    The frame carries half the building's weight, so its ELF is half of Table
    5-1: Fi of the building is twice the frame's.
    """
    result = equivalent_lateral_forces(project, 0, elf_parameters())
    by_name = {n.name: n.id for n in project.nodes}
    loads = []
    for k, level in enumerate(result.levels, start=1):
        per_column = portable(FRAME_SHARE * 2.0 * level.force / 2.0)
        key = project.nodes[0].name.split("-")[0]
        for side in "LR":
            loads.append(
                NodalLoad(
                    node_id=by_name[f"{key}-{side}-{FLOOR_NAMES[k]}"],
                    forces=(per_column, 0.0, 0.0, 0.0, 0.0, 0.0),
                )
            )
    return PlainLoadPattern(id=1, name="EQ", time_series_id=1, nodal_loads=loads)


def build_frame(frame: Frame) -> Project:
    project = build_frames(frame)
    pattern = seismic_pattern(project)
    cases: list[StaticCase | ModalCase] = [
        StaticCase(id=1, name="EQ", pattern_ids=[1]),
        ModalCase(id=2, name="Modal", n_modes=2),
    ]
    design = DesignSettings(fy=50.0, fu=65.0, ry=1.1, sds=SDS, seismic_system="EBF")
    return project.model_copy(
        update={"load_patterns": [pattern], "analyses": cases, "design": design}
    )


def build_seaoc_v4_e5() -> Project:
    return build_frame(INVERTED_V)


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v4_e5()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
