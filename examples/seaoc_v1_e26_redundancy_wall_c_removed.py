"""SEAOC 2012 IBC SSDM Vol. 1, Design Example 26 with wall C removed (ASCE 7 12.3.4.2 a).

Run from the repository root:

    python examples/seaoc_v1_e26_redundancy_wall_c_removed.py

Produces ``examples/seaoc_v1_e26_redundancy_wall_c_removed.osmodel``: the
building of ``examples/seaoc_v1_e26_redundancy.py`` (see its docstring for the
data and the assumptions) without wall C, as the example removes it to check
the loss of storey strength and the extreme torsional irregularity of Table
12.3-3 (pp. 69-71, Figure 26-2 b). Comparing the wall shears of the two
models gives the example's 37.5 % loss of strength by the elastic method, and
the storey checks of this one the torsion ratio with a wall missing.
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from examples.seaoc_v1_e26_redundancy import build_walls

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import Project
from opensees_studio.services import load_project, save_project


def build_seaoc_v1_e26_wall_c_removed() -> Project:
    return build_walls(without="C")


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v1_e26_wall_c_removed()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
