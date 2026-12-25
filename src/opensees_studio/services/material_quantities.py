"""Material quantities: how much steel, concrete and reinforcement the model is made of.

One row per kind of material, material, section and kind of element, in SI
whatever the project's units (lengths in m, areas in m², volumes in m³, masses
in kg), the units a quantity takeoff is priced in:

* **Frames and trusses**: count, total length, volume (gross area times length)
  and mass. The area is the elastic section's ``A``, the patches of a fibre
  section (the concrete of an RC section), the member's own ``A`` (a
  ``BeamWithHinges``, a truss bar) or, for a non-prismatic member, the mean of
  its segments' areas over its length.
* **Shells and plane quads**: count, area of the faces, volume (area times
  thickness) and mass.
* **Reinforcement**: the longitudinal bars of an RC member, read from its fibre
  section (the bars of the layers and the steel fibres), or from the fibre
  section a wizard's elastic twin ``<name> (elastic, …)`` stands for, without
  stirrups or ties. The beams and columns Design → Concrete Reinforcement Design
  gave bars to count the bars of :mod:`services.bar_schedule` instead, whole:
  laps, hooks, stirrups and ties. A design that keeps its bars elsewhere adds
  its rows through :func:`register_reinforcement_source`.

The kind of a material is the steel design's (:mod:`core.material_kinds`):
steel, concrete, or masonry when a concrete-like material is named as one (CMU,
block, brick, *mampostería*). An elastic frame or shell section without a
material is steel when its modulus is between 150 and 250 GPa and concrete
when it is between 12 and 60 GPa (a "rigid" member is of no known kind). A material of no known kind gets a mass only from the
section's weight per volume.

The mass comes from the weight per volume the self weight uses (the section's
``unit_weight``), else the material's mass density, else a nominal density
(7850 kg/m³ steel, 2400 concrete, 2000 masonry), and the row says so.

Floor areas: the floor panels of the load patterns (Assign → Floor Load), each
panel once whatever the number of patterns that load it, by elevation. The slab
itself is never modelled, so this is the area to price it by.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.geometry.elements import (
    FRAME_ELEMENT_CLASSES,
    SHELL_ELEMENT_CLASSES,
    BeamWithHingesElement,
    QuadElement,
)
from opensees_studio.core.geometry.quadrature import face_tributary_areas
from opensees_studio.core.labels import label_of
from opensees_studio.core.material_kinds import is_steel
from opensees_studio.core.ribbed_slab import concrete_volume, ribbed_of
from opensees_studio.core.sections import (
    SHELL_SECTION_CLASSES,
    ElasticMembranePlateSection,
    ElasticSection,
    FiberSection,
    LayeredShellSection,
    NonprismaticSection,
    PlateFiberSection,
    RectangularPatch,
    SectionAggregator,
)
from opensees_studio.core.self_weight import TRUSS_CLASSES
from opensees_studio.core.units import (
    UnitSystem,
    density_scale,
    metres_per_unit,
    newtons_per_unit,
    stress_scale,
)

STANDARD_GRAVITY = 9.80665

STEEL = "Steel"
CONCRETE = "Concrete"
MASONRY = "Masonry"
REINFORCEMENT = "Reinforcement"
OTHER = "Other"
KINDS = (STEEL, CONCRETE, MASONRY, REINFORCEMENT, OTHER)
"""The kinds of material, in the order the tables list them."""

NOMINAL_DENSITY = {STEEL: 7850.0, REINFORCEMENT: 7850.0, CONCRETE: 2400.0, MASONRY: 2000.0}
"""kg/m³ when neither the section nor the material gives one."""

STEEL_MODULI = (150e9, 250e9)
"""Pa: a section without a material is steel with a modulus within these…"""
CONCRETE_MODULI = (12e9, 60e9)
"""…and concrete within these (Pa); anything else is of no known kind."""

_MASONRY_WORDS = ("cmu", "mason", "mamp", "block", "bloque", "brick", "ladrillo")
_STEEL_WORDS = ("steel", "acero")
_CONCRETE_WORDS = ("concrete", "concreto", "hormig", "conc")


@dataclass(frozen=True)
class QuantityRow:
    """One kind of material, material, section and kind of element."""

    kind: str
    """One of :data:`KINDS`."""
    material: str
    section: str
    element: str
    """``Frame``, ``Truss``, ``Shell``, ``Plane`` or ``Bars``."""
    count: int
    length: float = 0.0
    """m, total (frames, trusses, bars)."""
    area: float = 0.0
    """m², total (shells and quads)."""
    volume: float = 0.0
    """m³."""
    mass: float | None = None
    """kg; None when nothing gives a density (a material of no known kind)."""
    density_source: str = ""
    """``section``, ``material`` or ``nominal``: where the density came from."""


@dataclass(frozen=True)
class FloorArea:
    """The floor panels at one elevation."""

    elevation: float
    """m."""
    panels: int
    area: float
    """m²."""


@dataclass
class MaterialQuantities:
    rows: list[QuantityRow] = field(default_factory=list)
    floors: list[FloorArea] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def by_material(self) -> list[QuantityRow]:
        """One row per kind and material: the rows of :attr:`rows` added up."""
        groups: dict[tuple[str, str], list[QuantityRow]] = {}
        for row in self.rows:
            groups.setdefault((row.kind, row.material), []).append(row)
        out = []
        for (kind, material), rows in sorted(groups.items(), key=_kind_order):
            masses = [r.mass for r in rows]
            out.append(
                QuantityRow(
                    kind,
                    material,
                    "",
                    "",
                    sum(r.count for r in rows),
                    sum(r.length for r in rows),
                    sum(r.area for r in rows),
                    sum(r.volume for r in rows),
                    None if any(m is None for m in masses) else sum(m or 0.0 for m in masses),
                    ", ".join(sorted({r.density_source for r in rows if r.density_source})),
                )
            )
        return out

    def total_mass(self, kind: str) -> float:
        """kg of every row of ``kind`` that has a mass."""
        return sum(r.mass or 0.0 for r in self.rows if r.kind == kind)


def _kind_order(item: tuple[tuple[str, str], Any]) -> tuple[int, str]:
    kind, material = item[0]
    return (KINDS.index(kind) if kind in KINDS else len(KINDS), material)


ReinforcementSource = Callable[[Any], Iterable[QuantityRow]]
_REINFORCEMENT_SOURCES: list[ReinforcementSource] = []


def register_reinforcement_source(source: ReinforcementSource) -> ReinforcementSource:
    """Add rows of reinforcement a design keeps outside the fibre sections.

    ``source(project)`` returns :class:`QuantityRow` objects of kind
    :data:`REINFORCEMENT` (stirrups, or the bars of a design that does not
    write fibre sections). Usable as a decorator.
    """
    if source not in _REINFORCEMENT_SOURCES:
        _REINFORCEMENT_SOURCES.append(source)
    return source


def unregister_reinforcement_source(source: ReinforcementSource) -> None:
    if source in _REINFORCEMENT_SOURCES:
        _REINFORCEMENT_SOURCES.remove(source)


# ─────────────────────────── materials ───────────────────────────
def material_kind(material: Any) -> str:
    """:data:`STEEL`, :data:`CONCRETE`, :data:`MASONRY` or :data:`OTHER`.

    The steel design's reading first; a material that says nothing there is
    known by its name (steel, acero, concrete, concreto, hormigón, CMU, block…).
    """
    if material is None:
        return OTHER
    name = str(getattr(material, "name", "") or "").lower()
    steel = is_steel(material)
    if steel:
        return STEEL
    if steel is False:
        return MASONRY if any(word in name for word in _MASONRY_WORDS) else CONCRETE
    for kind, words in (
        (MASONRY, _MASONRY_WORDS),
        (STEEL, _STEEL_WORDS),
        (CONCRETE, _CONCRETE_WORDS),
    ):
        if any(word in name for word in words):
            return kind
    return OTHER


def _material_name(material: Any) -> str:
    if material is None:
        return "-"
    return str(getattr(material, "name", "") or f"{material.type} {material.id}")


class _Context:
    def __init__(self, project: Any) -> None:
        self.project = project
        units: UnitSystem = project.meta.units
        self.metres = metres_per_unit(units)
        self.weight_to_density = newtons_per_unit(units) / STANDARD_GRAVITY / self.metres**3
        self.rho_to_si = density_scale(units, UnitSystem.SI_M_N)
        self.pascal = stress_scale(units, UnitSystem.SI_M_N)
        self.sections = {s.id: s for s in project.sections}
        self.materials = {m.id: m for m in project.materials}
        self.coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}

    def kind_by_modulus(self, modulus: float) -> str:
        """The kind of a section that names no material, from its modulus."""
        pascal = modulus * self.pascal
        for kind, (low, high) in ((STEEL, STEEL_MODULI), (CONCRETE, CONCRETE_MODULI)):
            if low <= pascal <= high:
                return kind
        return OTHER

    def density(self, kind: str, unit_weight: float, material: Any) -> tuple[float | None, str]:
        """kg/m³ and where it came from."""
        if unit_weight > 0.0:
            return unit_weight * self.weight_to_density, "section"
        rho = float(getattr(material, "rho", 0.0) or 0.0) if material is not None else 0.0
        if rho > 0.0 and kind != OTHER and getattr(material, "type", "") == "ElasticIsotropic":
            return rho * self.rho_to_si, "material"
        if kind in NOMINAL_DENSITY:
            return NOMINAL_DENSITY[kind], "nominal"
        return None, ""


# ─────────────────────────── sections ───────────────────────────
@dataclass(frozen=True)
class _Part:
    """One material of a member's cross-section: its area (model units²)."""

    kind: str
    material: Any
    area: float
    unit_weight: float = 0.0


def _section_name(section: Any) -> str:
    return str(getattr(section, "name", "") or f"SEC {section.id}")


def _patch_area(patch: Any) -> float:
    if isinstance(patch, RectangularPatch):
        return float(abs(patch.y_j - patch.y_i) * abs(patch.z_j - patch.z_i))
    sweep = min(abs(patch.end_angle - patch.start_angle), 360.0) / 360.0
    return float(math.pi * (patch.r_outer**2 - patch.r_inner**2) * sweep)


def _fibre_parts(ctx: _Context, section: FiberSection, *, concrete_too: bool = True) -> list[_Part]:
    """The concrete (or steel) of the patches, then the bars of the layers and fibres."""
    patches: dict[int, float] = {}
    for patch in section.patches:
        patches[patch.material_id] = patches.get(patch.material_id, 0.0) + _patch_area(patch)
    bars: dict[int, float] = {}
    for layer in section.layers:
        bars[layer.material_id] = bars.get(layer.material_id, 0.0) + layer.n_bars * layer.bar_area
    for fibre in section.fibres:
        bars[fibre.material_id] = bars.get(fibre.material_id, 0.0) + fibre.area
    kinds = {mid: material_kind(ctx.materials.get(mid)) for mid in {*patches, *bars}}
    reinforced = any(kinds[mid] in (CONCRETE, MASONRY) for mid in patches)
    parts: list[_Part] = []
    if concrete_too:
        parts += [
            _Part(kinds[mid], ctx.materials.get(mid), area, section.unit_weight)
            for mid, area in patches.items()
        ]
    for mid, area in bars.items():
        kind = kinds[mid]
        if reinforced and kind == STEEL:
            kind = REINFORCEMENT
        elif not concrete_too:
            continue
        parts.append(_Part(kind, ctx.materials.get(mid), area))
    return parts


def _twin_fibre(ctx: _Context, section: Any) -> FiberSection | None:
    """The fibre section the Concrete Section Wizard's ``<name> (elastic, …)`` stands for."""
    name = str(getattr(section, "name", "") or "")
    if not isinstance(section, ElasticSection) or " (elastic" not in name:
        return None
    stem = name.split(" (elastic")[0]
    return next(
        (s for s in ctx.sections.values() if isinstance(s, FiberSection) and s.name == stem),
        None,
    )


def _section_parts(
    ctx: _Context, section_id: int, length: float, seen: frozenset[int] = frozenset()
) -> list[_Part]:
    section = ctx.sections.get(section_id)
    if section is None or section_id in seen:
        return []
    if isinstance(section, ElasticSection):
        material = ctx.materials.get(section.material_id) if section.material_id else None
        kind = material_kind(material) if material is not None else ctx.kind_by_modulus(section.E)
        parts = [_Part(kind, material, section.A, section.unit_weight)]
        twin = _twin_fibre(ctx, section)
        if twin is not None and parts[0].kind in (CONCRETE, MASONRY):
            parts += _fibre_parts(ctx, twin, concrete_too=False)
        return parts
    if isinstance(section, FiberSection):
        return _fibre_parts(ctx, section)
    if isinstance(section, SectionAggregator) and section.section_id is not None:
        return _section_parts(ctx, section.section_id, length, seen | {section_id})
    if isinstance(section, NonprismaticSection):
        return _nonprismatic_parts(ctx, section, length, seen | {section_id})
    return []


def _nonprismatic_parts(
    ctx: _Context, section: NonprismaticSection, length: float, seen: frozenset[int]
) -> list[_Part]:
    """The parts of the end sections of every segment, each weighted by its share of the length."""
    shares = [
        (seg, seg.length / length if seg.length_type == "absolute" and length > 0 else seg.length)
        for seg in section.segments
    ]
    total = sum(share for _seg, share in shares) or 1.0
    merged: dict[tuple[str, int], _Part] = {}
    for seg, share in shares:
        for end in (seg.start_section_id, seg.end_section_id):
            for part in _section_parts(ctx, end, length, seen):
                key = (part.kind, getattr(part.material, "id", 0))
                weight = 0.5 * share / total
                old = merged.get(key)
                merged[key] = _Part(
                    part.kind,
                    part.material,
                    (old.area if old else 0.0) + part.area * weight,
                    part.unit_weight,
                )
    return list(merged.values())


def _shell_parts(ctx: _Context, section: Any) -> list[_Part]:
    """Per unit area: thickness by material."""
    if isinstance(section, ElasticMembranePlateSection):
        return [_Part(ctx.kind_by_modulus(section.E), None, section.h, section.unit_weight)]
    if isinstance(section, PlateFiberSection):
        material = ctx.materials.get(section.material_id)
        return [_Part(_plate_kind(ctx, material), material, section.h, section.unit_weight)]
    ribs = ribbed_of(ctx.project, section.id)
    if ribs is not None and isinstance(section, LayeredShellSection):
        # The layers are equivalent: the concrete is that of the topping and the ribs.
        return [_Part(CONCRETE, None, concrete_volume(ribs))]
    if isinstance(section, LayeredShellSection):
        layers: dict[int, float] = {}
        for layer in section.layers:
            layers[layer.material_id] = layers.get(layer.material_id, 0.0) + layer.thickness
        parts = []
        for mid, thickness in layers.items():
            material = ctx.materials.get(mid)
            kind = _plate_kind(ctx, material)
            parts.append(_Part(kind, material, thickness, section.unit_weight))
        if any(p.kind in (CONCRETE, MASONRY) for p in parts):
            parts = [
                _Part(REINFORCEMENT, p.material, p.area) if p.kind == STEEL else p for p in parts
            ]
        return parts
    return []


def _plate_kind(ctx: _Context, material: Any, depth: int = 0) -> str:
    """A plate material's kind: through what it wraps (PlateFiber of a 3D one, PlateRebar)."""
    if material is None or depth > 4:
        return OTHER
    kind = material_kind(material)
    if kind != OTHER:
        return kind
    if material.type == "PlateRebar":
        return STEEL
    inner = getattr(material, "material_id", None) or getattr(material, "matTag", None)
    if isinstance(inner, int):
        return _plate_kind(ctx, ctx.materials.get(inner), depth + 1)
    return OTHER


# ─────────────────────────── elements ───────────────────────────
def _member_parts(ctx: _Context, element: Any, length: float) -> tuple[str, list[_Part]]:
    """``(section label, parts)`` of a frame or truss."""
    if isinstance(element, TRUSS_CLASSES):
        material = ctx.materials.get(element.material_id)
        kind = material_kind(material)
        return f"A = {_mm2(ctx, element.area)} mm²", [
            _Part(kind, material, element.area, element.unit_weight)
        ]
    if isinstance(element, BeamWithHingesElement):
        # The interior's own area, of the material the hinge sections are made of.
        hinge = _section_parts(ctx, element.section_i_id, length)
        main = next((p for p in hinge if p.kind != REINFORCEMENT), None)
        material = main.material if main is not None else None
        kind = main.kind if main is not None else ctx.kind_by_modulus(element.E)
        label = f"A = {_mm2(ctx, element.A)} mm²"
        return label, [_Part(kind, material, element.A, element.unit_weight)]
    section = ctx.sections.get(element.section_id)
    if section is None:
        return "-", []
    if is_rigid(section):
        return RIGID, []
    return _section_name(section), _section_parts(ctx, section.id, length)


RIGID = "rigid"


def kind_name(element: Any) -> str:
    return "truss" if isinstance(element, TRUSS_CLASSES) else "frame"


def is_rigid(section: Any) -> bool:
    """A section named rigid (a stiff dummy member): not a quantity of anything."""
    name = str(getattr(section, "name", "") or "").lower()
    return "rigid" in name or "rígid" in name


def _mm2(ctx: _Context, area: float) -> str:
    return f"{area * (ctx.metres * 1000.0) ** 2:.0f}"


def _designed_bars(project: Any) -> list[QuantityRow]:
    """The bars Design → Concrete Reinforcement Design saved, from the bending schedule."""
    from opensees_studio.services.bar_schedule_tables import reinforcement_totals

    return [
        QuantityRow(REINFORCEMENT, bar, kind, "Bars", pieces, length, 0.0, volume, mass, "nominal")
        for kind, bar, pieces, length, volume, mass in reinforcement_totals(project)
    ]


def material_quantities(project: Any) -> MaterialQuantities:
    """Every member, shell and plane element of ``project`` added up by material and section."""
    ctx = _Context(project)
    acc: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    skipped: dict[str, int] = {}
    no_section: list[str] = []
    bars = _designed_bars(project)
    scheduled = {d.element_id for d in project.design.concrete.members} if bars else set()

    def add(
        part: _Part,
        section: str,
        element: str,
        volume: float,
        length: float = 0.0,
        area: float = 0.0,
    ) -> None:
        key = (part.kind, _material_name(part.material), section, element)
        entry = acc.setdefault(
            key,
            {"count": 0, "length": 0.0, "area": 0.0, "volume": 0.0, "mass": 0.0, "sources": set()},
        )
        density, source = ctx.density(part.kind, part.unit_weight, part.material)
        entry["count"] += 1
        entry["length"] += length
        entry["area"] += area
        entry["volume"] += volume
        if density is None or entry["mass"] is None:
            entry["mass"] = None
        else:
            entry["mass"] += density * volume
        entry["sources"].add(source)

    for element in project.elements:
        if isinstance(element, FRAME_ELEMENT_CLASSES + TRUSS_CLASSES):
            ends = [ctx.coords.get(nid) for nid in element.nodes]
            if len(ends) != 2 or ends[0] is None or ends[1] is None:
                continue
            length_model = float(np.linalg.norm(ends[1] - ends[0]))
            length = length_model * ctx.metres
            section, parts = _member_parts(ctx, element, length_model)
            if section == RIGID:
                skipped["rigid " + kind_name(element)] = (
                    skipped.get("rigid " + kind_name(element), 0) + 1
                )
                continue
            if not parts:
                no_section.append(label_of(project, "element", element.id))
                continue
            kind_of = "Truss" if isinstance(element, TRUSS_CLASSES) else "Frame"
            for part in parts:
                if part.kind == REINFORCEMENT and element.id in scheduled:
                    continue  # its designed bars come from the bending schedule
                element_kind = "Bars" if part.kind == REINFORCEMENT else kind_of
                volume = part.area * ctx.metres**2 * length
                add(part, section, element_kind, volume, length=length)
            continue
        if isinstance(element, (*SHELL_ELEMENT_CLASSES, QuadElement)):
            points = np.array([ctx.coords[nid] for nid in element.nodes if nid in ctx.coords])
            if len(points) != len(element.nodes):
                continue
            face = float(face_tributary_areas(points).sum()) * ctx.metres**2
            if isinstance(element, QuadElement):
                material = ctx.materials.get(element.material_id)
                parts = [_Part(material_kind(material), material, element.thickness)]
                section = f"t = {element.thickness * ctx.metres * 1000.0:.0f} mm"
            else:
                shell = ctx.sections.get(element.section_id)
                parts = _shell_parts(ctx, shell) if isinstance(shell, SHELL_SECTION_CLASSES) else []
                section = _section_name(shell) if shell is not None else "-"
            if not parts:
                no_section.append(label_of(project, "element", element.id))
                continue
            element_kind = "Plane" if isinstance(element, QuadElement) else "Shell"
            for i, part in enumerate(parts):
                # A layered shell's area counts once, with its first layer.
                volume = face * part.area * ctx.metres
                add(part, section, element_kind, volume, area=face if i == 0 else 0.0)
            continue
        skipped[element.type] = skipped.get(element.type, 0) + 1

    result = MaterialQuantities()
    for (kind, material, section, element), entry in acc.items():
        result.rows.append(
            QuantityRow(
                kind,
                material,
                section,
                element,
                int(entry["count"]),
                float(entry["length"]),
                float(entry["area"]),
                float(entry["volume"]),
                entry["mass"],
                ", ".join(sorted(entry["sources"] - {""})),
            )
        )
    result.rows += bars
    for source in list(_REINFORCEMENT_SOURCES):
        result.rows += list(source(project))
    result.rows.sort(
        key=lambda r: (
            KINDS.index(r.kind) if r.kind in KINDS else len(KINDS),
            r.material,
            r.section,
            r.element,
        )
    )
    result.floors = floor_areas(project)
    if skipped:
        listed = ", ".join(f"{t} ({n})" for t, n in sorted(skipped.items()))
        result.notes.append(f"Not counted: {listed}.")
    if no_section:
        result.notes.append(
            "Without a section or material to measure: " + ", ".join(no_section[:20]) + "."
        )
    if bars:
        result.notes.append(
            "Reinforcement of the designed beams and columns: every bar of the bending schedule, "
            "with laps, hooks, stirrups and ties."
        )
    if any(r.kind == REINFORCEMENT and r not in bars for r in result.rows):
        result.notes.append(
            "Reinforcement: the longitudinal bars of the fibre sections, without laps, hooks, "
            "stirrups or ties."
        )
    elif not bars and any(r.kind == CONCRETE for r in result.rows):
        result.notes.append(
            "The concrete has no bars in the model (no fibre sections): "
            "the reinforcement is not counted."
        )
    if any("nominal" in r.density_source for r in result.rows):
        result.notes.append(
            "Mass from a nominal density (7850 kg/m³ steel, 2400 concrete, 2000 masonry) "
            "where neither the section nor the material gives one."
        )
    return result


# ─────────────────────────── floors ───────────────────────────
def floor_areas(project: Any) -> list[FloorArea]:
    """The floor panels of every load pattern, each once, added up by elevation."""
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    metres = metres_per_unit(project.meta.units)
    panels: dict[frozenset[int], tuple[float, float]] = {}
    for pattern in project.load_patterns:
        for panel in getattr(pattern, "floor_loads", []):
            key = frozenset(panel.nodes)
            if key in panels or not all(n in coords for n in panel.nodes):
                continue
            points = np.array([coords[n] for n in panel.nodes])
            area = float(face_tributary_areas(points).sum()) * metres**2
            elevation = float(points[:, 2].mean()) * metres
            panels[key] = (round(elevation, 3), area)
    levels: dict[float, list[float]] = {}
    for elevation, area in panels.values():
        levels.setdefault(elevation, []).append(area)
    return [FloorArea(z, len(areas), sum(areas)) for z, areas in sorted(levels.items())]
