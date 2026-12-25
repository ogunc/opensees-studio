"""Import an ETABS text file (``.e2k``) as a new project.

Written from the published description of the ETABS text format, by hand: no
file ETABS generated is in the repository, the same clean-room rule as
:mod:`services.sap2000_text`. The key names of the area, mass source,
function and case records were then checked against real models on the
user's own computer, locally, as the SAP2000 tables are; none was copied in.

An ``.e2k`` file is a list of sections, each opened by a ``$ NAME`` line, whose
records are a keyword followed by quoted names and ``KEY value`` pairs. What
sets it apart from SAP2000 text is that objects live in plan and are placed on
storeys: a ``POINT`` is an (X, Y) position, a ``LINE`` joins two points, and an
assignment (``POINTASSIGN``, ``LINEASSIGN``, a load) puts a copy of it on a
named storey. A column ``LINE "C1" COLUMN "1" "1" 1`` assigned to a storey runs
from point 1 one storey below (the last number) to point 1 at that storey; a
beam (``0``) has both ends on the storey.

The importer turns every placed object into the SAP2000 tables
:mod:`services.sap2000_text` reads (a joint per point and storey, named
``point@storey``; a frame per line and storey, named ``line@storey``) and lets
that translator build the project: units, materials, section shapes, local
axes, releases, loads, cases and combinations then behave exactly as in the
SAP2000 import. The storeys become the project's storeys and each storey's
diaphragm a rigid diaphragm.

An area is placed the same way (``AREA "W1" PANEL 4 "1" "6" "6" "1" 1 1 0 0``:
the point count, the points, and how many storeys below each point is). A wall
(``PANEL``) of four points becomes a SAP2000 shell area on its ``SHELLPROP``.
A floor (``FLOOR``) is not modelled: it is kept as a :class:`Floor` with its
outline, its uniform loads and its slab weight, and
:mod:`services.etabs_floors` hands those to the framed bays it covers once the
project exists; a floor's ``DIAPH`` takes every joint of its storey inside it.

Sections read: CONTROLS (units), STORIES, GRIDS, DIAPHRAGM NAMES, MATERIAL
PROPERTIES, FRAME SECTIONS, SHELL PROPERTIES (or WALL/SLAB/DECK PROPERTIES),
POINT COORDINATES, LINE CONNECTIVITIES, AREA CONNECTIVITIES, POINT ASSIGNS,
LINE ASSIGNS, AREA ASSIGNS, LOAD PATTERNS, POINT OBJECT LOADS, FRAME OBJECT
LOADS, SHELL (or AREA) OBJECT LOADS with SHELL UNIFORM LOAD SETS, MASS SOURCE,
FUNCTIONS (tabulated spectra), LOAD CASES (linear static, modal eigen,
response spectrum) and LOAD COMBINATIONS. Ramps, null areas, deck weights and
code spectra are counted and reported, not imported.
"""

from __future__ import annotations

import itertools
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from opensees_studio.core.aisc import AISCShape, load_shapes
from opensees_studio.core.analysis import StaticCase
from opensees_studio.core.sections.cold_formed import ColdFormedShape
from opensees_studio.core.sections.cold_formed import properties as cold_formed_properties
from opensees_studio.core.storeys import Storey
from opensees_studio.core.units import UnitSystem
from opensees_studio.services.etabs_floors import apply_floors
from opensees_studio.services.etabs_joints import hold_free_joints, vertical_support_note
from opensees_studio.services.etabs_labels import (
    direct_analysis_note,
    is_empty,
    keep_etabs_labels,
    keep_frames_whole,
)
from opensees_studio.services.etabs_pdelta import preset_p_delta
from opensees_studio.services.sap2000_text import S2kFile, S2kRow, Sap2000Import, s2k_to_project
from opensees_studio.services.sap2000_units import (
    LENGTH_UNITS,
    Sap2000TextError,
    parse_units,
    unit_scale,
)
from opensees_studio.services.text_files import decimal_comma_problem, decode_text


class EtabsTextError(RuntimeError):
    """The file is not an ETABS text file the importer can read."""


_SECTION = re.compile(r"^\$\s*(?P<name>.+?)\s*$")
#: ETABS' table export (File → Export → Tables to Text) and a model's sections.
_TABLE_EXPORT = re.compile(r'^\s*TABLE:\s+"', re.MULTILINE)
_ANY_SECTION = re.compile(r"^\s*\$", re.MULTILINE)
_TOKEN = re.compile(r'"[^"]*"|\S+')

#: ETABS frame section shapes, as the SAP2000 names the translator knows.
_SHAPES = {
    "I/WIDE FLANGE": "I/Wide Flange",
    "STEEL I/WIDE FLANGE": "I/Wide Flange",
    "BOX/TUBE": "Box/Tube",
    "STEEL TUBE": "Box/Tube",
    "PIPE": "Pipe",
    "STEEL PIPE": "Pipe",
    "CHANNEL": "Channel",
    "ANGLE": "Angle",
    "TEE": "Tee",
    "DOUBLE ANGLE": "Double Angle",
    "CONCRETE RECTANGULAR": "Rectangular",
    "RECTANGULAR": "Rectangular",
    "CONCRETE CIRCLE": "Circle",
    "CIRCLE": "Circle",
    "STEEL ROD": "Circle",
    "STEEL CHANNEL": "Channel",
    "STEEL ANGLE": "Angle",
    "STEEL TEE": "Tee",
    "STEEL DOUBLE ANGLE": "Double Angle",
    "STEEL BOX": "Box/Tube",
    "ROD": "Circle",
    "COLD FORMED C": "General",
    "GENERAL": "General",
}

#: Shapes whose properties the SAP2000 translator computes from the dimensions.
_FROM_DIMENSIONS = frozenset({"I/Wide Flange", "Box/Tube", "Pipe", "Rectangular"})

#: ETABS section dimensions → SAP2000 field names.
_SECTION_KEYS = {
    "D": "t3",
    "B": "t2",
    "TF": "tf",
    "TW": "tw",
    "T2B": "t2b",
    "TFB": "tfb",
    "AREA": "Area",
    "AS2": "AS2",
    "AS3": "AS3",
    "I33": "I33",
    "I22": "I22",
    "J": "TorsConst",
}

_PATTERN_TYPES = {
    "DEAD": "Dead",
    "SUPER DEAD": "Super Dead",
    "LIVE": "Live",
    "REDUCIBLE LIVE": "Live",
    "ROOF LIVE": "Roof Live",
    "SEISMIC": "Quake",
    "QUAKE": "Quake",
    "WIND": "Wind",
    "SNOW": "Snow",
}

#: Joints closer than this (in metres) become one, as ETABS joins them: a post
#: drawn 2 or 3 mm off its beam is otherwise a loose member in OpenSees.
MERGE_JOINT_METRES = 0.005

#: Pattern types whose loads ETABS usually generates (automatic lateral loads).
_LATERAL_TYPES = frozenset({"SEISMIC", "QUAKE", "WIND", "NOTIONAL"})

#: The solver of an imported static case: an ETABS model has thousands of joints
#: and released members, where BandGeneral takes minutes per case.
IMPORTED_SYSTEM = "UmfPack"

#: A load direction: (coordinate system, SAP2000 Dir).
_DIRECTIONS = {
    "GRAV": ("GLOBAL", "Gravity"),
    "GRAVITY": ("GLOBAL", "Gravity"),
    "X": ("GLOBAL", "X"),
    "Y": ("GLOBAL", "Y"),
    "Z": ("GLOBAL", "Z"),
    "1": ("Local", "1"),
    "2": ("Local", "2"),
    "3": ("Local", "3"),
}

_TYPED = {"LINE", "AREA"}
_RESTRAINTS = ("UX", "UY", "UZ", "RX", "RY", "RZ")
_RELEASES = ("PI", "V2I", "V3I", "TI", "M2I", "M3I", "PJ", "V2J", "V3J", "TJ", "M2J", "M3J")


@dataclass
class E2kRecord:
    """One record: its keyword, quoted names in order, ``KEY value`` pairs and line."""

    keyword: str
    names: list[str]
    values: dict[str, str]
    numbers: list[str]
    line: int
    kind: str = ""
    #: Every ``KEY value`` pair in order, repeated keys included (a function's points).
    pairs: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class E2kFile:
    """An ETABS text file, split into sections of records."""

    path: Path
    sections: dict[str, list[E2kRecord]]

    def records(self, section: str, keyword: str | None = None) -> list[E2kRecord]:
        found = []
        for name, records in self.sections.items():
            if name.startswith(section):
                found += [r for r in records if keyword is None or r.keyword == keyword]
        return found


def _record(line: str, number: int) -> E2kRecord | None:
    tokens = _TOKEN.findall(line)
    if not tokens:
        return None
    keyword = tokens[0].upper()
    names: list[str] = []
    values: dict[str, str] = {}
    numbers: list[str] = []
    pairs: list[tuple[str, str]] = []
    kind = ""
    i = 1
    while i < len(tokens):
        token = tokens[i]
        if keyword in _TYPED and not kind and names and not token.startswith('"'):
            kind = token.upper()  # LINE "C1" COLUMN ...: the object's type
        elif token.startswith('"'):
            names.append(token.strip('"'))
        elif re.fullmatch(r"[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?", token):
            numbers.append(token)
        elif i + 1 < len(tokens):
            values[token.upper()] = tokens[i + 1].strip('"')
            pairs.append((token.upper(), tokens[i + 1].strip('"')))
            i += 1
        i += 1
    return E2kRecord(keyword, names, values, numbers, number, kind, pairs)


def parse_e2k(text: str, path: Path | str = "model.e2k") -> E2kFile:
    """Split ETABS text into sections of records."""
    if _TABLE_EXPORT.search(text) and not _ANY_SECTION.search(text):
        raise EtabsTextError(
            f"{Path(path).name} is a table export of ETABS (TABLE: lines), not a model. "
            "In ETABS use File → Export → ETABS .e2k Text File to write the model."
        )
    sections: dict[str, list[E2kRecord]] = {}
    current: list[E2kRecord] | None = None
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        match = _SECTION.match(line)
        if match:
            current = sections.setdefault(" ".join(match["name"].upper().split()), [])
            continue
        if current is None or line.startswith(";"):
            continue
        if (comma := decimal_comma_problem(line)) is not None:
            raise EtabsTextError(f"{Path(path).name}, line {number}: {comma}")
        record = _record(line, number)
        if record is not None:
            current.append(record)
    if not sections:
        raise EtabsTextError(f"{Path(path).name} has no ETABS section (no '$ ...' line).")
    return E2kFile(path=Path(path), sections=sections)


def read_e2k(path: str | Path) -> E2kFile:
    """Read ``path`` and split it into sections."""
    source = Path(path)
    if not source.is_file():
        raise EtabsTextError(f"No such file: {source}")
    return parse_e2k(decode_text(source.read_bytes()), source)


@dataclass
class EtabsImport:
    """What the import made: the project (through the SAP2000 translator) and notes."""

    result: Sap2000Import
    storeys: list[Storey]
    notes: list[str] = field(default_factory=list)
    dropped: Counter[str] = field(default_factory=Counter)

    @property
    def project(self):  # type: ignore[no-untyped-def]
        return self.result.project

    @property
    def source_units(self) -> str:
        return self.result.source_units

    def summary(self) -> str:
        return f"{len(self.storeys)} storeys, {self.result.summary()}"


_MESH_KEYS = ("AUTOMESH", "MESHATINTERSECTIONS", "MESHATJOINTS")

#: The rigid diaphragm a floor without ``DIAPH`` gets, one per storey.
FLOOR_DIAPHRAGM = "Floor plane"


@dataclass
class Floor:
    """A floor object placed on a storey: its outline in plan and what it carries.

    Lengths and loads are in the file's units; :mod:`services.etabs_floors` hands
    them to the frames around the floor once the project exists.
    """

    name: str
    storey: str
    outline: list[tuple[float, float]]
    #: Weight per area of the slab itself (thickness times unit weight), or 0.
    self_weight: float = 0.0
    diaphragm: str = ""
    #: (load pattern, load per area acting downward).
    loads: list[tuple[str, float]] = field(default_factory=list)

    @property
    def tolerance(self) -> float:
        xs = [x for x, _ in self.outline]
        ys = [y for _, y in self.outline]
        return 1e-6 * max(max(xs) - min(xs), max(ys) - min(ys), 1e-12)


@dataclass
class MassSourceSpec:
    """The file's mass source: element self mass, and load patterns with factors."""

    name: str
    elements: bool = True
    vertical: bool = False
    #: Whether the patterns count; None when the file does not say (they count).
    loads: bool | None = None
    patterns: list[tuple[str, float]] = field(default_factory=list)

    @property
    def counted_patterns(self) -> list[tuple[str, float]]:
        return self.patterns if self.loads is not False else []


def inside(point: tuple[float, float], outline: list[tuple[float, float]], tol: float) -> bool:
    """Whether ``point`` lies inside the polygon ``outline`` or on its edges."""
    x, y = point
    n = len(outline)
    for k in range(n):
        (x1, y1), (x2, y2) = outline[k], outline[(k + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        length2 = dx * dx + dy * dy
        t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / length2))
        if math.hypot(x - (x1 + t * dx), y - (y1 + t * dy)) <= tol:
            return True
    crossings = 0
    for k in range(n):
        (x1, y1), (x2, y2) = outline[k], outline[(k + 1) % n]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            crossings += 1
    return crossings % 2 == 1


#: AISC families as the SAP2000 shapes the translator draws.
_LIBRARY_SHAPES = {
    "W": "I/Wide Flange",
    "HP": "I/Wide Flange",
    "M": "I/Wide Flange",
    "S": "I/Wide Flange",
    "HSS": "Box/Tube",
    "HSS_R": "Pipe",
    "PIPE": "Pipe",
}
"""Other families (channels, angles, tees) keep their published properties as a
general section: the translator draws only these four shapes."""


@lru_cache(maxsize=1)
def _library_index() -> dict[str, AISCShape]:
    return {name.upper(): shape for name, shape in load_shapes().items()}


def library_shape(text: str) -> AISCShape | None:
    """The AISC v16 shape a section or shape name stands for (``HSS6X6X3/8``), or None."""
    key = re.sub(r"[/.\-]", "_", text.strip().upper().replace(" ", ""))
    return _library_index().get(key) if key else None


_PLATES = frozenset({"Channel", "Angle", "Tee", "Double Angle"})


def _plate_props(shape: str, v: dict[str, str]) -> dict[str, str] | None:
    """Properties of a channel, angle, tee or double angle made of its rectangular plates.

    ``y`` runs along the depth D (local 2), ``z`` along the width B (local 3);
    I33 is about the axis across the depth, I22 about the one along it, both
    through the centroid (an angle's geometric axes, as SAP2000 lists them).
    J is the thin-plate sum of b t³ / 3. AS2 is the web, AS3 5/6 of the flanges.
    """
    try:
        d, b = float(v["D"]), float(v["B"])
        tf, tw = float(v.get("TF", v.get("T", "0"))), float(v.get("TW", v.get("T", "0")))
    except (KeyError, ValueError):
        return None
    if min(d, b, tf, tw) <= 0:
        return None
    # (y0, y1, z0, z1) of every plate; webs first.
    if shape == "Channel":
        webs = [(0.0, d, 0.0, tw)]
        flanges = [(0.0, tf, tw, b), (d - tf, d, tw, b)]
    elif shape == "Tee":
        webs = [(0.0, d - tf, (b - tw) / 2, (b + tw) / 2)]
        flanges = [(d - tf, d, 0.0, b)]
    else:  # an angle, and each half of a double angle
        gap = float(v.get("DIS", "0")) if shape == "Double Angle" else 0.0
        webs = [(0.0, d, gap / 2, gap / 2 + tw)]
        flanges = [(0.0, tf, gap / 2 + tw, gap / 2 + b)]
        if shape == "Double Angle":
            webs += [(y0, y1, -z1, -z0) for y0, y1, z0, z1 in webs]
            flanges += [(y0, y1, -z1, -z0) for y0, y1, z0, z1 in flanges]
    plates = webs + flanges
    area = sum((y1 - y0) * (z1 - z0) for y0, y1, z0, z1 in plates)
    yc = sum((y1 - y0) * (z1 - z0) * (y0 + y1) / 2 for y0, y1, z0, z1 in plates) / area
    zc = sum((y1 - y0) * (z1 - z0) * (z0 + z1) / 2 for y0, y1, z0, z1 in plates) / area
    i33 = sum(
        (z1 - z0) * (y1 - y0) ** 3 / 12 + (y1 - y0) * (z1 - z0) * ((y0 + y1) / 2 - yc) ** 2
        for y0, y1, z0, z1 in plates
    )
    i22 = sum(
        (y1 - y0) * (z1 - z0) ** 3 / 12 + (y1 - y0) * (z1 - z0) * ((z0 + z1) / 2 - zc) ** 2
        for y0, y1, z0, z1 in plates
    )
    j = sum(max(y1 - y0, z1 - z0) * min(y1 - y0, z1 - z0) ** 3 / 3 for y0, y1, z0, z1 in plates)
    as2 = sum((y1 - y0) * (z1 - z0) for y0, y1, z0, z1 in webs)
    as3 = 5 / 6 * sum((y1 - y0) * (z1 - z0) for y0, y1, z0, z1 in flanges)
    values = {"AREA": area, "I33": i33, "I22": i22, "J": j, "AS2": as2, "AS3": as3}
    return {k: repr(x) for k, x in values.items()}


def _cold_formed_c(v: dict[str, str]) -> dict[str, str] | None:
    """A lipped cold-formed channel (``SHAPE "Cold Formed C" D B T RAD LIP``).

    Its properties come from the bent midline (``core.sections.cold_formed``,
    AISI's linear method), named as the SAP2000 table names them.
    """
    try:
        shape = ColdFormedShape(
            profile="CS",
            d=float(v["D"]),
            bf=float(v["B"]),
            t=float(v["T"]),
            r=float(v.get("RAD", "0")),
            lip=float(v.get("LIP", "0")),
        )
    except (KeyError, ValueError):
        return None
    props = cold_formed_properties(shape)
    along, across = shape.shear_areas()
    values = {
        "AREA": props.A,
        "I33": props.Ix,
        "I22": props.Iy,
        "J": props.J,
        "AS2": along,
        "AS3": across,
    }
    return {k: repr(x) for k, x in values.items()}


def _circle(d: float) -> dict[str, str]:
    """A solid circle's properties from its diameter, as the SAP2000 table names them."""
    a = math.pi * d * d / 4
    i = math.pi * d**4 / 64
    values = {"AREA": a, "I33": i, "I22": i, "J": 2 * i, "AS2": 0.9 * a, "AS3": 0.9 * a}
    return {k: repr(v) for k, v in values.items()}


def _thickness(prop: dict[str, str]) -> float:
    """A shell property's thickness, whichever key the file uses for it."""
    for key in ("WALLTHICKNESS", "SLABTHICKNESS", "THICKNESS", "SLABDEPTH", "TM"):
        if key in prop:
            return float(prop[key])
    return 0.0


def _yes(text: str) -> bool:
    return text.strip().lower() in ("yes", "true", "1")


class _Builder:
    """Places every object on its storeys and writes the SAP2000 tables."""

    def __init__(self, e2k: E2kFile) -> None:
        self.e2k = e2k
        self.tables: dict[str, list[S2kRow]] = {}
        self.dropped: Counter[str] = Counter()
        self.notes: list[str] = []
        self.joints: dict[tuple[str, str], str] = {}
        self.floors: list[Floor] = []
        self.walls: dict[tuple[str, str], str] = {}
        self.weights: dict[str, float] = {}
        self.self_weight: dict[str, float] = {}
        #: Seismic, wind and notional patterns: ETABS often fills them itself.
        self.lateral: set[str] = set()
        #: Joints by cell of the merge tolerance, and how many were merged.
        self.joint_cells: defaultdict[
            tuple[int, int, int], list[tuple[tuple[float, float, float], str]]
        ] = defaultdict(list)
        self.merged_joints = 0
        self.mass: MassSourceSpec | None = None
        self.length_unit = "in"

    def row(self, table: str, line: int, **values: object) -> None:
        text = {k: str(v) for k, v in values.items()}
        self.tables.setdefault(table, []).append(S2kRow(text, line))

    # ── storeys ──
    def storeys(self) -> list[tuple[str, float]]:
        """(name, elevation) from the base up."""
        records = self.e2k.records("STORIES", "STORY")
        if not records:
            raise EtabsTextError("The file has no STORIES section.")
        top_down = [(r.names[0], r.values) for r in records if r.names]
        name, values = top_down[-1]
        elevation = float(values.get("ELEV", "0"))
        out = [(name, elevation)]
        for name, values in reversed(top_down[:-1]):
            if "HEIGHT" not in values:
                raise EtabsTextError(f"Storey {name!r} has no HEIGHT.")
            elevation += float(values["HEIGHT"])
            out.append((name, elevation))
        return out

    def build(self) -> list[tuple[str, float]]:
        levels = self.storeys()
        self.elevation = dict(levels)
        self.below = {name: levels[k - 1][0] for k, (name, _z) in enumerate(levels) if k > 0}
        self.order = [name for name, _z in levels]
        self.units()
        self.grids()
        records = [
            r
            for r in self.e2k.records("POINT COORDINATES", "POINT")
            if r.names and len(r.numbers) >= 2
        ]
        self.points = {r.names[0]: (float(r.numbers[0]), float(r.numbers[1])) for r in records}
        # A third number puts the point that far below the storey it is placed on.
        self.drop_below = {r.names[0]: float(r.numbers[2]) for r in records if len(r.numbers) > 2}
        self.materials()
        self.sections()
        self.patterns()
        self.lines()
        self.areas()
        self.point_loads()
        self.point_assigns()
        self.frame_loads()
        self.area_loads()
        self.mass_source()
        self.functions()
        self.cases()
        self.combinations()
        return levels

    def units(self) -> None:
        record = next(iter(self.e2k.records("CONTROLS", "UNITS")), None)
        if record is None or len(record.names) < 2:
            self.notes.append("The file declares no units: read as kip, inch.")
            force, length, temp = "Kip", "in", "F"
        else:
            force, length = record.names[0], record.names[1]
            temp = record.names[2] if len(record.names) > 2 else "C"
        self.row("PROGRAM CONTROL", 0, ProgramName="ETABS", CurrUnits=f"{force}, {length}, {temp}")
        try:
            self.length_unit = parse_units(f"{force}, {length}")[1]
        except Sap2000TextError:
            self.length_unit = "in"  # s2k_to_project refuses the units with its own message

    def grids(self) -> None:
        for r in self.e2k.records("GRIDS", "GRID"):
            direction = r.values.get("DIR", "").upper()
            if direction in ("X", "Y") and "COORD" in r.values:
                self.row(
                    "GRID LINES",
                    r.line,
                    CoordSys="GLOBAL",
                    AxisDir=direction,
                    GridID=r.values.get("LABEL", ""),
                    XRYZCoord=r.values["COORD"],
                )

    def materials(self) -> None:
        merged: dict[str, dict[str, str]] = {}
        lines: dict[str, int] = {}
        for r in self.e2k.records("MATERIAL PROPERTIES", "MATERIAL"):
            if r.names:
                merged.setdefault(r.names[0], {}).update(r.values)
                lines.setdefault(r.names[0], r.line)
        for name, v in merged.items():
            kind = v.get("TYPE", "Steel").capitalize()
            self.row("MATERIAL PROPERTIES 01 - GENERAL", lines[name], Material=name, Type=kind)
            if "WEIGHTPERVOLUME" in v:
                self.weights[name] = float(v["WEIGHTPERVOLUME"])
            basic = {"Material": name}
            for key, sap in (("WEIGHTPERVOLUME", "UnitWeight"), ("E", "E1"), ("U", "U12")):
                if key in v:
                    basic[sap] = v[key]
            if "A" in v:
                basic["A1"] = v["A"]
            if "MASSPERVOLUME" in v:
                basic["UnitMass"] = v["MASSPERVOLUME"]
            self.row("MATERIAL PROPERTIES 02 - BASIC MECHANICAL PROPERTIES", lines[name], **basic)

    def sections(self) -> None:
        merged: dict[str, dict[str, str]] = {}
        lines: dict[str, int] = {}
        for r in self.e2k.records("FRAME SECTIONS", "FRAMESECTION"):
            if r.names:
                merged.setdefault(r.names[0], {}).update(r.values)
                lines.setdefault(r.names[0], r.line)
        self.section_shape: dict[str, str] = {}
        for name, v in merged.items():
            shape = _SHAPES.get(v.get("SHAPE", "").upper())
            if shape is None:
                library = library_shape(v.get("SHAPE", "")) or library_shape(name)
                if library is None:
                    self.dropped[f"frame section of shape {v.get('SHAPE', '?')!r}"] += 1
                    continue
                self.library_section(name, v, library, lines[name])
                continue
            if shape == "Circle":
                # The translator has no circle: its properties make a general section.
                shape = "General"
                if "D" in v and "AREA" not in v:
                    v = {**v, **_circle(float(v["D"]))}
            if v.get("SHAPE", "").upper() == "COLD FORMED C" and "AREA" not in v:
                channel = _cold_formed_c(v)
                if channel is None:
                    self.dropped["cold-formed channel without its dimensions"] += 1
                    continue
                v = {**v, **channel}
                shape = "General"
            if shape in _PLATES and "AREA" not in v:
                plates = _plate_props(shape, v)
                if plates is not None:
                    v = {**v, **plates}
                    shape = "General"
            if shape not in _FROM_DIMENSIONS and "AREA" not in v:
                # The translator computes properties only for these shapes.
                self.dropped[f"{v.get('SHAPE')} section given by its dimensions only"] += 1
                continue
            self.section_shape[name] = shape
            fields = {
                "SectionName": name,
                "Material": v.get("MATERIAL", ""),
                "Shape": shape,
            }
            for key, sap in _SECTION_KEYS.items():
                if key in v:
                    fields[sap] = v[key]
            if "T" in v and shape in ("Pipe", "Box/Tube"):
                # One wall thickness: both plates of a tube, the wall of a pipe.
                fields.setdefault("tw", v["T"])
                if shape == "Box/Tube":
                    fields.setdefault("tf", v["T"])
            if shape in ("I/Wide Flange",):
                fields.setdefault("t2b", fields.get("t2", "0"))
                fields.setdefault("tfb", fields.get("tf", "0"))
            self.row("FRAME SECTION PROPERTIES 01 - GENERAL", lines[name], **fields)

    def library_section(self, name: str, v: dict[str, str], shape: AISCShape, line: int) -> None:
        """A section named after an AISC shape (``SHAPE "W14X48" FILE "AISC15"``).

        The dimensions and the published properties (area, inertias, torsion
        constant) come from the AISC v16 table, in inches, scaled to the file's
        length unit; the shear areas follow the profile, as SAP2000's do.
        """
        f = 0.0254 / LENGTH_UNITS[self.length_unit]
        sap = _LIBRARY_SHAPES.get(shape.family, "General")
        d = shape.d if shape.d is not None else shape.od or 0.0
        b = shape.bf if shape.bf is not None else shape.od or 0.0
        t = shape.tnom or 0.0
        tf = shape.tf if shape.tf is not None else t
        tw = shape.tw if shape.tw is not None else t
        if shape.family in ("PIPE", "HSS_R"):
            as2 = as3 = shape.area / 2
        elif shape.family == "HSS":
            as2, as3 = 2 * d * t, 2 * b * t
        elif shape.family == "L":
            as2, as3 = d * tf, b * tf
        else:
            as2, as3 = d * tw, 5 / 3 * b * tf
        iy = shape.iy if shape.iy is not None else shape.ix
        self.section_shape[name] = sap
        self.row(
            "FRAME SECTION PROPERTIES 01 - GENERAL",
            line,
            SectionName=name,
            Material=v.get("MATERIAL", ""),
            Shape=sap,
            t3=d * f,
            t2=b * f,
            tf=tf * f,
            tw=tw * f,
            Area=shape.area * f**2,
            I33=shape.ix * f**4,
            I22=iy * f**4,
            TorsConst=(shape.j or 0.0) * f**4,
            AS2=as2 * f**2,
            AS3=as3 * f**2,
        )

    def patterns(self) -> None:
        for r in self.e2k.records("LOAD PATTERNS", "LOADPATTERN"):
            if not r.names:
                continue
            kind = _PATTERN_TYPES.get(r.values.get("TYPE", "").upper(), "Other")
            self.self_weight[r.names[0]] = float(r.values.get("SELFWEIGHT", "0"))
            if r.values.get("TYPE", "").upper() in _LATERAL_TYPES:
                self.lateral.add(r.names[0])
            self.row(
                "LOAD PATTERN DEFINITIONS",
                r.line,
                LoadPat=r.names[0],
                DesignType=kind,
                SelfWtMult=r.values.get("SELFWEIGHT", "0"),
            )

    def joint_near(self, point: tuple[float, float, float]) -> str | None:
        """The joint already within :data:`MERGE_JOINT_METRES` of ``point``, if any."""
        tolerance = self.merge_tolerance()
        i, j, k = self.joint_cell(point)
        for key in itertools.product((i - 1, i, i + 1), (j - 1, j, j + 1), (k - 1, k, k + 1)):
            for other, name in self.joint_cells.get(key, ()):
                if all(abs(a - b) <= tolerance for a, b in zip(other, point, strict=True)):
                    return name
        return None

    def merge_tolerance(self) -> float:
        return MERGE_JOINT_METRES / LENGTH_UNITS.get(self.length_unit, 1.0)

    def joint_cell(self, point: tuple[float, float, float]) -> tuple[int, int, int]:
        step = self.merge_tolerance()
        return (
            math.floor(point[0] / step),
            math.floor(point[1] / step),
            math.floor(point[2] / step),
        )

    def joint(self, point: str, storey: str, line: int) -> str:
        key = (point, storey)
        if key not in self.joints:
            if point not in self.points:
                raise EtabsTextError(f"Line {line}: point {point!r} has no coordinates.")
            if storey not in self.elevation:
                raise EtabsTextError(f"Line {line}: storey {storey!r} is not defined.")
            name = f"{point}@{storey}"
            x, y = self.points[point]
            z = self.elevation[storey] - self.drop_below.get(point, 0.0)
            near = self.joint_near((x, y, z))
            if near is not None:
                # Drawn a few millimetres off another joint: ETABS joins them.
                self.joints[key] = near
                self.merged_joints += 1
                return near
            self.joints[key] = name
            self.joint_cells[self.joint_cell((x, y, z))].append(((x, y, z), name))
            self.row(
                "JOINT COORDINATES",
                line,
                Joint=name,
                CoordSys="GLOBAL",
                CoordType="Cartesian",
                XorR=x,
                Y=y,
                Z=z,
                GlobalX=x,
                GlobalY=y,
                GlobalZ=z,
            )
        return self.joints[key]

    def storey_down(self, storey: str, count: int, line: int) -> str:
        for _ in range(count):
            if storey not in self.below:
                raise EtabsTextError(f"Line {line}: nothing below storey {storey!r}.")
            storey = self.below[storey]
        return storey

    def lines(self) -> None:
        connectivity = {
            r.names[0]: r
            for r in self.e2k.records("LINE CONNECTIVITIES", "LINE")
            if len(r.names) >= 3
        }
        self.frames: dict[tuple[str, str], str] = {}
        #: Frames ETABS does not mesh at crossings: still meshed at joints on their span?
        self.whole: dict[str, bool] = {}
        for a in self.e2k.records("LINE ASSIGNS", "LINEASSIGN"):
            if len(a.names) < 2:
                continue
            line_name, storey = a.names[0], a.names[1]
            c = connectivity.get(line_name)
            if c is None:
                raise EtabsTextError(f"Line {a.line}: line {line_name!r} is not defined.")
            section = a.values.get("SECTION")
            if section is None or section not in self.section_shape:
                self.dropped["line without an imported section"] += 1
                continue
            down = int(float(c.numbers[0])) if c.numbers else 0
            point_i, point_j = c.names[1], c.names[2]
            joint_i = self.joint(point_i, self.storey_down(storey, down, a.line), a.line)
            joint_j = self.joint(point_j, storey, a.line)
            if joint_i == joint_j:
                self.dropped["member shorter than 5 mm (its ends merged)"] += 1
                continue
            name = f"{line_name}@{storey}"
            self.frames[(line_name, storey)] = name
            # ETABS writes MESHATINTERSECTIONS only when on, MESHATJOINTS only when off.
            mesh = {k: a.values.get(k, "").upper() for k in _MESH_KEYS}
            if mesh["AUTOMESH"] and mesh["MESHATINTERSECTIONS"] != "YES":
                self.whole[name] = mesh["AUTOMESH"] == "YES" and mesh["MESHATJOINTS"] != "NO"
            self.row("CONNECTIVITY - FRAME", a.line, Frame=name, JointI=joint_i, JointJ=joint_j)
            self.row(
                "FRAME SECTION ASSIGNMENTS",
                a.line,
                Frame=name,
                SectionType=self.section_shape[section],
                AnalSect=section,
                MatProp="Default",
            )
            if "ANG" in a.values:
                self.row(
                    "FRAME LOCAL AXES ASSIGNMENTS 1 - TYPICAL",
                    a.line,
                    Frame=name,
                    Angle=a.values["ANG"],
                )
            if "RELEASE" in a.values:
                released = set(a.values["RELEASE"].upper().split())
                self.row(
                    "FRAME RELEASE ASSIGNMENTS 1 - GENERAL",
                    a.line,
                    Frame=name,
                    **{key: "Yes" if key in released else "No" for key in _RELEASES},
                    PartialFix="No",
                )

    # ── areas ──
    def shell_props(self) -> dict[str, dict[str, str]]:
        merged: dict[str, dict[str, str]] = {}
        # SLAB, DECK and WALL PROPERTIES (2016 on), SHELL PROPERTIES, WALL/SLAB/DECK PROPERTIES (9.x).
        records = [r for rs in self.e2k.sections.values() for r in rs if r.keyword == "SHELLPROP"]
        for r in records:
            if r.names:
                merged.setdefault(r.names[0], {}).update(r.values)
        return merged

    def areas(self) -> None:
        """Walls (``PANEL``) become SAP2000 shell areas; floors are kept as :class:`Floor`."""
        connectivity = {
            r.names[0]: r for r in self.e2k.records("AREA CONNECTIVITIES", "AREA") if r.names
        }
        props = self.shell_props()
        assigns: dict[tuple[str, str], dict[str, str]] = {}
        lines: dict[tuple[str, str], int] = {}
        for a in self.e2k.records("AREA ASSIGNS", "AREAASSIGN"):
            if len(a.names) >= 2:
                assigns.setdefault((a.names[0], a.names[1]), {}).update(a.values)
                lines.setdefault((a.names[0], a.names[1]), a.line)
        placed = {area for area, _ in assigns}
        unplaced = sum(name not in placed for name in connectivity)
        if unplaced:
            self.dropped["area object placed on no storey"] += unplaced
        emitted: set[str] = set()
        for (area, storey), values in assigns.items():
            line = lines[(area, storey)]
            c = connectivity.get(area)
            if c is None:
                raise EtabsTextError(f"Line {line}: area {area!r} is not defined.")
            if storey not in self.elevation:
                raise EtabsTextError(f"Line {line}: storey {storey!r} is not defined.")
            count = int(float(c.numbers[0])) if c.numbers else len(c.names) - 1
            points = c.names[1 : 1 + count]
            offsets = [int(float(n)) for n in c.numbers[1 : 1 + count]]
            offsets += [0] * (len(points) - len(offsets))
            if len(points) < 3 or len(points) != count:
                self.dropped["area object with fewer than three points"] += 1
                continue
            for point in points:
                if point not in self.points:
                    raise EtabsTextError(f"Line {line}: point {point!r} has no coordinates.")
            prop_name = values.get("SECTION", "")
            prop = props.get(prop_name)
            kind = c.kind or "FLOOR"
            if kind == "FLOOR" and "SPRINGPROP" in values:
                # A footing or a mat on soil: a meshed shell on its spring bed.
                on_soil = self.spring_floor(
                    area, storey, points, offsets, prop_name, prop, values, line
                )
                if on_soil and prop_name not in emitted:
                    emitted.add(prop_name)
                    self.shell_section(prop_name, prop or {}, line)
            elif kind == "FLOOR":
                self.floor(area, storey, points, offsets, prop, values)
            elif kind == "PANEL":
                if self.wall(area, storey, points, offsets, prop_name, prop, line) and (
                    prop_name not in emitted
                ):
                    emitted.add(prop_name)
                    self.shell_section(prop_name, prop or {}, line)
            else:
                self.dropped[f"{kind.lower()} area object"] += 1

    def floor(
        self,
        area: str,
        storey: str,
        points: list[str],
        offsets: list[int],
        prop: dict[str, str] | None,
        values: dict[str, str],
    ) -> None:
        if any(offsets) or any(self.drop_below.get(p, 0.0) for p in points):
            self.dropped["sloped floor (points on more than one level)"] += 1
            return
        weight = 0.0
        if prop is not None:
            thickness = _thickness(prop)
            material = prop.get("MATERIAL", "")
            if prop.get("PROPTYPE", "").upper() == "DECK":
                deck = self.deck_weight(prop)
                if deck is None:
                    self.dropped["deck self weight (a deck that is not filled)"] += 1
                else:
                    weight = deck
            elif thickness and material in self.weights:
                weight = thickness * self.weights[material]
        self.floors.append(
            Floor(
                name=area,
                storey=storey,
                outline=[self.points[p] for p in points],
                self_weight=weight,
                # ETABS stiffens a floor in its plane (deck, membrane or shell)
                # even without a diaphragm: a rigid one stands for it here.
                diaphragm=values.get("DIAPH") or (FLOOR_DIAPHRAGM if prop is not None else ""),
            )
        )

    def deck_weight(self, prop: dict[str, str]) -> float | None:
        """Weight per area of a filled deck: the concrete over and in the ribs, and the sheet.

        ``DECKSLABDEPTH`` is the concrete over the ribs; a rib of ``DECKRIBDEPTH``
        between ``DECKRIBWIDTHTOP`` and ``DECKRIBWIDTHBOTTOM`` every
        ``DECKRIBSPACING`` adds its trapezoid; ``DECKUNITWEIGHT`` is the sheet's
        weight per area. An unfilled deck (``DECKTYPE "Unfilled"``) or a deck whose
        concrete has no weight is left out.
        """
        if prop.get("DECKTYPE", "Filled").upper() != "FILLED":
            return None
        unit_weight = self.weights.get(prop.get("CONCMATERIAL", prop.get("MATERIAL", "")))
        if unit_weight is None:
            return None
        depth = float(prop.get("DECKSLABDEPTH", "0"))
        rib = float(prop.get("DECKRIBDEPTH", "0"))
        spacing = float(prop.get("DECKRIBSPACING", "0"))
        if spacing > 0.0:
            top = float(prop.get("DECKRIBWIDTHTOP", "0"))
            bottom = float(prop.get("DECKRIBWIDTHBOTTOM", "0"))
            depth += rib * (top + bottom) / 2.0 / spacing
        return depth * unit_weight + float(prop.get("DECKUNITWEIGHT", "0"))

    def area_springs(self) -> dict[str, dict[str, str]]:
        """``AREASPRING "name" U3 k NONLINEAROPT3 "Compression Only"`` by name."""
        springs: dict[str, dict[str, str]] = {}
        for r in self.e2k.records("AREA SPRING PROPERTIES", "AREASPRING"):
            if r.names:
                springs.setdefault(r.names[0], {}).update(r.values)
        return springs

    def spring_floor(
        self,
        area: str,
        storey: str,
        points: list[str],
        offsets: list[int],
        prop_name: str,
        prop: dict[str, str] | None,
        values: dict[str, str],
        line: int,
    ) -> bool:
        """A floor on an area spring: a shell, its spring bed and the loads on it."""
        spring = self.area_springs().get(values["SPRINGPROP"])
        if spring is None:
            self.dropped["area spring property that is not defined"] += 1
            return False
        if any(spring.get(k) not in (None, "0") for k in ("U1", "U2")):
            self.dropped["area spring in the plane of the floor (only U3 is imported)"] += 1
        stiffness = float(spring.get("U3", "0"))
        if stiffness <= 0.0:
            self.dropped["area spring of zero stiffness"] += 1
            return False
        # Counterclockwise seen from above, so the shell's normal is +Z and its
        # bottom face, where ETABS puts the soil, is underneath.
        xy = [self.points[p] for p in points]
        twice_area = sum(
            a[0] * b[1] - b[0] * a[1] for a, b in zip(xy, xy[1:] + xy[:1], strict=True)
        )
        if twice_area < 0.0:
            points, offsets = points[::-1], offsets[::-1]
        if not self.wall(area, storey, points, offsets, prop_name, prop, line, kind="floor"):
            return False
        option = spring.get("NONLINEAROPT3", "None").strip().lower()
        self.row(
            "AREA SPRING ASSIGNMENTS",
            line,
            Area=self.walls[(area, storey)],
            Type="Simple",
            Stiffness=stiffness,
            SimpleType={"compression only": "Compression Only", "tension only": "Tension Only"}.get(
                option, "Tension And Compression"
            ),
            Face="Bottom",
            Dir1Type="Normal To Face",
            NormalDir="Inward",
        )
        return True

    def wall(
        self,
        area: str,
        storey: str,
        points: list[str],
        offsets: list[int],
        prop_name: str,
        prop: dict[str, str] | None,
        line: int,
        *,
        kind: str = "wall",
    ) -> bool:
        if len(points) != 4:
            self.dropped[f"{kind} with other than four points"] += 1
            return False
        if prop is None or not _thickness(prop):
            self.dropped[f"{kind} without a section with a thickness"] += 1
            return False
        joints = [
            self.joint(point, self.storey_down(storey, offset, line), line)
            for point, offset in zip(points, offsets, strict=True)
        ]
        if len(set(joints)) != 4:
            self.dropped[f"{kind} with other than four points"] += 1
            return False
        name = f"{area}@{storey}"
        self.walls[(area, storey)] = name
        self.row(
            "CONNECTIVITY - AREA",
            line,
            Area=name,
            NumJoints=4,
            **{f"Joint{k}": joint for k, joint in enumerate(joints, start=1)},
        )
        self.row("AREA SECTION ASSIGNMENTS", line, Area=name, Section=prop_name, MatProp="Default")
        return True

    def shell_section(self, name: str, prop: dict[str, str], line: int) -> None:
        modelling = prop.get("MODELINGTYPE", prop.get("TYPE", "ShellThin")).replace(" ", "").upper()
        kind = {"SHELLTHICK": "Shell-Thick", "MEMBRANE": "Membrane", "PLATETHIN": "Plate-Thin"}
        self.row(
            "AREA SECTION PROPERTIES",
            line,
            Section=name,
            Material=prop.get("MATERIAL", ""),
            AreaType="Shell",
            Type=kind.get(modelling, "Shell-Thin"),
            Thickness=_thickness(prop),
        )

    def area_loads(self) -> None:
        """Uniform loads on floors (kept on the floor) and on walls (shell loads)."""
        sets: dict[str, list[tuple[str, float]]] = {}
        for r in self.e2k.records("SHELL UNIFORM LOAD SETS", "SHELLUNIFORMLOADSET"):
            pattern = r.values.get("LOADPAT", r.values.get("LC"))
            value = r.values.get("VALUE", r.values.get("FVAL", r.values.get("LOADVALUE")))
            if r.names and pattern and value is not None:
                sets.setdefault(r.names[0], []).append((pattern, float(value)))
        floors = {(f.name, f.storey): f for f in self.floors}
        records = [
            r
            for section in ("SHELL OBJECT LOADS", "AREA OBJECT LOADS")
            for r in self.e2k.records(section)
            if r.keyword in ("AREALOAD", "SHELLLOAD", "SHELLUNIFORMLOAD")
        ]
        for r in records:
            if len(r.names) < 2:
                continue
            kind = r.values.get("TYPE", "UNIFF").upper()
            if kind == "UNIFF" and "LC" in r.values:
                loads = [(r.values["LC"], float(r.values.get("FVAL", "0")))]
            elif kind == "UNIFLOADSET":
                loads = sets.get(r.names[2] if len(r.names) > 2 else "", [])
                if not loads:
                    self.dropped["area load set that is not defined"] += 1
                    continue
            else:
                self.dropped[f"area load of type {kind}"] += 1
                continue
            key = (r.names[0], r.names[1])
            direction = r.values.get("DIR", "GRAV").upper()
            if key in floors:
                if direction in ("GRAV", "GRAVITY"):
                    sign = 1.0
                elif direction == "Z":
                    sign = -1.0
                else:
                    self.dropped[f"floor load along {direction}"] += 1
                    continue
                floors[key].loads += [(pattern, sign * value) for pattern, value in loads]
            elif key in self.walls:
                system, sap_dir = _DIRECTIONS.get(direction, ("", ""))
                if not system:
                    self.dropped[f"wall load along {direction}"] += 1
                    continue
                for pattern_name, load in loads:
                    self.row(
                        "AREA LOADS - UNIFORM",
                        r.line,
                        Area=self.walls[key],
                        LoadPat=pattern_name,
                        CoordSys=system,
                        Dir=sap_dir,
                        UnifLoad=load,
                    )
            else:
                self.dropped["area load on an area that was not imported"] += 1

    # ── mass source and functions ──
    def mass_source(self) -> None:
        merged: dict[str, MassSourceSpec] = {}
        default = ""
        for r in self.e2k.records("MASS SOURCE", "MASSSOURCELOAD"):
            # MASSSOURCELOAD "MsSrc1" "Dead" 1: the source, a load pattern and its factor.
            if len(r.names) >= 2:
                spec = merged.setdefault(r.names[0], MassSourceSpec(name=r.names[0]))
                factor = float(r.numbers[0]) if r.numbers else 1.0
                spec.patterns.append((r.names[1], factor))
        for r in self.e2k.records("MASS SOURCE", "MASSSOURCE"):
            name = r.names[0] if r.names else ""
            spec = merged.setdefault(name, MassSourceSpec(name=name))
            for key, value in r.pairs:
                if key in ("INCLUDEELEMENTS", "SOURCEELEMENTS", "ELEMENTS", "SELFMASS"):
                    spec.elements = _yes(value)
                elif key in ("INCLUDELOADS", "SOURCELOADS", "LOADS"):
                    spec.loads = _yes(value)
                elif key == "INCLUDEVERTICALMASS":
                    spec.vertical = _yes(value)
                elif key == "ISDEFAULT" and _yes(value):
                    default = name
                elif key in ("LOADPAT", "LOAD"):
                    spec.patterns.append((value, float(r.values.get("SF", "1"))))
        if merged:
            self.mass = merged.get(default) or next(iter(merged.values()))
            if len(merged) > 1:
                self.notes.append(
                    f"The file has {len(merged)} mass sources: the import uses {self.mass.name!r}."
                )

    def functions(self) -> None:
        merged: dict[str, dict[str, str]] = {}
        points: dict[str, list[tuple[str, str]]] = {}
        lines: dict[str, int] = {}
        for r in self.e2k.records("FUNCTIONS", "FUNCTION"):
            if not r.names:
                continue
            name = r.names[0]
            merged.setdefault(name, {}).update(r.values)
            lines.setdefault(name, r.line)
            for key, text in r.pairs:
                numbers = text.split()
                if key == "TIMEVAL" and len(numbers) > 1:
                    # TIMEVAL "0  1  1  1": period, value, period, value… in one string.
                    points.setdefault(name, []).extend(
                        zip(numbers[::2], numbers[1::2], strict=False)
                    )
            periods = [
                v for k, v in r.pairs if k in ("TIMEVAL", "PERIOD", "TIME") and " " not in v.strip()
            ]
            ordinates = [v for k, v in r.pairs if k in ("VALUE", "ACCEL", "VAL")]
            points.setdefault(name, []).extend(zip(periods, ordinates, strict=False))
        self.missing_functions: set[str] = set()
        for name, header in merged.items():
            if header.get("FUNCTYPE", "SPECTRUM").upper() != "SPECTRUM":
                continue
            if len(points.get(name, [])) < 2:
                self.missing_functions.add(name)
                self.dropped[
                    f"spectrum function of type {header.get('SPECTYPE', 'unknown')} "
                    "(only tabulated user spectra)"
                ] += 1
                continue
            for period, accel in points[name]:
                self.row(
                    "FUNCTION - RESPONSE SPECTRUM - USER",
                    lines[name],
                    Name=name,
                    Period=period,
                    Accel=accel,
                    DampRatio=header.get("DAMPRATIO", "0.05"),
                )

    def point_assigns(self) -> None:
        diaphragms: dict[str, list[str]] = {}
        for a in self.e2k.records("POINT ASSIGNS", "POINTASSIGN"):
            if len(a.names) < 2:
                continue
            point, storey = a.names[0], a.names[1]
            if (point, storey) not in self.joints and "RESTRAINT" not in a.values:
                continue  # a point no member uses on that storey
            joint = self.joint(point, storey, a.line)
            if "RESTRAINT" in a.values:
                fixed = set(a.values["RESTRAINT"].upper().split())
                self.row(
                    "JOINT RESTRAINT ASSIGNMENTS",
                    a.line,
                    Joint=joint,
                    **{
                        sap: "Yes" if key in fixed else "No"
                        for key, sap in zip(
                            _RESTRAINTS, ("U1", "U2", "U3", "R1", "R2", "R3"), strict=True
                        )
                    },
                )
            if "DIAPH" in a.values:
                diaphragms.setdefault(f"{a.values['DIAPH']}@{storey}", []).append(joint)
        # A floor's diaphragm holds every joint of its storey inside or on its outline;
        # the one of a floor without DIAPH only the joints no named one holds.
        taken = {joint for joints in diaphragms.values() for joint in joints}
        for floor in sorted(self.floors, key=lambda f: f.diaphragm == FLOOR_DIAPHRAGM):
            if not floor.diaphragm:
                continue
            auto = floor.diaphragm == FLOOR_DIAPHRAGM
            members = diaphragms.setdefault(f"{floor.diaphragm}@{floor.storey}", [])
            for (point, storey), joint in self.joints.items():
                if (
                    storey == floor.storey
                    and joint not in members
                    and inside(self.points[point], floor.outline, floor.tolerance)
                    and not (auto and (joint in taken or self.drop_below.get(point)))
                ):
                    members.append(joint)
            if not auto:
                taken.update(members)
        for name, joints in diaphragms.items():
            self.row(
                "CONSTRAINT DEFINITIONS - DIAPHRAGM", 0, Name=name, CoordSys="GLOBAL", Axis="Z"
            )
            for joint in joints:
                self.row(
                    "JOINT CONSTRAINT ASSIGNMENTS",
                    0,
                    Joint=joint,
                    Constraint=name,
                    Type="Diaphragm",
                )

    def point_loads(self) -> None:
        keys = (("FX", "F1"), ("FY", "F2"), ("FZ", "F3"), ("MX", "M1"), ("MY", "M2"), ("MZ", "M3"))
        for r in self.e2k.records("POINT OBJECT LOADS", "POINTLOAD"):
            if len(r.names) < 2 or "LC" not in r.values:
                continue
            if r.values.get("TYPE", "FORCE").upper() != "FORCE":
                self.dropped[f"point load of type {r.values.get('TYPE')}"] += 1
                continue
            joint = self.joint(r.names[0], r.names[1], r.line)
            self.row(
                "JOINT LOADS - FORCE",
                r.line,
                Joint=joint,
                LoadPat=r.values["LC"],
                CoordSys="GLOBAL",
                **{sap: r.values.get(key, "0") for key, sap in keys},
            )

    def frame_loads(self) -> None:
        for r in self.e2k.records("FRAME OBJECT LOADS", "LINELOAD"):
            if len(r.names) < 2 or "LC" not in r.values:
                continue
            frame = self.frames.get((r.names[0], r.names[1]))
            if frame is None:
                self.dropped["frame load on a line not imported"] += 1
                continue
            direction = _DIRECTIONS.get(r.values.get("DIR", "GRAV").upper())
            if direction is None:
                self.dropped[f"frame load in direction {r.values.get('DIR')}"] += 1
                continue
            system, sap_dir = direction
            kind = r.values.get("TYPE", "UNIFF").upper()
            common = {"Frame": frame, "LoadPat": r.values["LC"], "CoordSys": system}
            if kind == "UNIFF":
                value = r.values.get("FVAL", "0")
                self.row(
                    "FRAME LOADS - DISTRIBUTED",
                    r.line,
                    **common,
                    Type="Force",
                    Dir=sap_dir,
                    DistType="RelDist",
                    RelDistA=0,
                    RelDistB=1,
                    FOverLA=value,
                    FOverLB=value,
                )
            elif kind == "TRAPF":
                self.row(
                    "FRAME LOADS - DISTRIBUTED",
                    r.line,
                    **common,
                    Type="Force",
                    Dir=sap_dir,
                    DistType="RelDist",
                    RelDistA=r.values.get("RDSTART", "0"),
                    RelDistB=r.values.get("RDEND", "1"),
                    FOverLA=r.values.get("FSTART", "0"),
                    FOverLB=r.values.get("FEND", "0"),
                )
            elif kind == "POINTF":
                self.row(
                    "FRAME LOADS - POINT",
                    r.line,
                    **common,
                    Type="Force",
                    Dir=sap_dir,
                    DistType="RelDist",
                    RelDist=r.values.get("RDIST", "0.5"),
                    Force=r.values.get("FVAL", "0"),
                )
            else:
                self.dropped[f"frame load of type {kind}"] += 1

    def cases(self) -> None:
        """Linear static, modal (eigen) and response spectrum cases as SAP2000 tables."""
        merged: dict[str, dict[str, str]] = {}
        lines: dict[str, int] = {}
        loads: dict[str, list[E2kRecord]] = {}
        accels: dict[str, list[E2kRecord]] = {}
        for r in self.e2k.records("LOAD CASES", "LOADCASE"):
            if not r.names:
                continue
            name = r.names[0]
            merged.setdefault(name, {}).update(r.values)
            lines.setdefault(name, r.line)
            if "LOADPAT" in r.values:
                loads.setdefault(name, []).append(r)
            if "ACCEL" in r.values:
                accels.setdefault(name, []).append(r)
        for name, values in merged.items():
            line = lines[name]
            kind = values.get("TYPE", "").upper()
            if kind == "LINEAR STATIC":
                self.row("LOAD CASE DEFINITIONS", line, Case=name, Type="LinStatic")
                for r in loads.get(name, []):
                    self.row(
                        "CASE - STATIC 1 - LOAD ASSIGNMENTS",
                        r.line,
                        Case=name,
                        LoadType="Load pattern",
                        LoadName=r.values["LOADPAT"],
                        LoadSF=r.values.get("SF", "1"),
                    )
            elif kind.startswith("MODAL"):
                self.row("LOAD CASE DEFINITIONS", line, Case=name, Type="LinModal")
                modes = values.get("MAXMODES", values.get("NUMMODES"))
                if modes is None:
                    modes = "12"
                    self.notes.append(f"Modal case {name!r} gives no number of modes: 12 are used.")
                self.row(
                    "CASE - MODAL 1 - GENERAL",
                    line,
                    Case=name,
                    ModeType="Ritz" if "RITZ" in kind else "Eigen",
                    MaxNumModes=modes,
                )
            elif kind == "RESPONSE SPECTRUM":
                used = {
                    r.values.get("FUNC", r.values.get("FUNCTION", "")) for r in accels.get(name, [])
                }
                if used and used <= self.missing_functions:
                    self.dropped["spectrum case on a function that was not imported"] += 1
                    continue
                self.row("LOAD CASE DEFINITIONS", line, Case=name, Type="LinRespSpec")
                general = {
                    "Case": name,
                    "ModalCase": values.get("MODALCASE", ""),
                    "ModalCombo": values.get("MODALCOMBO", "CQC"),
                    "EccenRatio": values.get("ECCENRATIO", values.get("DIAPHECCEN", "0")),
                    "DirCombo": values.get("DIRCOMBO", "SRSS"),
                }
                if (damping := values.get("CONSTDAMP", values.get("DAMPRATIO"))) is not None:
                    general["ConstDamp"] = damping
                self.row("CASE - RESPONSE SPECTRUM 1 - GENERAL", line, **general)
                for r in accels.get(name, []):
                    self.row(
                        "CASE - RESPONSE SPECTRUM 2 - LOAD ASSIGNMENTS",
                        r.line,
                        Case=name,
                        LoadType="Acceleration",
                        LoadName=r.values["ACCEL"],
                        CoordSys="GLOBAL",
                        Function=r.values.get("FUNC", r.values.get("FUNCTION", "")),
                        TransAccSF=r.values.get("SF", "0"),
                        Angle=r.values.get("ANGLE", "0"),
                    )
            else:
                self.row(
                    "LOAD CASE DEFINITIONS", line, Case=name, Type=values.get("TYPE", "untyped")
                )

    def combinations(self) -> None:
        types: dict[str, str] = {}
        for r in self.e2k.records("LOAD COMBINATIONS", "COMBO"):
            if not r.names:
                continue
            name = r.names[0]
            if "TYPE" in r.values:
                types[name] = r.values["TYPE"]
                continue
            if "LOADCASE" in r.values:
                ref, case_type = r.values["LOADCASE"], "Linear Static"
            elif "LOADCOMBO" in r.values:
                ref, case_type = r.values["LOADCOMBO"], "Response Combo"
            else:
                continue
            self.row(
                "COMBINATION DEFINITIONS",
                r.line,
                ComboName=name,
                ComboType=types.get(name, "Linear Add"),
                CaseType=case_type,
                CaseName=ref,
                ScaleFactor=r.values.get("SF", "1"),
            )


def e2k_to_project(e2k: E2kFile, *, units: UnitSystem | None = None) -> EtabsImport:
    """Translate a parsed ``.e2k`` into a new project (see the module docstring)."""
    builder = _Builder(e2k)
    levels = builder.build()
    if not builder.tables.get("CONNECTIVITY - FRAME"):
        raise EtabsTextError(f"{e2k.path.name} places no frame member on any storey.")
    s2k = S2kFile(path=e2k.path, tables=builder.tables)
    try:
        result = s2k_to_project(s2k, units=units)
    except Sap2000TextError as exc:
        raise EtabsTextError(str(exc)) from exc
    scale = unit_scale(result.source_units, result.project.meta.units).length
    storeys = [
        Storey(id=k, name=name, elevation=round(z * scale, 12))
        for k, (name, z) in enumerate(levels[1:], start=1)
    ]
    result.project.storeys = storeys
    if whole := keep_frames_whole(result.project, builder.tables, builder.whole):
        builder.notes.append(
            f"{whole} frame(s) ETABS does not mesh where others cross them keep Run's "
            "auto-mesh off, so nothing is connected at those crossings."
        )
    p_delta_notes = preset_p_delta(result.project, e2k)
    floor_notes, floor_dropped = apply_floors(
        result, builder.floors, builder.elevation, builder.mass, builder.self_weight
    )
    for key, n in floor_dropped.items():
        builder.dropped[key] += n
    joint_notes, joint_dropped = hold_free_joints(result.project)
    floor_notes += joint_notes + p_delta_notes
    keep_etabs_labels(result.project, builder.tables, e2k)
    if (support := vertical_support_note(result.project)) is not None:
        floor_notes.append(support)
    if tied := sum(1 for f in builder.floors if f.diaphragm == FLOOR_DIAPHRAGM):
        floor_notes.append(
            f"{tied} floor(s) without a diaphragm tie their storey's joints as a rigid "
            f"diaphragm ({FLOOR_DIAPHRAGM!r}), as ETABS stiffens a floor in its plane."
        )
    preferences = e2k.records("STEEL DESIGN PREFERENCES", "STEELPREFERENCE")
    floor_notes += direct_analysis_note([r.values for r in preferences])
    if builder.merged_joints:
        floor_notes.append(
            f"{builder.merged_joints} joint(s) within 5 mm of another one were merged "
            "with it, as ETABS joins them."
        )
    for pattern in result.project.load_patterns:
        if pattern.name in builder.lateral and is_empty(pattern):
            builder.dropped["automatic seismic, wind or notional load (pattern left empty)"] += 1
    for k, case in enumerate(result.project.analyses):
        if isinstance(case, StaticCase) and case.system == "BandGeneral":
            result.project.analyses[k] = case.model_copy(update={"system": IMPORTED_SYSTEM})
    builder.dropped.update(joint_dropped)
    for key, n in builder.dropped.items():
        result.dropped[key] += n
    result.notes.extend(floor_notes)
    notes = [*builder.notes, *result.notes]
    return EtabsImport(result=result, storeys=storeys, notes=notes, dropped=builder.dropped)


def import_e2k(path: str | Path, *, units: UnitSystem | None = None) -> EtabsImport:
    """:func:`read_e2k` then :func:`e2k_to_project`.

    Raises:
        EtabsTextError: the file is not an ETABS text, or a value in it cannot be read.
    """
    try:
        return e2k_to_project(read_e2k(path), units=units)
    except ValueError as exc:  # a word where a number goes
        raise EtabsTextError(f"{Path(path).name}: {exc}") from exc
