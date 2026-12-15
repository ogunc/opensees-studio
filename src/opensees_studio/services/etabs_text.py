"""Import an ETABS text file (``.e2k``) as a new project.

Written from the published description of the ETABS text format, by hand: no
file ETABS generated is in the repository or was used to write it, the same
clean-room rule as :mod:`services.sap2000_text`.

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

Sections read: CONTROLS (units), STORIES, GRIDS, DIAPHRAGM NAMES, MATERIAL
PROPERTIES, FRAME SECTIONS, POINT COORDINATES, LINE CONNECTIVITIES, POINT
ASSIGNS, LINE ASSIGNS, LOAD PATTERNS, POINT OBJECT LOADS, FRAME OBJECT LOADS,
LOAD CASES and LOAD COMBINATIONS. Areas (floors, walls) and their loads are
counted and reported, not imported.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from opensees_studio.core.storeys import Storey
from opensees_studio.core.units import UnitSystem
from opensees_studio.services.sap2000_text import (
    S2kFile,
    S2kRow,
    Sap2000Import,
    Sap2000TextError,
    s2k_to_project,
    unit_scale,
)


class EtabsTextError(RuntimeError):
    """The file is not an ETABS text file the importer can read."""


_SECTION = re.compile(r"^\$\s*(?P<name>.+?)\s*$")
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
    "GENERAL": "General",
}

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
            i += 1
        i += 1
    return E2kRecord(keyword, names, values, numbers, number, kind)


def parse_e2k(text: str, path: Path | str = "model.e2k") -> E2kFile:
    """Split ETABS text into sections of records."""
    sections: dict[str, list[E2kRecord]] = {}
    current: list[E2kRecord] | None = None
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        match = _SECTION.match(line)
        if match:
            current = sections.setdefault(match["name"].upper(), [])
            continue
        if current is None or line.startswith(";"):
            continue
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
    raw = source.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    return parse_e2k(text, source)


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


class _Builder:
    """Places every object on its storeys and writes the SAP2000 tables."""

    def __init__(self, e2k: E2kFile) -> None:
        self.e2k = e2k
        self.tables: dict[str, list[S2kRow]] = {}
        self.dropped: Counter[str] = Counter()
        self.notes: list[str] = []
        self.joints: dict[tuple[str, str], str] = {}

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
        self.points = {
            r.names[0]: (float(r.numbers[0]), float(r.numbers[1]))
            for r in self.e2k.records("POINT COORDINATES", "POINT")
            if r.names and len(r.numbers) >= 2
        }
        self.materials()
        self.sections()
        self.patterns()
        self.lines()
        self.point_assigns()
        self.point_loads()
        self.frame_loads()
        self.cases()
        self.combinations()
        for keyword in ("AREA",):
            n = len(self.e2k.records("AREA CONNECTIVITIES", keyword))
            if n:
                self.dropped["area object (floor or wall)"] += n
        n = len(self.e2k.records("SHELL OBJECT LOADS"))
        if n:
            self.dropped["area load"] += n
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
                self.dropped[f"frame section of shape {v.get('SHAPE', '?')!r}"] += 1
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
            if shape in ("I/Wide Flange",):
                fields.setdefault("t2b", fields.get("t2", "0"))
                fields.setdefault("tfb", fields.get("tf", "0"))
            self.row("FRAME SECTION PROPERTIES 01 - GENERAL", lines[name], **fields)

    def patterns(self) -> None:
        for r in self.e2k.records("LOAD PATTERNS", "LOADPATTERN"):
            if not r.names:
                continue
            kind = _PATTERN_TYPES.get(r.values.get("TYPE", "").upper(), "Other")
            self.row(
                "LOAD PATTERN DEFINITIONS",
                r.line,
                LoadPat=r.names[0],
                DesignType=kind,
                SelfWtMult=r.values.get("SELFWEIGHT", "0"),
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
            z = self.elevation[storey]
            self.joints[key] = name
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
            name = f"{line_name}@{storey}"
            self.frames[(line_name, storey)] = name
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
        for r in self.e2k.records("LOAD CASES", "LOADCASE"):
            if not r.names:
                continue
            name = r.names[0]
            if "TYPE" in r.values:
                kind = r.values["TYPE"].upper()
                sap = "LinStatic" if kind == "LINEAR STATIC" else r.values["TYPE"]
                self.row("LOAD CASE DEFINITIONS", r.line, Case=name, Type=sap, InitialCond="Zero")
            if "LOADPAT" in r.values:
                self.row(
                    "CASE - STATIC 1 - LOAD ASSIGNMENTS",
                    r.line,
                    Case=name,
                    LoadType="Load pattern",
                    LoadName=r.values["LOADPAT"],
                    LoadSF=r.values.get("SF", "1"),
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
    for key, n in builder.dropped.items():
        result.dropped[key] += n
    notes = [*builder.notes]
    return EtabsImport(result=result, storeys=storeys, notes=notes, dropped=builder.dropped)


def import_e2k(path: str | Path, *, units: UnitSystem | None = None) -> EtabsImport:
    """:func:`read_e2k` then :func:`e2k_to_project`."""
    return e2k_to_project(read_e2k(path), units=units)
