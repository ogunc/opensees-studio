"""SEAOC 2012 IBC SSDM Vol. 4, Design Example 5: the two-storey X eccentrically braced frame.

Run from the repository root:

    python examples/seaoc_v4_e5_ebf_x.py

Produces ``examples/seaoc_v4_e5_ebf_x.osmodel``: the EBF on grid 1 (links at the
2nd, 4th and 6th floors), built as ``seaoc_v4_e5_ebf.py`` builds the inverted V;
that script's docstring lists the data taken from the manual.
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import Project
from opensees_studio.services import load_project, save_project

if __package__:
    from .seaoc_v4_e5_ebf import TWO_STOREY_X, build_frame
else:
    from seaoc_v4_e5_ebf import TWO_STOREY_X, build_frame


def build_seaoc_v4_e5_x() -> Project:
    return build_frame(TWO_STOREY_X)


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v4_e5_x()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
