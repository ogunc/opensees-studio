"""Design → Slabs: strips, two-way shear and deflection of a slab modelled with shells.

For each :class:`~core.design.slab_model.SlabDesign`:

* **Strips.** The moment of every strip at every station
  (:func:`services.slab_strips.strip_moments`) is summed over each strength
  load set's cases; the envelope's largest sagging moment sets the bottom bars
  and the largest hogging moment the top bars (:func:`core.design.slab.strip_steel`).
  The ratio is ``Mu / φ Mn`` with the bars chosen.
* **Two-way shear** at each column (:mod:`core.design.two_way_shear`): ``Vu``
  and the unbalanced moments are what the column or columns at the joint take
  from it, read from their end forces; ``vu = Vu / (b0 d) + γvx |Msc,x| c / Jcx
  + γvy |Msc,y| c / Jcy`` (the two directions added, R8.4.4.2.3).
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
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.design import slab, two_way_shear
from opensees_studio.core.design.footing import flexural_strength
from opensees_studio.core.design.settings_base import DesignLoadSet
from opensees_studio.core.design.slab_model import SlabColumnSpec, SlabDesign, SlabStripSpec
from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.core.labels import node_label
from opensees_studio.core.number_format import format_number
from opensees_studio.core.pattern_live_load import stale_note
from opensees_studio.core.units import UnitSystem, force_scale, length_scale, stress_scale
from opensees_studio.services.results import StaticResults
from opensees_studio.services.slab_strips import Strip, strip_moments
from opensees_studio.services.steel_design import (
    UnsupportedLoadSetError,
    default_load_sets,
    expand,
    load_set_label,
)

Alternative = tuple[str, dict[int, float]]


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

    @property
    def ratio(self) -> float:
        return abs(self.mu) / self.phi_mn if self.phi_mn > 0.0 else math.inf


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
    notes: list[str] = field(default_factory=list)

    @property
    def worst(self) -> float:
        ratios = [r.ratio for r in self.strips]
        ratios += [r.ratio for r in self.punching]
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


def _strip_rows(
    project: Any,
    results: Mapping[int, Any],
    design: SlabDesign,
    alternatives: list[Alternative],
    s: _Scales,
) -> tuple[list[StripRow], dict[str, tuple[int, int]]]:
    h, d, bar = _depth(design, s)
    fc, fy = design.fc * s.stress, design.fy * s.stress
    rows: list[StripRow] = []
    bars: dict[str, tuple[int, int]] = {}
    cache: dict[tuple[int, int], list[tuple[float, float]]] = {}
    for index, spec in enumerate(design.strips):
        strip = _strip(spec, design.elevation)
        width = strip.width * s.length
        best = {"Bottom": (0.0, 0.0, ""), "Top": (0.0, 0.0, "")}
        for label, alt in alternatives:
            total: np.ndarray | None = None
            stations: list[float] = []
            for cid, factor in alt.items():
                key = (index, cid)
                if key not in cache:
                    cache[key] = strip_moments(
                        project, results[cid], strip, stations=design.stations
                    )
                values = np.array([m for _s, m in cache[key]]) * factor
                stations = [st for st, _m in cache[key]]
                total = values if total is None else total + values
            if total is None:
                continue
            moments = total * s.force * s.length
            k_max, k_min = int(np.argmax(moments)), int(np.argmin(moments))
            if moments[k_max] > best["Bottom"][0]:
                best["Bottom"] = (float(moments[k_max]), stations[k_max], label)
            if moments[k_min] < best["Top"][0]:
                best["Top"] = (float(moments[k_min]), stations[k_min], label)
        count = {}
        for face, (mu, station, label) in best.items():
            steel = slab.strip_steel(mu, width, h, d, fc, fy, bar)
            phi_mn, _phi = flexural_strength(steel.bars * bar, width, d, fc, fy)
            rows.append(StripRow(spec.name, face, station, mu, label, steel, phi_mn))
            count[face] = steel.bars
        bars[spec.name] = (count["Bottom"], count["Top"])
    return rows, bars


def _punching_rows(
    project: Any,
    results: Mapping[int, Any],
    design: SlabDesign,
    alternatives: list[Alternative],
    s: _Scales,
) -> list[PunchingRow]:
    _h, d, _bar = _depth(design, s)
    fc = design.fc * s.stress
    rows: list[PunchingRow] = []
    for column in design.columns:
        cx, cy = column.c_x * s.length, column.c_y * s.length
        sec_x, sec_y = _sections(column, cx, cy, d)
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
            )
            if worst is None or row.ratio > worst.ratio:
                worst = row
        if worst is not None:
            rows.append(worst)
    return rows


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


def _axis_deflection(project: Any, results: StaticResults, strip: Strip) -> float:
    """Largest vertical deflection of the axis joints relative to the chord, project units."""
    tol = max(strip.length * 1e-3, 1e-9)
    start = np.asarray(strip.start, dtype=float)
    axis = (np.asarray(strip.end, dtype=float) - start) / strip.length
    on_axis: list[tuple[float, float]] = []
    for node in project.nodes:
        if abs(node.coords[2] - strip.elevation) > tol or node.id not in results.node_disp:
            continue
        offset = np.asarray(node.coords[:2], dtype=float) - start
        along = float(offset @ axis)
        across = float(offset[0] * axis[1] - offset[1] * axis[0])
        if abs(across) <= tol and -tol <= along <= strip.length + tol:
            uz = float(np.asarray(results.node_disp[node.id], dtype=float)[-1][2])
            on_axis.append((along, uz))
    if len(on_axis) < 3:
        return 0.0
    on_axis.sort()
    (s0, u0), (s1, u1) = on_axis[0], on_axis[-1]
    return max(abs(u - (u0 + (u1 - u0) * (si - s0) / (s1 - s0))) for si, u in on_axis)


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
        total += factor * _axis_deflection(project, results[cid], strip)
    return total, (label, alt)


def _deflection_rows(
    project: Any,
    results: Mapping[int, Any],
    design: SlabDesign,
    bars: dict[str, tuple[int, int]],
    s: _Scales,
    notes: list[str],
) -> list[DeflectionRow]:
    if design.service_set is None:
        notes.append("No service load set: the deflections were not checked.")
        return []
    h, d, bar = _depth(design, s)
    fc = design.fc * s.stress
    rows: list[DeflectionRow] = []
    for spec in design.strips:
        strip = _strip(spec, design.elevation)
        total, service = _set_deflection(project, results, design.service_set, strip, notes)
        sustained, _ = _set_deflection(project, results, design.sustained_set, strip, notes)
        if service is None:
            continue
        width = strip.width * s.length
        ig = width * h**3 / 12.0
        mcr = slab.cracking_moment(width, h, fc, design.lam)
        moments = np.zeros(design.stations)
        for cid, factor in service[1].items():
            values = strip_moments(project, results[cid], strip, stations=design.stations)
            moments += factor * np.array([m for _s, m in values])
        moments *= s.force * s.length
        bottom, top = bars.get(spec.name, (0, 0))
        inertias = []
        for ma, count in ((float(moments.max()), bottom), (float(moments.min()), top)):
            if count == 0 or ma == 0.0:
                continue
            icr = slab.cracked_inertia(width, d, count * bar, fc)
            inertias.append(slab.effective_inertia(ma, mcr, ig, icr))
        ie = sum(inertias) / len(inertias) if inertias else ig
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


def check_slab(project: Any, results: Mapping[int, Any], design: SlabDesign) -> SlabReport:
    """Every check of one slab under the results of its load sets."""
    s = _scales(project.meta.units)
    report = SlabReport(design)
    sets = list(design.strength_sets) or default_load_sets(project)
    alternatives = _alternatives(project, results, sets, report.notes)
    if not alternatives:
        report.notes.append("No strength load set with static results: nothing was checked.")
        return report
    if note := stale_note(project):
        report.notes.append(note)
    report.strips, bars = _strip_rows(project, results, design, alternatives, s)
    report.punching = _punching_rows(project, results, design, alternatives, s)
    report.deflections = _deflection_rows(project, results, design, bars, s, report.notes)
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
    "Mu",
    "As req",
    "As min",
    "Bars",
    "φMn",
    "Ratio",
    "Load",
]
PUNCHING_HEADERS = ["Column", "Vu", "Msc,x", "Msc,y", "b0", "d", "vu", "φvc", "Ratio", "Load"]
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
            format_number(r.mu / moment),
            format_number(r.steel.required / area),
            format_number(r.steel.minimum / area),
            str(r.steel.bars),
            format_number(r.phi_mn / moment),
            format_number(r.ratio),
            r.load,
        ]
        for r in report.strips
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
    "STRIP_HEADERS",
    "DeflectionRow",
    "PunchingRow",
    "SlabReport",
    "StripRow",
    "check_slab",
    "check_slabs",
    "column_transfer",
    "deflection_rows",
    "punching_rows",
    "strip_rows",
]
