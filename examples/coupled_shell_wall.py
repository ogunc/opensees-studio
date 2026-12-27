"""Coupled concrete wall of shells: piers and spandrels by label.

Run from the repository root:

    python examples/coupled_shell_wall.py

Produces ``examples/coupled_shell_wall.osmodel``: a five-storey wall 8.0 m long
and 0.25 m thick with a door 1.5 m x 2.2 m at each storey, off centre, modelled
with 0.5 m shells. The shells carry the labels P1 (3.0 m) and P2 (3.5 m) for the
piers and S1 for the five beams over the doors, so the results give the axial
force, shear and moment of each pier and spandrel in every storey.

- f'c = 28 MPa, Ec = 24 870 MPa; membrane and bending stiffness of the gross
  section, 24 kN/m3 for the self weight.
- Storeys of 3.2 m, the wall fixed at its base and held out of its plane at
  every floor, where the slabs are.
- Dead (self weight and 40 kN/m on each floor), live (12 kN/m) and earthquake
  EQ X (an inverted triangle of 900 kN) as static cases; three modes in the
  plane of the wall with 55 t per floor and a design spectrum (SDS 1.0, SD1
  0.6, R = 5) combined by CQC.
- Design → Concrete Walls: both piers as special walls (ACI 318-19 18.10) with
  eight φ25 at each end, and the beams S1 with two groups of four φ25 diagonals.
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opensees_studio.core import (
    ElasticMembranePlateSection,
    LinearTimeSeries,
    ModalCase,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    ResponseSpectrum,
    ResponseSpectrumCase,
    ShellMITC4Element,
    StaticCase,
    Storey,
    UnitSystem,
)
from opensees_studio.core.combinations import CombinationTerm, LoadCombination
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.design.wall_model import BarLine, CouplingBeam, WallPier, WallSection
from opensees_studio.services import load_project, save_project

STOREYS = 5
HEIGHT = 3.2
THICKNESS = 0.25
EC = 24.87e9  # Pa
GAMMA = 24.0e3  # N/m3
DOOR_HEIGHT = 2.2
#: Mesh lines along the wall (m): pier 1, the door, pier 2.
XS = tuple(0.5 * k for k in range(17))
DOOR = (3.0, 4.5)
#: Mesh lines within a storey (m from the floor below).
ZS = (0.0, 0.55, 1.1, 1.65, DOOR_HEIGHT, 2.7, HEIGHT)
DEAD_LINE, LIVE_LINE = 40.0e3, 12.0e3  # N/m on each floor
BASE_SHEAR = 900.0e3  # N
FLOOR_MASS = 55.0e3  # kg
SDS, SD1, R = 1.0, 0.6, 5.0


FC, FY = 28.0e6, 420.0e6  # Pa


def _design() -> DesignSettings:
    """Both piers and the beams over the doors, found by their labels."""

    def pier(label: str, length: float) -> WallPier:
        return WallPier(
            name=label,
            pier_label=label,
            section=WallSection(
                length=length,
                thickness=THICKNESS,
                cover=0.05,
                boundary_bar="φ25",
                boundary_lines=[BarLine(distance=d) for d in (0.05, 0.2, 0.35, 0.5)],
                web_bar="φ12",
                web_spacing=0.2,
                horizontal_bar="φ12",
                horizontal_spacing=0.2,
                tie="φ12",
                tie_spacing=0.08,
                tie_legs_long=6,
            ),
            fc=FC,
            fy=FY,
        )

    beam = CouplingBeam(
        name="S1",
        spandrel_label="S1",
        height=HEIGHT - DOOR_HEIGHT,
        width=THICKNESS,
        clear_length=DOOR[1] - DOOR[0],
        fc=FC,
        fy=FY,
        cover=0.04,
        diagonal_bar="φ25",
        diagonal_offset=0.15,
        tie="φ12",
        tie_spacing=0.1,
        tie_legs_vertical=2,
        tie_legs_horizontal=10,
    )
    return DesignSettings(
        drift_amplification=5.0,
        concrete=ConcreteDesign(
            code="ACI 318-19",
            walls=[pier("P1", DOOR[0]), pier("P2", XS[-1] - DOOR[1])],
            coupling_beams=[beam],
        ),
    )


def _label(x: float, dz: float) -> dict[str, str] | None:
    """The label of the shell centred at ``x`` and ``dz`` above its floor; None in the door."""
    if x < DOOR[0]:
        return {"pier": "P1"}
    if x > DOOR[1]:
        return {"pier": "P2"}
    return {"spandrel": "S1"} if dz > DOOR_HEIGHT else None


def build() -> Project:
    ids: dict[tuple[float, float], int] = {}
    nodes: list[Node] = []
    elements: list[ShellMITC4Element] = []

    def joint(x: float, z: float) -> int:
        key = (round(x, 6), round(z, 6))
        if key not in ids:
            ids[key] = len(ids) + 1
            floor = abs(key[1] / HEIGHT - round(key[1] / HEIGHT)) < 1e-6
            base = key[1] == 0.0
            restraint = (True,) * 6 if base else (False, floor, False, False, False, False)
            mass = FLOOR_MASS / len(XS) if floor and not base else 0.0
            nodes.append(
                Node(
                    id=ids[key],
                    coords=(key[0], 0.0, key[1]),
                    restraint=restraint,
                    mass=(round(mass, 9), 0.0, 0.0, 0.0, 0.0, 0.0),
                )
            )
        return ids[key]

    for storey in range(STOREYS):
        z0 = storey * HEIGHT
        for low, high in zip(ZS, ZS[1:], strict=False):
            for left, right in zip(XS, XS[1:], strict=False):
                labels = _label(0.5 * (left + right), 0.5 * (low + high))
                if labels is None:
                    continue
                corners = (
                    joint(left, z0 + low),
                    joint(right, z0 + low),
                    joint(right, z0 + high),
                    joint(left, z0 + high),
                )
                elements.append(
                    ShellMITC4Element(id=len(elements) + 1, nodes=corners, section_id=1, **labels)
                )

    def floor_line(storey: int, total: float, dof: int) -> list[NodalLoad]:
        """``total`` spread evenly along the wall at the top of ``storey`` (1-based)."""
        out = []
        for k, x in enumerate(XS):
            share = 0.5 if k in (0, len(XS) - 1) else 1.0
            forces = [0.0] * 6
            forces[dof] = round(total * share / (len(XS) - 1), 9)
            out.append(NodalLoad(node_id=joint(x, storey * HEIGHT), forces=tuple(forces)))
        return out

    length = XS[-1]
    levels = range(1, STOREYS + 1)
    weights = sum(levels)
    patterns = [
        PlainLoadPattern(
            id=1,
            name="DEAD",
            time_series_id=1,
            self_weight=1.0,
            nodal_loads=[n for s in levels for n in floor_line(s, -DEAD_LINE * length, 2)],
        ),
        PlainLoadPattern(
            id=2,
            name="LIVE",
            time_series_id=1,
            nodal_loads=[n for s in levels for n in floor_line(s, -LIVE_LINE * length, 2)],
        ),
        PlainLoadPattern(
            id=3,
            name="EQ X",
            time_series_id=1,
            nodal_loads=[n for s in levels for n in floor_line(s, BASE_SHEAR * s / weights, 0)],
        ),
    ]
    periods = (0.01, 0.12, 0.6, 0.8, 1.0, 1.5, 2.0, 3.0)
    accelerations = tuple(
        round(9.80665 / R * (0.4 * SDS if t == 0.01 else min(SDS, SD1 / t)), 9) for t in periods
    )
    combinations = [
        LoadCombination(
            id=k,
            name=name,
            terms=[CombinationTerm(ref_id=case, factor=factor) for case, factor in terms],
        )
        for k, (name, terms) in enumerate(
            (
                ("1.4D", ((1, 1.4),)),
                ("1.2D + 1.6L", ((1, 1.2), (2, 1.6))),
                ("1.4D + 0.5L + EQ X", ((1, 1.4), (2, 0.5), (3, 1.0))),
                ("1.4D + 0.5L - EQ X", ((1, 1.4), (2, 0.5), (3, -1.0))),
                ("0.7D + EQ X", ((1, 0.7), (3, 1.0))),
                ("0.7D - EQ X", ((1, 0.7), (3, -1.0))),
                ("1.4D + 0.5L + SPECTRUM X", ((1, 1.4), (2, 0.5), (5, 1.0))),
                ("0.7D + SPECTRUM X", ((1, 0.7), (5, 1.0))),
            ),
            start=1,
        )
    ]
    return Project(
        meta=ProjectMeta(name="Coupled wall of shells", units=UnitSystem.SI_M_N),
        ndm=3,
        ndf=6,
        nodes=nodes,
        sections=[
            ElasticMembranePlateSection(
                id=1, name="Wall 25 cm", E=EC, nu=0.2, h=THICKNESS, unit_weight=GAMMA
            )
        ],
        elements=elements,
        storeys=[Storey(id=s, name=f"Story{s}", elevation=round(s * HEIGHT, 6)) for s in levels],
        time_series=[LinearTimeSeries(id=1, name="Linear")],
        load_patterns=patterns,
        spectra=[
            ResponseSpectrum(
                id=1,
                name="Design spectrum / R",
                periods=periods,
                accelerations=accelerations,
                damping_ratio=0.05,
            )
        ],
        analyses=[
            StaticCase(id=1, name="DEAD", pattern_ids=[1]),
            StaticCase(id=2, name="LIVE", pattern_ids=[2]),
            StaticCase(id=3, name="EQ X", pattern_ids=[3]),
            ModalCase(id=4, name="MODAL", n_modes=3),
            ResponseSpectrumCase(
                id=5,
                name="SPECTRUM X",
                modal_case_id=4,
                spectrum_id=1,
                direction=1,
                combination="CQC",
            ),
        ],
        combinations=combinations,
        design=_design(),
    )


def main() -> None:
    project = build()
    project.validate_references()
    out_path = Path(__file__).with_suffix(".osmodel")
    save_project(project, out_path)
    print(f"Saved -> {out_path}")
    restored = load_project(out_path)
    assert restored.model_dump(by_alias=True) == project.model_dump(by_alias=True)
    print("Round-trip OK.")


if __name__ == "__main__":
    main()
