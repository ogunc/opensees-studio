"""SEAOC 2012 IBC SSDM Vol. 4, Design Example 9: buckling-restrained braced frame column base plate.

Run from the repository root:

    python examples/seaoc_v4_e9_brbf_base.py

Produces ``examples/seaoc_v4_e9_brbf_base.osmodel``: a W14x211 column pinned
at its base and held laterally at the top by the frame, with the base plate of
Example 9 saved in Design → Base Plates, built by
``seaoc_v4_e8_smf_base.build_column_base`` (see that script).

Demands of Table 9-1 (p. 286): uplift 802 kips (0.7D - E with the BRB adjusted
strengths) and compression 1656 kips. Plate 28 x 22 x 2 1/2 in A572 Gr. 50
(p. 287), six 1 1/2 in F1554 Gr. 105 rods, three in each row at f = 10 in
(p. 292), on a 12 ft square footing 3 ft deep (A2 / A1 = 4). The brace's
horizontal force goes to an HSS strut, not to the rods (p. 290), so the cases
have no shear.
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import Project
from opensees_studio.core.design.base_plate import BasePlateDesign
from opensees_studio.services import load_project, save_project

if __package__:
    from .seaoc_v4_e8_smf_base import PINNED, ColumnBaseSpec, build_column_base
else:
    from seaoc_v4_e8_smf_base import PINNED, ColumnBaseSpec, build_column_base

BRBF_BASE = ColumnBaseSpec(
    title="Example 9: BRBF column base plate",
    base=PINNED,
    top=(True, False, False, False, False, False),
    cases=(("0.7D - E", -802.0, 0.0, 0.0), ("1.4D + 0.5L + E", 1656.0, 0.0, 0.0)),
    plate=BasePlateDesign(
        node_id=1,
        n_length=28.0,
        b_width=22.0,
        tp=2.5,
        plate_grade="A572-50",
        fc=4.0,
        a2_ratio=4.0,
        rod_diameter=1.5,
        rod_grade="F1554-105",
        rods_total=6,
        rods_tension=3,
        rod_offset=10.0,
        rod_spacing=7.0,
        edge_distance=60.0,
        embedment=30.0,
    ),
)


def build_brbf_base() -> Project:
    return build_column_base(BRBF_BASE)


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_brbf_base()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
