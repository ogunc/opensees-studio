"""SEAOC 2012 IBC SSDM Vol. 4, Design Example 6: BF-1 without the critical panel's braces.

Run from the repository root:

    python examples/seaoc_v4_e6_ocbf_cantilever.py

Produces ``examples/seaoc_v4_e6_ocbf_cantilever.osmodel``: braced frame BF-1
with the braces of the critical (top) panel taken out, the analysis of p. 205
(Figure 6-9), where the columns cantilever above the middle panel. Built as
``seaoc_v4_e6_ocbf.py`` builds the frame as designed; that script's docstring
lists the data taken from the manual.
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
    from .seaoc_v4_e6_ocbf import CRITICAL_PANEL_OUT, build_frame
else:
    from seaoc_v4_e6_ocbf import CRITICAL_PANEL_OUT, build_frame


def build_seaoc_v4_e6_cantilever() -> Project:
    return build_frame(CRITICAL_PANEL_OUT)


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v4_e6_cantilever()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
