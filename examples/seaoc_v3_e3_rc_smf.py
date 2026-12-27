"""SEAOC 2012 IBC SSDM Vol. 3, Design Example 3: reinforced concrete special moment frame.

Run from the repository root:

    python examples/seaoc_v3_e3_rc_smf.py

Produces ``examples/seaoc_v3_e3_rc_smf.osmodel``: the 2D frame on line A of
the seven-storey office building of Volume 3, Design Example 3, as the example's
own computer model describes it (Figures 3-4 and 3-5, pp. 80-81), so its drifts
(Table 3-5) and member forces (Tables 3-7, 3-10 and 3-11) can be compared with
what the program computes. ``docs/validation/seaoc.md`` has the comparison and
``tests/integration/test_seaoc_v3_e3_rc_smf.py`` checks it. Only numbers and page
references of the manual are reproduced here, never its text or figures.

**Building** (pp. 71-74). 120 ft long frame, five bays of 24 ft (lines 1-6);
first storey 14 ft, six storeys of 12 ft above it (roof at 86 ft). SS = 1.5,
S1 = 0.60, Site Class D, Fa = 1.0, Fv = 1.5, so SDS = 1.0 and SD1 = 0.60
(p. 75); Ie = 1.0, R = 8, Ωo = 3, Cd = 5.5; f'c = 4000 psi, fy = 60 ksi.

**Frame model** (Figures 3-4 and 3-5, pp. 80-81). Joints N1-N48 and members
M1-M82 carry the numbers of the example's model: columns M1-M42 (M1-M7 on line
1, from the first storey up, then M8-M14 on line 2 and so on), grade beams
M43-M47 at the base, frame beams M48-M82 (five per floor from the second floor
up). Sizes (depth x width, in): corner columns 30x30, interior columns 36x30
(36 in the plane of the frame), grade beams 48x60, and the beams of Table 3-9
(p. 93): 40x24 at floors 2-4, 36x24 at floor 5, 34x18 at floors 6, 7 and the
roof. N1 is pinned and N2-N6 are restrained vertically only (the support
symbols of Figure 3-4), so the grade beams give the columns their fixity.
Cracked stiffness (p. 82, ACI 318-11 §10.10.4.1): 0.70 Ig on the columns and
0.35 Ig on the beams; the grade beams are taken as beams (0.35 Ig).

**What the example's analysis used, read from its own results.**

- *Beam sizes.* Figure 3-5 labels the beams 40x24 at floors 2-3, 34x24 at
  4-5 and 30x18 at 6-roof, but the drifts of Table 3-5 follow the designed
  sizes of Table 3-9: with the figure's labels the storey drifts of the
  fourth storey up come out 17 % to 42 % larger than the book's, with Table
  3-9's within 2 %. ``build_frame(beam_sizes="figure")`` builds the labels.
- *First-storey height.* In Tables 3-10 and 3-11 every first-storey column
  has (Mbottom + Mtop) / V = 15 ft (14 ft is the storey height of Table 3-5,
  12 ft above it, which the upper storeys do give), so the example's grade
  beam axis is 1 ft below the first floor: the model puts it there
  (``GRADE_BEAM_DROP``). At 0 the first-storey drift is 15 % smaller than the
  book's.

**Assumptions where the example is silent.** E = 57000 √f'c = 3605 ksi, no
shear deformation, centre-line members (the example models the joints "as
rigid", p. 82, without rigid end zones: with them the drifts would be 34 % to
42 % smaller than the book's). Gravity is only the beam loads of Table 3-3,
which include the self weight (p. 79), so the members carry no self weight.

**Loads.** ``DEAD`` and ``LIVE``: the uniform beam loads of Table 3-3 (dead
2100 plf at the roof, 2295 plf at floors 6-7, 2475 plf at floors 2-5; live
300 plf at the roof and 750 plf at the floors). ``EQ X``: the nodal forces of
Table 3-4 for a longitudinal frame (52 % of V = 1018 kips: 10 % of each storey
force on the end columns, 20 % on the four interior ones), pushing towards +X.
The column shears of Tables 3-10 and 3-11 add up, storey by storey, to 1.035
to 1.04 times those forces: the example's analysis carried about 3.6 % more
lateral load than Table 3-4 lists (1.04 applied once more on the 52 %).
Combinations of p. 75: ``1.4D + 0.5L ± EQ X`` (combination 5, Ev = 0.2 SDS D)
and ``0.7D ± EQ X`` (combination 7), ρ = 1.0 (p. 77).
"""

from __future__ import annotations

import math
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
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    StaticCase,
    UnitSystem,
    make_grid_lines,
)
from opensees_studio.core.combinations import CombinationTerm, LoadCombination
from opensees_studio.core.geometry.frame_options import FrameEndOffsets, FrameModifiers
from opensees_studio.core.loads import UniformElementLoad
from opensees_studio.core.storeys import storeys_from_grid
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

FT = 12.0  # in
#: Column lines 1-6, ft.
X_LINES = (0.0, 24.0, 48.0, 72.0, 96.0, 120.0)
#: Grade beam, floors 2-7 and the roof, ft (Table 3-5).
Z_LEVELS = (0.0, 14.0, 26.0, 38.0, 50.0, 62.0, 74.0, 86.0)
#: The grade beam axis 1 ft below the first floor: the example's first-storey
#: columns are 15 ft long in its analysis (Tables 3-10 and 3-11, see above).
GRADE_BEAM_DROP = 1.0
LEVEL_NAMES = ("1st", "2nd", "3rd", "4th", "5th", "6th", "7th", "Roof")
SDS = 1.0
SD1 = 0.60
FC = 4.0  # ksi
#: ACI 318-11 §8.5.1, 57000 √f'c psi; the example does not state E.
E = portable(57.0 * math.sqrt(FC * 1000.0))
G = portable(E / (2.0 * 1.2))
COLUMN_FACTOR = 0.70
BEAM_FACTOR = 0.35

#: (depth, width) in inches, Figure 3-5 (the analysis model).
CORNER_COLUMN = (30.0, 30.0)
INTERIOR_COLUMN = (36.0, 30.0)
GRADE_BEAM = (48.0, 60.0)
#: Beams of floors 2 to roof, Figure 3-5.
MODEL_BEAMS = ((40.0, 24.0),) * 2 + ((34.0, 24.0),) * 2 + ((30.0, 18.0),) * 3
#: Beams of floors 2 to roof as designed, Tables 3-7 and 3-9.
DESIGN_BEAMS = ((40.0, 24.0),) * 3 + ((36.0, 24.0),) + ((34.0, 18.0),) * 3

#: Table 3-3, kip/ft, floors 2 to roof.
BEAM_DEAD = (2.475, 2.475, 2.475, 2.475, 2.295, 2.295, 2.100)
BEAM_LIVE = (0.750, 0.750, 0.750, 0.750, 0.750, 0.750, 0.300)
#: Table 3-4, kips, floors 2 to roof: end column and interior column node forces.
END_FORCES = (1.7, 3.6, 5.7, 7.9, 9.5, 11.7, 12.8)
INTERIOR_FORCES = (3.5, 7.3, 11.4, 15.8, 18.9, 23.4, 25.6)

DEAD, LIVE, EQ = 1, 2, 3


def node_id(line: int, level: int) -> int:
    """N1-N48 of Figure 3-4: line 0-5 (1-6), level 0-7 (grade to roof)."""
    return level * len(X_LINES) + line + 1


def column_id(line: int, storey: int) -> int:
    """M1-M42 of Figure 3-4: storey 1-7."""
    return line * (len(Z_LEVELS) - 1) + storey


def beam_id(bay: int, level: int) -> int:
    """M43-M82 of Figure 3-4: level 0 (grade beams) to 7 (roof), bay 0-4."""
    return 43 + level * (len(X_LINES) - 1) + bay


def _section(sid: int, name: str, depth: float, width: float) -> ElasticSection:
    return ElasticSection(
        id=sid,
        name=name,
        E=E,
        A=depth * width,
        Iz=portable(width * depth**3 / 12.0),
        G=G,
    )


def build_frame(
    *,
    beam_sizes: str = "design",
    grade_beam_drop: float = GRADE_BEAM_DROP,
    rigid_zones: bool = False,
) -> Project:
    """The frame on line A.

    ``beam_sizes`` is "design" (Table 3-9, what the example's results come
    from) or "figure" (the labels of Figure 3-5); ``grade_beam_drop`` (ft) puts
    the grade beam axis below the first floor; ``rigid_zones`` adds rigid end
    zones of half the depth of the member framed into.
    """
    beams_by_level = MODEL_BEAMS if beam_sizes == "figure" else DESIGN_BEAMS
    sizes = sorted(
        {CORNER_COLUMN, INTERIOR_COLUMN, GRADE_BEAM, *beams_by_level}, key=lambda s: (-s[0], -s[1])
    )
    section_of = {s: sid for sid, s in enumerate(sizes, start=1)}

    nodes = []
    for k, z in enumerate(Z_LEVELS):
        for i, x in enumerate(X_LINES):
            restraint = (i == 0, False, True, False, False, False) if k == 0 else (False,) * 6
            nodes.append(
                Node(
                    id=node_id(i, k),
                    name=f"N{node_id(i, k)}",
                    coords=(x * FT, 0.0, (z - grade_beam_drop if k == 0 else z) * FT),
                    restraint=restraint,
                )
            )

    def depth_at(level: int) -> float:
        return GRADE_BEAM[0] if level == 0 else beams_by_level[level - 1][0]

    elements: list[ElasticBeamColumn] = []
    for i in range(len(X_LINES)):
        size = CORNER_COLUMN if i in (0, len(X_LINES) - 1) else INTERIOR_COLUMN
        for s in range(1, len(Z_LEVELS)):
            offsets = (
                FrameEndOffsets(length_i=depth_at(s - 1) / 2.0, length_j=depth_at(s) / 2.0)
                if rigid_zones
                else FrameEndOffsets()
            )
            elements.append(
                ElasticBeamColumn(
                    id=column_id(i, s),
                    name=f"M{column_id(i, s)}",
                    nodes=(node_id(i, s - 1), node_id(i, s)),
                    section_id=section_of[size],
                    modifiers=FrameModifiers(i33=COLUMN_FACTOR),
                    end_offsets=offsets,
                )
            )
    for k in range(len(Z_LEVELS)):
        size = GRADE_BEAM if k == 0 else beams_by_level[k - 1]
        for b in range(len(X_LINES) - 1):
            if rigid_zones:
                left = CORNER_COLUMN if b == 0 else INTERIOR_COLUMN
                right = CORNER_COLUMN if b == len(X_LINES) - 2 else INTERIOR_COLUMN
                offsets = FrameEndOffsets(length_i=left[0] / 2.0, length_j=right[0] / 2.0)
            else:
                offsets = FrameEndOffsets()
            elements.append(
                ElasticBeamColumn(
                    id=beam_id(b, k),
                    name=f"M{beam_id(b, k)}",
                    nodes=(node_id(b, k), node_id(b + 1, k)),
                    section_id=section_of[size],
                    modifiers=FrameModifiers(i33=BEAM_FACTOR),
                    end_offsets=offsets,
                )
            )
    elements.sort(key=lambda e: e.id)

    def gravity(pid: int, name: str, loads: tuple[float, ...]) -> PlainLoadPattern:
        return PlainLoadPattern(
            id=pid,
            name=name,
            time_series_id=1,
            element_loads=[
                UniformElementLoad(element_id=beam_id(b, k), wy=-portable(w / FT))
                for k, w in enumerate(loads, start=1)
                for b in range(len(X_LINES) - 1)
            ],
        )

    lateral = PlainLoadPattern(
        id=EQ,
        name="EQ X",
        time_series_id=1,
        nodal_loads=[
            NodalLoad(
                node_id=node_id(i, k),
                forces=(
                    end if i in (0, len(X_LINES) - 1) else interior,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                ),
            )
            for k, (end, interior) in enumerate(
                zip(END_FORCES, INTERIOR_FORCES, strict=True), start=1
            )
            for i in range(len(X_LINES))
        ],
    )
    cases = [
        StaticCase(id=DEAD, name="DEAD", pattern_ids=[DEAD]),
        StaticCase(id=LIVE, name="LIVE", pattern_ids=[LIVE]),
        StaticCase(id=EQ, name="EQ X", pattern_ids=[EQ]),
    ]

    def term(cid: int, factor: float) -> CombinationTerm:
        return CombinationTerm(ref_id=cid, factor=factor)

    combos = [
        LoadCombination(
            id=1, name="1.4D + 0.5L + EQ X", terms=[term(DEAD, 1.4), term(LIVE, 0.5), term(EQ, 1.0)]
        ),
        LoadCombination(
            id=2,
            name="1.4D + 0.5L - EQ X",
            terms=[term(DEAD, 1.4), term(LIVE, 0.5), term(EQ, -1.0)],
        ),
        LoadCombination(id=3, name="0.7D + EQ X", terms=[term(DEAD, 0.7), term(EQ, 1.0)]),
        LoadCombination(id=4, name="0.7D - EQ X", terms=[term(DEAD, 0.7), term(EQ, -1.0)]),
    ]
    grid = CoordinateGridSystem(
        name="Global",
        grid=GridSystem(
            x_grid_lines=[
                GridLine(id=str(n), ordinate=x * FT) for n, x in enumerate(X_LINES, start=1)
            ],
            z_grid_lines=make_grid_lines(
                "Z", [(z - grade_beam_drop if k == 0 else z) * FT for k, z in enumerate(Z_LEVELS)]
            ),
        ),
    )
    return Project(
        meta=ProjectMeta(
            name="SEAOC 2012 IBC SSDM Vol. 3, Example 3: RC special moment frame on line A",
            description=(
                "The seven-storey reinforced concrete special moment frame on line A of "
                "SEAOC Vol. 3 Design Example 3, as the example's 2D analysis model."
            ),
            units=UnitSystem.US_IN_KIP,
        ),
        ndm=2,
        ndf=3,
        coord_systems=[grid],
        storeys=storeys_from_grid(grid),
        nodes=nodes,
        sections=[
            _section(sid, f"CRECT{int(d)}X{int(b)}", d, b) for (d, b), sid in section_of.items()
        ],
        elements=elements,
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
        load_patterns=[
            gravity(DEAD, "DEAD", BEAM_DEAD),
            gravity(LIVE, "LIVE", BEAM_LIVE),
            lateral,
        ],
        analyses=cases,
        combinations=combos,
    )


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_frame()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
