"""SEAOC 2012 IBC SSDM Vol. 3, Design Example 6: third-floor concrete diaphragm with an opening.

Run from the repository root:

    python examples/seaoc_v3_e6_diaphragm.py

Produces ``examples/seaoc_v3_e6_diaphragm.osmodel``: the semi-rigid model of the
third-floor slab of the example (Section 6.2, Case 3 of the manual), a 7¼ in
flat slab of 4000 psi concrete with the large opening, as ``ShellMITC4``
elements in its own horizontal plane.

Data of the manual (page numbers of Vol. 3):

- plan 138'-6" (east-west, grid lines 1-8) by 49'-10" (north-south, A-D),
  grid spacing 12'-6", 4 @ 24'-0", 30'-0" along X and 21'-10", 13'-0",
  15'-0" from A to D (Figure 6-1, p. 191);
- third floor at 35.49 ft above the base (Table 6-1, p. 197);
- opening between grid lines 3 and 5 and from A to B, 48 ft by 21.83 ft
  (Figures 6-9 and 6-13, pp. 202 and 205);
- shear walls along A from 1 to 3 and from 6 to 8 where the slab meets them,
  and along D from 1 to 3 and from 6 to 8 (D: 36.5 + 30 = 66.5 ft, p. 209;
  Figure 6-9);
- slab modelled with its full thickness, no stiffness modifier, out-of-plane
  displacements restrained (p. 213);
- east-west earthquake with the mass displaced +5 percent: the walls on A and
  D take RA = 256 kips and RD = 158 kips at the third floor, i.e. the
  trapezoidal load w1 = 14.21 klf at A to w2 = 2.41 klf at D of the beam
  model (pp. 202-203).

Assumptions where the manual is silent (it used the whole ETABS building):

- E = 57,000 √f'c = 3605 ksi, ν = 0.2;
- the walls are rigid line supports in the direction of the load (Ux = 0 at
  every slab joint on a wall), and one joint on D is held in Y; the N-S walls
  on 1 and 8 are left out, so the wall reactions follow the beam model of
  p. 203 by statics;
- the inertial load is the beam model's w(y) spread over the slab present at
  that y (138.5 ft, or 90.5 ft beside the opening), so its total and its
  resultant are the ones of the manual's building (414 kips, 256 / 158).

The section cuts are the ones of Figure 6-23 (p. 214): the chord strips 6 ft
wide at grid lines 1 and 8 and 4 ft wide beside the opening at 3 and 5, cut
at 22 ft and 21.5 ft from A; plus a strip at 1 between B and D at grid line
C (p. 216). ``docs/validation/seaoc.md`` compares them with the manual.
"""

from __future__ import annotations

import itertools
import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import (
    CoordinateGridSystem,
    ElasticMembranePlateSection,
    GridLine,
    GridSystem,
    Group,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    SectionCut,
    ShellMITC4Element,
    StaticCase,
    UnitSystem,
)
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

#: Grid lines (ft): 1-8 along X (east-west), A-D along Y (Figure 6-1).
X_GRID = {"1": 0.0, "2": 12.5, "3": 36.5, "4": 60.5, "5": 84.5, "6": 108.5, "8": 138.5}
Y_GRID = {"A": 0.0, "B": 21.0 + 10.0 / 12.0, "C": 34.0 + 10.0 / 12.0, "D": 49.0 + 10.0 / 12.0}
LENGTH = X_GRID["8"]
DEPTH = Y_GRID["D"]
ELEVATION = 35.49  # ft, third floor (Table 6-1)
THICKNESS = 7.25 / 12.0  # ft
E = 57.0 * 4000.0**0.5 * 144.0  # ksf (3605 ksi)
NU = 0.2
#: Opening: x from 3 to 5, y from A to B.
OPENING = (X_GRID["3"], X_GRID["5"], Y_GRID["A"], Y_GRID["B"])
#: Shear walls in the direction of the load: (y, x from, x to).
WALLS = (
    (Y_GRID["A"], X_GRID["1"], X_GRID["3"]),
    (Y_GRID["A"], X_GRID["6"], X_GRID["8"]),
    (Y_GRID["D"], X_GRID["1"], X_GRID["3"]),
    (Y_GRID["D"], X_GRID["6"], X_GRID["8"]),
)
#: Beam model of p. 203 (klf): with the opening (Section 3.1) and without it
#: (Section 6.1, Case 2: RA = 298 kips, RD = 164 kips).
W_OPENING = (14.21, 2.41)
W_SOLID = (17.339, 1.204)
#: Section cuts (name, y of the cut, x from, x to): Figure 6-23 and p. 216.
CUTS = (
    ("1-1", 22.0, 0.0, 6.0),
    ("2-2", 21.5, X_GRID["3"] - 4.0, X_GRID["3"]),
    ("3-3", 21.5, X_GRID["5"], X_GRID["5"] + 4.0),
    ("4-4", 22.0, LENGTH - 6.0, LENGTH),
    ("1/C", Y_GRID["C"], 0.0, 6.0),
    ("1-1 at 30 ft", 30.0, 0.0, 6.0),
)
#: Largest element side (ft). The cut forces change by less than 1 % from 4 ft
#: to 2 ft and 1 ft elements.
MESH = 4.0


def _stations(fixed: list[float], extra: list[float]) -> list[float]:
    """Mesh lines: every fixed ordinate, ``extra`` ones, and at most ``MESH`` in between."""
    points = sorted(set(fixed) | set(extra))
    out = [points[0]]
    for a, b in itertools.pairwise(points):
        n = max(1, int(-(-(b - a) // MESH)))
        out.extend(a + (b - a) * k / n for k in range(1, n + 1))
    return [round(v, 6) for v in out]


def _in_opening(xc: float, yc: float, opening: bool) -> bool:
    x0, x1, y0, y1 = OPENING
    return opening and x0 < xc < x1 and y0 < yc < y1


def build_diaphragm(*, opening: bool = True) -> Project:
    xs = _stations(list(X_GRID.values()), [6.0, 32.5, 88.5, LENGTH - 6.0])
    ys = _stations(list(Y_GRID.values()), [c[1] for c in CUTS])
    w1, w2 = W_OPENING if opening else W_SOLID

    cells = [
        (i, j)
        for j in range(len(ys) - 1)
        for i in range(len(xs) - 1)
        if not _in_opening((xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2, opening)
    ]
    used = {(i + di, j + dj) for i, j in cells for di in (0, 1) for dj in (0, 1)}
    on_wall = {
        (i, j)
        for i, j in used
        for y, x0, x1 in WALLS
        if abs(ys[j] - y) < 1e-6 and x0 - 1e-6 <= xs[i] <= x1 + 1e-6
    }
    y_hold = (min(range(len(xs)), key=lambda i: abs(xs[i] - LENGTH / 2)), len(ys) - 1)
    node_id: dict[tuple[int, int], int] = {}
    nodes: list[Node] = []
    for j in range(len(ys)):
        for i in range(len(xs)):
            if (i, j) not in used:
                continue
            node_id[(i, j)] = len(nodes) + 1
            nodes.append(
                Node(
                    id=len(nodes) + 1,
                    coords=(xs[i], ys[j], ELEVATION),
                    restraint=((i, j) in on_wall, (i, j) == y_hold, True, True, True, False),
                )
            )
    elements = [
        ShellMITC4Element(
            id=k,
            nodes=(
                node_id[(i, j)],
                node_id[(i + 1, j)],
                node_id[(i + 1, j + 1)],
                node_id[(i, j + 1)],
            ),
            section_id=1,
        )
        for k, (i, j) in enumerate(cells, start=1)
    ]
    cell_of = {(i, j): k for k, (i, j) in enumerate(cells, start=1)}

    # The beam model's w(y) (klf) spread over the slab present at that y.
    def solid_length(yc: float) -> float:
        x0, x1, y0, y1 = OPENING
        return LENGTH - (x1 - x0 if opening and y0 < yc < y1 else 0.0)

    loads: dict[int, float] = {}
    for i, j in cells:
        yc = (ys[j] + ys[j + 1]) / 2
        w = w1 + (w2 - w1) * yc / DEPTH
        force = w / solid_length(yc) * (xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j])
        for corner in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)):
            loads[node_id[corner]] = loads.get(node_id[corner], 0.0) + force / 4.0
    pattern = PlainLoadPattern(
        id=1,
        name="EQ E-W +e",
        time_series_id=1,
        nodal_loads=[
            NodalLoad(node_id=n, forces=(-portable(f), 0.0, 0.0, 0.0, 0.0, 0.0))
            for n, f in sorted(loads.items())
        ],
    )

    groups: list[Group] = []
    cuts: list[SectionCut] = []
    for name, y, x0, x1 in CUTS:
        j = ys.index(round(y, 6))
        members = [
            cell_of[(i, j - 1)]
            for i in range(len(xs) - 1)
            if x0 - 1e-6 <= xs[i] and xs[i + 1] <= x1 + 1e-6 and (i, j - 1) in cell_of
        ]
        joints = [node_id[(i, j)] for i in range(len(xs)) if x0 - 1e-6 <= xs[i] <= x1 + 1e-6]
        gid = len(groups) + 1
        groups.append(Group(id=gid, name=f"Cut {name}", node_ids=joints, element_ids=members))
        cuts.append(SectionCut(id=gid, name=name, group_id=gid))

    grid = CoordinateGridSystem(
        name="Global",
        grid=GridSystem(
            x_grid_lines=[GridLine(id=k, ordinate=v) for k, v in X_GRID.items()],
            y_grid_lines=[GridLine(id=k, ordinate=v) for k, v in Y_GRID.items()],
            z_grid_lines=[GridLine(id="3rd", ordinate=ELEVATION)],
        ),
    )
    label = "with the opening" if opening else "without the opening"
    return Project(
        meta=ProjectMeta(
            name=f"SEAOC 2012 IBC SSDM Vol. 3, Example 6: third-floor diaphragm {label}",
            description=(
                "Semi-rigid model of the 7.25 in concrete slab of SEAOC Vol. 3 Design "
                f"Example 6, {label}, under the east-west earthquake (+5% e)."
            ),
            location="Pasadena, CA",
            units=UnitSystem.US_FT_KIP,
        ),
        ndm=3,
        ndf=6,
        coord_systems=[grid],
        nodes=nodes,
        sections=[
            ElasticMembranePlateSection(id=1, name='Slab 7.25"', E=portable(E), nu=NU, h=THICKNESS)
        ],
        elements=elements,
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
        load_patterns=[pattern],
        analyses=[StaticCase(id=1, name="EQ E-W +e", pattern_ids=[1])],
        groups=groups,
        section_cuts=cuts,
    )


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_diaphragm()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
