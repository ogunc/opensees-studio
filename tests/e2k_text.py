"""The hand-written ETABS text model the tests import, written at run time.

No file ETABS saved enters the repository, and no ``.e2k`` file is tracked at
all (``tests/unit/test_no_sap2000_files.py``): a test writes this text under its
``tmp_path``. Two storeys of four W14X90 columns, W18X35 beams, one HSS brace, a
rigid diaphragm on Story1, and point, frame and area loads.
"""

from __future__ import annotations

from pathlib import Path

TWO_STOREY = """$ File two_storey.e2k: a hand-written test model (not saved by ETABS)

$ PROGRAM INFORMATION
  PROGRAM  "ETABS"  VERSION "hand-written"

$ CONTROLS
  UNITS  "KIP"  "IN"  "F"

$ STORIES - IN SEQUENCE FROM TOP
  STORY "Story2"  HEIGHT 144
  STORY "Story1"  HEIGHT 168
  STORY "Base"  ELEV 0

$ GRIDS
  GRIDSYSTEM "G1"  TYPE "CARTESIAN"
  GRID "G1"  LABEL "A"  DIR "X"  COORD 0
  GRID "G1"  LABEL "B"  DIR "X"  COORD 300
  GRID "G1"  LABEL "1"  DIR "Y"  COORD 0
  GRID "G1"  LABEL "2"  DIR "Y"  COORD 240

$ DIAPHRAGM NAMES
  DIAPHRAGM "D1"  TYPE RIGID

$ MATERIAL PROPERTIES
  MATERIAL  "A992Fy50"  TYPE "Steel"  WEIGHTPERVOLUME 0.000283
  MATERIAL  "A992Fy50"  SYMTYPE "Isotropic"  E 29000  U 0.3  A 6.5E-06
  MATERIAL  "A992Fy50"  FY 50  FU 65

$ FRAME SECTIONS
  FRAMESECTION  "W14X90"  MATERIAL "A992Fy50"  SHAPE "I/Wide Flange"  D 14.02  B 14.52  TF 0.71  TW 0.44
  FRAMESECTION  "W18X35"  MATERIAL "A992Fy50"  SHAPE "I/Wide Flange"  D 17.7  B 6  TF 0.425  TW 0.3
  FRAMESECTION  "HSS6X6"  MATERIAL "A992Fy50"  SHAPE "Box/Tube"  D 6  B 6  TF 0.349  TW 0.349

$ POINT COORDINATES
  POINT "1"  0  0
  POINT "2"  300  0
  POINT "3"  300  240
  POINT "4"  0  240

$ LINE CONNECTIVITIES
  LINE  "C1"  COLUMN  "1"  "1"  1
  LINE  "C2"  COLUMN  "2"  "2"  1
  LINE  "C3"  COLUMN  "3"  "3"  1
  LINE  "C4"  COLUMN  "4"  "4"  1
  LINE  "B1"  BEAM  "1"  "2"  0
  LINE  "B2"  BEAM  "2"  "3"  0
  LINE  "B3"  BEAM  "3"  "4"  0
  LINE  "B4"  BEAM  "4"  "1"  0
  LINE  "D1"  BRACE  "1"  "2"  1

$ AREA CONNECTIVITIES
  AREA "F1"  FLOOR  4  "1"  "2"  "3"  "4"  0  0  0  0

$ POINT ASSIGNS
  POINTASSIGN  "1"  "Base"  RESTRAINT "UX UY UZ RX RY RZ"
  POINTASSIGN  "2"  "Base"  RESTRAINT "UX UY UZ RX RY RZ"
  POINTASSIGN  "3"  "Base"  RESTRAINT "UX UY UZ RX RY RZ"
  POINTASSIGN  "4"  "Base"  RESTRAINT "UX UY UZ RX RY RZ"
  POINTASSIGN  "1"  "Story1"  DIAPH "D1"
  POINTASSIGN  "2"  "Story1"  DIAPH "D1"
  POINTASSIGN  "3"  "Story1"  DIAPH "D1"
  POINTASSIGN  "4"  "Story1"  DIAPH "D1"

$ LINE ASSIGNS
  LINEASSIGN  "C1"  "Story1"  SECTION "W14X90"
  LINEASSIGN  "C2"  "Story1"  SECTION "W14X90"  ANG 90
  LINEASSIGN  "C3"  "Story1"  SECTION "W14X90"
  LINEASSIGN  "C4"  "Story1"  SECTION "W14X90"
  LINEASSIGN  "C1"  "Story2"  SECTION "W14X90"
  LINEASSIGN  "C2"  "Story2"  SECTION "W14X90"
  LINEASSIGN  "C3"  "Story2"  SECTION "W14X90"
  LINEASSIGN  "C4"  "Story2"  SECTION "W14X90"
  LINEASSIGN  "B1"  "Story1"  SECTION "W18X35"
  LINEASSIGN  "B2"  "Story1"  SECTION "W18X35"
  LINEASSIGN  "B3"  "Story1"  SECTION "W18X35"
  LINEASSIGN  "B4"  "Story1"  SECTION "W18X35"
  LINEASSIGN  "B1"  "Story2"  SECTION "W18X35"
  LINEASSIGN  "B2"  "Story2"  SECTION "W18X35"  RELEASE "M3I M3J"
  LINEASSIGN  "B3"  "Story2"  SECTION "W18X35"
  LINEASSIGN  "B4"  "Story2"  SECTION "W18X35"
  LINEASSIGN  "D1"  "Story1"  SECTION "HSS6X6"  RELEASE "TI M2I M3I M2J M3J"

$ LOAD PATTERNS
  LOADPATTERN "Dead"  TYPE  "Dead"  SELFWEIGHT  0
  LOADPATTERN "Live"  TYPE  "Live"  SELFWEIGHT  0
  LOADPATTERN "EQX"  TYPE  "Seismic"  SELFWEIGHT  0

$ POINT OBJECT LOADS
  POINTLOAD  "3"  "Story2"  TYPE "FORCE"  LC "EQX"  FX 20
  POINTLOAD  "3"  "Story1"  TYPE "FORCE"  LC "EQX"  FX 10
  POINTLOAD  "1"  "Story2"  TYPE "FORCE"  LC "Dead"  FZ -5

$ FRAME OBJECT LOADS
  LINELOAD  "B1"  "Story1"  TYPE "UNIFF"  DIR "GRAV"  LC "Dead"  FVAL 0.1
  LINELOAD  "B2"  "Story2"  TYPE "TRAPF"  DIR "GRAV"  LC "Live"  FSTART 0.05  FEND 0.15  RDSTART 0  RDEND 1
  LINELOAD  "B3"  "Story1"  TYPE "POINTF"  DIR "GRAV"  LC "Live"  FVAL 12  RDIST 0.5

$ SHELL OBJECT LOADS
  SHELLUNIFORMLOAD "F1"  "Story1"  DIR "GRAV"  LC "Live"  FVAL 0.0003

$ LOAD CASES
  LOADCASE "Dead"  TYPE  "Linear Static"  INITCOND  "PRESET"
  LOADCASE "Dead"  LOADPAT  "Dead"  SF  1
  LOADCASE "Live"  TYPE  "Linear Static"  INITCOND  "PRESET"
  LOADCASE "Live"  LOADPAT  "Live"  SF  1
  LOADCASE "EQX"  TYPE  "Linear Static"  INITCOND  "PRESET"
  LOADCASE "EQX"  LOADPAT  "EQX"  SF  1

$ LOAD COMBINATIONS
  COMBO "1.2D+1.6L"  TYPE "Linear Add"
  COMBO "1.2D+1.6L"  LOADCASE "Dead"  SF 1.2
  COMBO "1.2D+1.6L"  LOADCASE "Live"  SF 1.6

  END
"""


def write_two_storey(directory: Path) -> Path:
    """Write :data:`TWO_STOREY` as ``two_storey.e2k`` in ``directory``; its path."""
    path = directory / "two_storey.e2k"
    path.write_text(TWO_STOREY, encoding="utf-8")
    return path
