# Files from outside the application

The importers are audited against files other programs wrote
(`tests/integration/test_outside_files.py`). Only files whose licence allows it are
kept here; the rest were read during the audit (slice 26) and are represented by small
files of our own that reproduce the construct that broke.

| File | Source | Licence |
|---|---|---|
| `Building-Structural-IFC4.ifc` | buildingSMART International, [Sample-Test-Files](https://github.com/buildingSMART/Sample-Test-Files), `IFC 4.0.2.1 (IFC 4 ADD2 TC1)/Simple-Scene/Building-Structural.ifc` | CC BY 4.0, (C) buildingSMART International Ltd. |
| `model_default_ndf.tcl` | written here; reproduces `model Basic -ndm 2` of the OpenSees repository's `EXAMPLES/verification/PortalFrame2d.tcl` | this repository's |
| `lists_and_fix_lines.tcl` | written here; reproduces the `lindex`, `lappend`, `llength` and `fixY` of `EXAMPLES/verification/PlanarShearWall.tcl` and `PortalFrame2d.tcl` | this repository's |
| `stops_at_a_line.tcl` | written here | this repository's |

The OpenSees examples themselves (158 Tcl scripts of `EXAMPLES/`) are licensed by The
Regents of the University of California for non-commercial use only, so none is copied
here. No SAP2000 export is kept either (see CLAUDE.md): the S2K inputs of the audit are
written by the test from the application's own export.
