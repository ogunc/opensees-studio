"""Design → Slabs: strips, two-way shear and deflection of a slab modelled with shells.

For each :class:`~core.design.slab_model.SlabDesign`:

* **Strips.** The moment of every strip at every station
  (:func:`services.slab_strips.strip_moments`) is summed over each strength
  load set's cases; the envelope's largest sagging moment sets the bottom bars
  and the largest hogging moment the top bars (:func:`core.design.slab.strip_steel`).
  The ratio is ``Mu / φ Mn`` with the bars chosen. The station that governs is
  the one that needs the most steel, with the width the slab has there: beside an
  opening the bars go into what is left of the strip. Shells of another section
  inside the strip (a drop panel) are a row of their own, with their thickness.
* **Openings** (:mod:`.slab_opening_checks`): the bars each one interrupts in the
  strips it cuts, to be added at its sides (8.5.4.2).
* **Two-way shear** at each column (:mod:`core.design.two_way_shear`): ``Vu``
  and the unbalanced moments are what the column or columns at the joint take
  from it, read from their end forces; ``vu = Vu / (b0 d) + γvx |Msc,x| c / Jcx
  + γvy |Msc,y| c / Jcy`` (the two directions added, R8.4.4.2.3). An opening
  within ``4h`` takes part of the section away (22.6.4.3,
  :mod:`core.design.slab_openings`).
* **Deflection** of each strip under the service and the sustained load
  sets: the largest deflection of the joints on the strip's axis relative to
  the chord between its ends, scaled by ``Ig / Ie`` (24.2.3.7: the average of
  ``Ie`` at the largest sagging and hogging service moments, with the bars
  chosen) and given its long-term part (24.2.4.1).

``d`` is the mean of the two layers: ``h - cover - db/2`` with ``cover`` to
the centre of the outer layer. No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from opensees_studio.core.design import slab, two_way_shear
from opensees_studio.core.design.settings_base import DesignLoadSet
from opensees_studio.core.design.slab_model import SlabColumnSpec, SlabDesign, SlabStripSpec
from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.core.labels import node_label
from opensees_studio.core.number_format import format_number
from opensees_studio.core.pattern_live_load import stale_note
from opensees_studio.core.ribbed_slab import ribbed_of
from opensees_studio.core.units import UnitSystem, force_scale, length_scale, stress_scale
from opensees_studio.services.results import StaticResults
from opensees_studio.services.slab_opening_checks import (
    OpeningRow,
    SlabRegion,
    opening_rows,
    punching_section,
    slab_region,
)
from opensees_studio.services.slab_sections import (
    Part,
    RibbedPart,
    SolidPart,
    ribbed_part,
    ribs_direction,
)
from opensees_studio.services.slab_strips import (
    Cut,
    Strip,
    axis_deflection,
    strip_cuts,
)
from opensees_studio.services.steel_design import (
    UnsupportedLoadSetError,
    default_load_sets,
    expand,
    load_set_label,
)

Alternative = tuple[str, dict[int, float]]
_Cuts = dict[int, list[tuple[float, dict[int, Cut]]]]
"""Case id → the cuts of one strip, station by station."""


@dataclass(frozen=True)
class _Scales:
    length: float
    force: float
    stress: float


def _scales(units: UnitSystem) -> _Scales:
    target = UnitSystem.SI_MM_N
    return _Scales(
        length_scale(units, target), force_scale(units, target), stress_scale(units, target)
    )


@dataclass
class StripRow:
    strip: str
    face: str
    """``Bottom`` (sagging) or ``Top`` (hogging)."""
    station: float
    """Distance along the strip, project units."""
    mu: float
    """N·mm."""
    load: str
    steel: slab.StripSteel
    phi_mn: float
    section_id: int = 0
    """The shell section these bars are for."""

    @property
    def ratio(self) -> float:
        if self.mu == 0.0:
            return 0.0
        return abs(self.mu) / self.phi_mn if self.phi_mn > 0.0 else math.inf


@dataclass
class RibShearRow:
    """One-way shear of the ribs of a strip."""

    strip: str
    station: float
    vu: float
    """N, one rib."""
    phi_vc: float
    bw: float
    d: float
    load: str

    @property
    def ratio(self) -> float:
        if self.vu == 0.0:
            return 0.0
        return self.vu / self.phi_vc if self.phi_vc > 0.0 else math.inf


@dataclass
class PunchingRow:
    node_id: int
    label: str
    load: str
    vu: float
    """N."""
    msc_x: float
    """N·mm, bending along X."""
    msc_y: float
    stress: float
    """MPa."""
    phi_vc: float
    b0: float
    d: float
    lost: float = 0.0
    """Length of ``b0`` that openings take, mm (22.6.4.3)."""

    @property
    def ratio(self) -> float:
        return self.stress / self.phi_vc if self.phi_vc > 0.0 else math.inf


@dataclass
class DeflectionRow:
    strip: str
    deflection: slab.StripDeflection

    @property
    def ratio(self) -> float:
        d = self.deflection
        return max(d.live / d.live_limit, d.long_term / d.long_term_limit)


@dataclass
class SlabReport:
    design: SlabDesign
    strips: list[StripRow] = field(default_factory=list)
    punching: list[PunchingRow] = field(default_factory=list)
    deflections: list[DeflectionRow] = field(default_factory=list)
    openings: list[OpeningRow] = field(default_factory=list)
    rib_shear: list[RibShearRow] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def worst(self) -> float:
        ratios = [r.ratio for r in self.strips]
        ratios += [r.ratio for r in self.punching]
        ratios += [r.ratio for r in self.rib_shear]
        ratios += [r.ratio for r in self.deflections]
        return max(ratios, default=0.0)


# ───────────────────────────── loads ─────────────────────────────
def _alternatives(
    project: Any, results: Mapping[int, Any], sets: Sequence[DesignLoadSet], notes: list[str]
) -> list[Alternative]:
    out: list[Alternative] = []
    skipped: list[str] = []
    for load_set in sets:
        label = load_set_label(project, load_set)
        try:
            options = expand(project, load_set.source, load_set.ref_id)
        except UnsupportedLoadSetError:
            skipped.append(label)
            continue
        if any(not isinstance(results.get(cid), StaticResults) for alt in options for cid in alt):
            skipped.append(label)
            continue
        out += [(label, alt) for alt in options]
    if skipped:
        notes.append(f"Not checked (no static results or no signed demands): {', '.join(skipped)}.")
    return out


def column_transfer(project: Any, results: StaticResults, node_id: int) -> np.ndarray:
    """Global force and moment ``(Fx, Fy, Fz, Mx, My, Mz)`` the slab hands to the columns at a joint.

    The sum over the vertical frame members meeting at the joint of the end force
    each takes from the joint (``localForce`` turned to global axes).
    """
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    total = np.zeros(6)
    for element in project.elements:
        nodes = tuple(element.nodes)
        if len(nodes) != 2 or node_id not in nodes or element.id not in results.element_forces:
            continue
        axes = frame_local_axes(
            3,
            coords[nodes[0]].tolist(),
            coords[nodes[1]].tolist(),
            float(getattr(element, "local_axis_angle", 0.0) or 0.0),
        )
        if axes is None or abs(float(axes[0][2])) < 0.9:
            continue  # a beam or a brace, not a column
        row = np.asarray(results.element_forces[element.id], dtype=float)[-1]
        if row.size < 12:
            continue
        k = 0 if nodes[0] == node_id else 6
        x, y, z = axes
        force = row[k] * x + row[k + 1] * y + row[k + 2] * z
        moment = row[k + 3] * x + row[k + 4] * y + row[k + 5] * z
        total[:3] += force
        total[3:] += moment
    return total


def _strip(spec: SlabStripSpec, elevation: float) -> Strip:
    return Strip(spec.name, spec.start, spec.end, spec.width_left, spec.width_right, elevation)


# ───────────────────────────── the check ─────────────────────────────
def _depth(design: SlabDesign, s: _Scales) -> tuple[float, float, float]:
    h = design.thickness * s.length
    db = design.bar_diameter * s.length
    return h, h - design.cover * s.length - db / 2.0, math.pi * db**2 / 4.0


@dataclass(frozen=True)
class _Designed:
    """The part of a strip on one section, with the bars its two faces got."""

    part: Part
    bottom: slab.StripSteel
    top: slab.StripSteel


def _solid(design: SlabDesign, s: _Scales) -> SolidPart:
    h, d, bar = _depth(design, s)
    return SolidPart(h, d, bar, design.fc * s.stress, design.fy * s.stress, design.lam)


def _part(
    project: Any,
    section_id: int,
    spec: SlabStripSpec,
    region: SlabRegion,
    solid: SolidPart,
    s: _Scales,
    notes: list[str],
) -> Part:
    """How the shells of a section inside a strip are designed."""
    ribs = ribbed_of(project, section_id)
    if ribs is not None:
        direction = ribs_direction(project, ribs, region.element_ids)
        if direction is not None:
            dx, dy = spec.end[0] - spec.start[0], spec.end[1] - spec.start[1]
            angle = math.degrees(math.atan2(dy, dx)) - direction
            part, off = ribbed_part(ribs, solid, angle, s.length, project.meta.units)
            if off > 10.0:
                notes.append(
                    f"{spec.name}: the strip is {off:.0f}° away from the ribs it is designed with."
                )
            return part
    if section_id == region.section_id:
        return solid
    own = getattr(_section_of(project, section_id), "h", None)
    if not own:
        return solid
    h = float(own) * s.length
    return replace(solid, h=h, d=solid.d + h - solid.h, suffix=_name(project, section_id))


def _strip_rows(
    project: Any,
    design: SlabDesign,
    alternatives: list[Alternative],
    s: _Scales,
    region: SlabRegion,
    cuts_of: Mapping[str, _Cuts],
    notes: list[str],
) -> tuple[list[StripRow], dict[str, dict[int, _Designed]]]:
    solid = _solid(design, s)
    rows: list[StripRow] = []
    designed: dict[str, dict[int, _Designed]] = {}
    for spec in design.strips:
        full = (spec.width_left + spec.width_right) * s.length
        cuts = cuts_of[spec.name]
        present = _present(cuts, region)
        designed[spec.name] = {}
        for section_id in present:
            part = _part(project, section_id, spec, region, solid, s, notes)
            if len(present) == 1 and isinstance(part, SolidPart) and part.suffix != "topping":
                part = solid  # the whole strip on one section: the thickness of the design
            name = f"{spec.name} · {part.suffix}" if part.suffix else spec.name
            best: dict[str, tuple[tuple[float, float], StripRow]] = {}
            for label, alt in alternatives:
                for station, moment, covered in _combined(cuts, alt, section_id):
                    mu = moment * s.force * s.length
                    width = covered * s.length
                    if width <= 0.0:
                        continue
                    if width > 0.999 * full:
                        width = full
                    for face, sign in (("Bottom", 1.0), ("Top", -1.0)):
                        demand = max(sign * mu, 0.0)
                        needed = part.steel(demand, width, sags=face == "Bottom")
                        # The most steel governs; without demand, the widest cut.
                        rank = (needed.required, width)
                        if face in best and rank <= best[face][0]:
                            continue
                        best[face] = (
                            rank,
                            StripRow(
                                name,
                                face,
                                station if demand else 0.0,
                                sign * demand if demand else 0.0,
                                label if demand else "",
                                needed,
                                0.0,
                                section_id,
                            ),
                        )
            if not best:
                continue
            for face in ("Bottom", "Top"):
                row = best[face][1]
                row.phi_mn = part.strength(row.steel, sags=face == "Bottom")
                rows.append(row)
            designed[spec.name][section_id] = _Designed(
                part, best["Bottom"][1].steel, best["Top"][1].steel
            )
    return rows, designed


def _present(cuts: _Cuts, region: SlabRegion) -> list[int]:
    """The sections a strip crosses, the slab's own first."""
    found = {k for of_case in cuts.values() for _s, parts in of_case for k in parts}
    return sorted(found or {region.section_id}, key=lambda k: (k != region.section_id, k))


def _shear_rows(
    alternatives: list[Alternative],
    s: _Scales,
    cuts_of: Mapping[str, _Cuts],
    designed: Mapping[str, dict[int, _Designed]],
    notes: list[str],
) -> list[RibShearRow]:
    """One-way shear of the ribs of every strip, at the station that is worst for it."""
    rows: list[RibShearRow] = []
    silent: list[str] = []
    for name, sections in designed.items():
        for section_id, done in sections.items():
            if not isinstance(done.part, RibbedPart):
                continue
            worst: RibShearRow | None = None
            for label, alt in alternatives:
                first = cuts_of[name][next(iter(alt))] if alt else []
                for k, (station, parts) in enumerate(first):
                    cut = parts.get(section_id)
                    if cut is None or cut.shear_width < 0.5 * cut.width:
                        continue  # no shear to read here
                    moment = shear = 0.0
                    for cid, factor in alt.items():
                        here = cuts_of[name][cid][k][1][section_id]
                        moment += factor * here.moment
                        shear += factor * here.shear
                    ribs = done.part.ribs(cut.shear_width * s.length)
                    steel = done.bottom if moment >= 0.0 else done.top
                    row = RibShearRow(
                        name,
                        station,
                        abs(shear) * s.force / ribs,
                        done.part.shear_strength(steel.per_rib or 0),
                        done.part.rib.web,
                        done.part.d,
                        label,
                    )
                    if worst is None or row.ratio > worst.ratio:
                        worst = row
            if worst is None:
                silent.append(name)
            else:
                rows.append(worst)
    if silent:
        notes.append(
            f"Shear of the ribs not checked in {', '.join(silent)}: only ShellMITC4 "
            "quadrilaterals give the shear of a cut."
        )
    return rows


def _section_of(project: Any, section_id: int) -> Any:
    return next((x for x in project.sections if x.id == section_id), None)


def _name(project: Any, section_id: int) -> str:
    return str(getattr(_section_of(project, section_id), "name", "") or f"section {section_id}")


def _strip_cuts(
    project: Any,
    results: Mapping[int, Any],
    strip: Strip,
    alternatives: list[Alternative],
    stations: int,
) -> _Cuts:
    """Case id → the strip's cuts, for every case the alternatives use."""
    cases = sorted({cid for _label, alt in alternatives for cid in alt})
    return {cid: strip_cuts(project, results[cid], strip, stations=stations) for cid in cases}


def _combined(
    cuts: _Cuts, alt: dict[int, float], section_id: int
) -> list[tuple[float, float, float]]:
    """``(station, moment, width)`` of the shells of one section under a combination."""
    if not alt:
        return []
    out = []
    for k, (station, parts) in enumerate(cuts[next(iter(alt))]):
        width = parts[section_id].width if section_id in parts else 0.0
        moment = sum(
            factor * cuts[cid][k][1][section_id].moment
            for cid, factor in alt.items()
            if section_id in cuts[cid][k][1]
        )
        out.append((station, moment, width))
    return out


def _punching_rows(
    project: Any,
    results: Mapping[int, Any],
    design: SlabDesign,
    alternatives: list[Alternative],
    s: _Scales,
    region: SlabRegion,
    notes: list[str],
) -> list[PunchingRow]:
    h, d, _bar = _depth(design, s)
    fc = design.fc * s.stress
    rows: list[PunchingRow] = []
    around = _sections_at_columns(project, design, region)
    for column in design.columns:
        if any(ribbed_of(project, k) for k in around.get(column.node_id, ())):
            notes.append(
                f"{node_label(project.node(column.node_id))}: the ribs reach the column. Two-way "
                "shear is checked as if it had a solid head: add one (Define → Slab with Openings)."
            )
        cx, cy = column.c_x * s.length, column.c_y * s.length
        sec_x, sec_y = _sections(column, cx, cy, d)
        try:
            reduced = punching_section(project, column, region, h, d, s.length)
        except ValueError as exc:
            notes.append(f"{node_label(project.node(column.node_id))}: {exc}")
            continue
        if reduced is not None:
            sec_x, sec_y = reduced.along_x, reduced.along_y
        beta = max(cx, cy) / min(cx, cy)
        phi_vc = two_way_shear.PHI_SHEAR * two_way_shear.punching_vc(
            fc, d, sec_x.b0, beta, sec_x.alpha_s, design.lam
        )
        worst: PunchingRow | None = None
        for label, alt in alternatives:
            transfer = np.zeros(6)
            for cid, factor in alt.items():
                transfer += factor * column_transfer(project, results[cid], column.node_id)
            vu = abs(float(transfer[2])) * s.force
            msc_x = float(transfer[4]) * s.force * s.length  # about Y: bends along X
            msc_y = float(transfer[3]) * s.force * s.length
            if reduced is not None:
                # Vu acts at the column; openings moved the section's centroid away.
                msc_x = math.copysign(abs(msc_x) + vu * abs(reduced.shift_x), msc_x)
                msc_y = math.copysign(abs(msc_y) + vu * abs(reduced.shift_y), msc_y)
            stress = (
                vu / (sec_x.b0 * d)
                + sec_x.gamma_v * abs(msc_x) * sec_x.c_ab / sec_x.jc
                + sec_y.gamma_v * abs(msc_y) * sec_y.c_ab / sec_y.jc
            )
            row = PunchingRow(
                column.node_id,
                node_label(project.node(column.node_id)),
                label,
                vu,
                msc_x,
                msc_y,
                stress,
                phi_vc,
                sec_x.b0,
                d,
                reduced.lost if reduced is not None else 0.0,
            )
            if worst is None or row.ratio > worst.ratio:
                worst = row
        if worst is not None:
            rows.append(worst)
    return rows


def _sections_at_columns(
    project: Any, design: SlabDesign, region: SlabRegion
) -> dict[int, set[int]]:
    """Column joint → the sections of the shells that meet there."""
    joints = {c.node_id for c in design.columns}
    out: dict[int, set[int]] = {}
    for element in project.elements:
        if element.id in region.element_ids:
            for node in joints.intersection(element.nodes):
                out.setdefault(node, set()).add(element.section_id)
    return out


def _sections(
    column: SlabColumnSpec, cx: float, cy: float, d: float
) -> tuple[two_way_shear.CriticalSection, two_way_shear.CriticalSection]:
    """The critical section for the X moment and for the Y moment."""
    position_x, position_y = {
        "interior": ("interior", "interior"),
        "corner": ("corner", "corner"),
        "edge_x": ("edge", "edge_parallel"),
        "edge_y": ("edge_parallel", "edge"),
    }[column.position]
    return (
        two_way_shear.critical_section(cx, cy, d, position_x),  # type: ignore[arg-type]
        two_way_shear.critical_section(cy, cx, d, position_y),  # type: ignore[arg-type]
    )


def _set_deflection(
    project: Any,
    results: Mapping[int, Any],
    load_set: DesignLoadSet | None,
    strip: Strip,
    notes: list[str],
) -> tuple[float, Alternative | None]:
    if load_set is None:
        return 0.0, None
    alternatives = _alternatives(project, results, [load_set], notes)
    if not alternatives:
        return 0.0, None
    label, alt = alternatives[0]
    total = 0.0
    for cid, factor in alt.items():
        total += factor * axis_deflection(project, results[cid], strip)
    return total, (label, alt)


def _deflection_rows(
    project: Any,
    results: Mapping[int, Any],
    design: SlabDesign,
    designed: Mapping[str, dict[int, _Designed]],
    s: _Scales,
    region: SlabRegion,
    notes: list[str],
) -> list[DeflectionRow]:
    if design.service_set is None:
        notes.append("No service load set: the deflections were not checked.")
        return []
    rows: list[DeflectionRow] = []
    for spec in design.strips:
        strip = _strip(spec, design.elevation)
        total, service = _set_deflection(project, results, design.service_set, strip, notes)
        sustained, _ = _set_deflection(project, results, design.sustained_set, strip, notes)
        if service is None:
            continue
        parts = designed.get(spec.name, {})
        moments = np.zeros(design.stations)
        widths: list[dict[int, float]] = []
        for cid, factor in service[1].items():
            cuts = strip_cuts(project, results[cid], strip, stations=design.stations)
            moments += factor * np.array([sum(c.moment for c in p.values()) for _s, p in cuts])
            widths = [{k: c.width * s.length for k, c in p.items()} for _s, p in cuts]
        moments *= s.force * s.length
        full = strip.width * s.length
        ratios = []
        for k in (int(moments.argmax()), int(moments.argmin())):
            ma, here = float(moments[k]), {i: w for i, w in widths[k].items() if i in parts}
            if ma == 0.0 or not here:
                continue
            # The section with the most of the cut, with the width the slab has there:
            # less than the strip's beside an opening.
            widest = max(here, key=lambda i: here[i])
            width = min(sum(here.values()), full)
            done = parts[widest]
            steel = done.bottom if ma > 0.0 else done.top
            if steel.bars:
                count = (
                    steel.bars
                    if here[widest] >= 0.999 * width
                    else round(steel.bars * width / steel.width)
                )
                ratios.append(done.part.stiffness_ratio(ma, width, max(count, 1)))
        main = parts.get(region.section_id) or next(iter(parts.values()), None)
        ig = (main.part if main is not None else _solid(design, s)).inertia(full)
        ie = ig * (sum(ratios) / len(ratios) if ratios else 1.0)
        rows.append(
            DeflectionRow(
                spec.name,
                slab.strip_deflection(
                    elastic_total=total * s.length,
                    elastic_sustained=sustained * s.length,
                    ig=ig,
                    ie=ie,
                    span=strip.length * s.length,
                    limit_kind=design.deflection_limit,
                ),
            )
        )
    return rows


def _with_unique_names(design: SlabDesign) -> SlabDesign:
    """``design`` with a number after the name of a strip that repeats one."""
    used: set[str] = set()
    strips = []
    for spec in design.strips:
        name, number = spec.name, 2
        while name in used:
            name, number = f"{spec.name} ({number})", number + 1
        used.add(name)
        strips.append(spec if name == spec.name else spec.model_copy(update={"name": name}))
    return design.model_copy(update={"strips": strips})


def check_slab(project: Any, results: Mapping[int, Any], design: SlabDesign) -> SlabReport:
    """Every check of one slab under the results of its load sets."""
    s = _scales(project.meta.units)
    design = _with_unique_names(design)
    report = SlabReport(design)
    sets = list(design.strength_sets) or default_load_sets(project)
    alternatives = _alternatives(project, results, sets, report.notes)
    if not alternatives:
        report.notes.append("No strength load set with static results: nothing was checked.")
        return report
    if note := stale_note(project):
        report.notes.append(note)
    region = slab_region(project, design.elevation)
    cuts = {
        spec.name: _strip_cuts(
            project, results, _strip(spec, design.elevation), alternatives, design.stations
        )
        for spec in design.strips
    }
    report.strips, designed = _strip_rows(
        project, design, alternatives, s, region, cuts, report.notes
    )
    report.rib_shear = _shear_rows(alternatives, s, cuts, designed, report.notes)
    report.punching = _punching_rows(
        project, results, design, alternatives, s, region, report.notes
    )
    # The bars of the section with most of the strip: its first one.
    bars = {
        name: (first.bottom.bars, first.top.bars)
        for name, parts in designed.items()
        for first in list(parts.values())[:1]
    }
    report.openings = opening_rows(design, region, bars)
    report.deflections = _deflection_rows(
        project, results, design, designed, s, region, report.notes
    )
    return report


def check_slabs(
    project: Any, results: Mapping[int, Any], designs: Sequence[SlabDesign]
) -> list[SlabReport]:
    return [check_slab(project, results, design) for design in designs]


# ───────────────────────────── tables ─────────────────────────────
STRIP_HEADERS = [
    "Strip",
    "Face",
    "Station",
    "Net width",
    "Mu",
    "As req",
    "As min",
    "Bars",
    "Per rib",
    "φMn",
    "Ratio",
    "Load",
]
RIB_SHEAR_HEADERS = ["Strip", "Station", "Vu per rib", "bw", "d", "φVc", "Ratio", "Load"]
PUNCHING_HEADERS = [
    "Column",
    "Vu",
    "Msc,x",
    "Msc,y",
    "b0",
    "b0 lost",
    "d",
    "vu",
    "φvc",
    "Ratio",
    "Load",
]
DEFLECTION_HEADERS = ["Strip", "Ie/Ig", "Δ live", "Limit", "Δ long-term", "Limit", "Ratio"]


def strip_rows(report: SlabReport, units: UnitSystem) -> list[list[str]]:
    s = _scales(units)
    moment = s.force * s.length
    area = s.length**2
    return [
        [
            r.strip,
            r.face,
            format_number(r.station),
            format_number(r.steel.width / s.length),
            format_number(r.mu / moment),
            format_number(r.steel.required / area),
            format_number(r.steel.minimum / area),
            str(r.steel.bars),
            "—" if r.steel.per_rib is None else str(r.steel.per_rib),
            format_number(r.phi_mn / moment),
            format_number(r.ratio),
            r.load,
        ]
        for r in report.strips
    ]


def rib_shear_rows(report: SlabReport, units: UnitSystem) -> list[list[str]]:
    s = _scales(units)
    return [
        [
            r.strip,
            format_number(r.station),
            format_number(r.vu / s.force),
            format_number(r.bw / s.length),
            format_number(r.d / s.length),
            format_number(r.phi_vc / s.force),
            format_number(r.ratio),
            r.load,
        ]
        for r in report.rib_shear
    ]


def punching_rows(report: SlabReport, units: UnitSystem) -> list[list[str]]:
    s = _scales(units)
    moment = s.force * s.length
    return [
        [
            r.label,
            format_number(r.vu / s.force),
            format_number(r.msc_x / moment),
            format_number(r.msc_y / moment),
            format_number(r.b0 / s.length),
            format_number(r.lost / s.length),
            format_number(r.d / s.length),
            format_number(r.stress / s.stress),
            format_number(r.phi_vc / s.stress),
            format_number(r.ratio),
            r.load,
        ]
        for r in report.punching
    ]


def deflection_rows(report: SlabReport, units: UnitSystem) -> list[list[str]]:
    s = _scales(units)
    return [
        [
            r.strip,
            format_number(r.deflection.ie / r.deflection.ig),
            format_number(r.deflection.live / s.length),
            format_number(r.deflection.live_limit / s.length),
            format_number(r.deflection.long_term / s.length),
            format_number(r.deflection.long_term_limit / s.length),
            format_number(r.ratio),
        ]
        for r in report.deflections
    ]


__all__ = [
    "DEFLECTION_HEADERS",
    "PUNCHING_HEADERS",
    "RIB_SHEAR_HEADERS",
    "STRIP_HEADERS",
    "DeflectionRow",
    "PunchingRow",
    "RibShearRow",
    "SlabReport",
    "StripRow",
    "check_slab",
    "check_slabs",
    "column_transfer",
    "deflection_rows",
    "punching_rows",
    "rib_shear_rows",
    "strip_rows",
]
