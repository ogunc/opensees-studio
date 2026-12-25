"""Per-storey seismic checks from the case results: what feeds :mod:`core.storey_checks`.

Finds the equivalent lateral force cases (by the names Define → Seismic Loads
writes, or the ones the settings name), the response spectrum cases (by
direction) and the gravity cases, reads their last step, runs the checks and
turns them into :class:`ResultTable` s for the Results panel's Seismic checks
tab and the report. :func:`scale_factor_updates` is what "Apply scale factors"
writes into the spectral cases.

No Qt.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core import Project
from opensees_studio.core.analysis import ResponseSpectrumCase, ScaleKey, StaticCase
from opensees_studio.core.design.storey_checks_model import (
    STOREY_CHECK_CODES,
    StoreyCheckSettings,
)
from opensees_studio.core.mass_source import effective_nodal_masses
from opensees_studio.core.rnc07 import RNC07_REGULARITY_LABELS
from opensees_studio.core.storey_checks import (
    AXES,
    IRREGULARITY_LABELS,
    NOT_EVALUATED,
    DirectionChecks,
    LateralField,
    ScaleCheck,
    SpectrumShear,
    StoreyData,
    direction_checks,
    scale_check,
    storey_weights,
)
from opensees_studio.core.storey_results import base_shear_from_reactions
from opensees_studio.core.storeys import lateral_axes, storey_levels
from opensees_studio.core.units import gravity
from opensees_studio.services.result_tables import Cell, Layout, ResultTable
from opensees_studio.services.results import ResponseSpectrumResults, StaticResults
from opensees_studio.services.spectrum import direction_storey_response

#: Case names whose start marks a gravity case when the settings name none.
GRAVITY_PREFIXES = (
    "DEAD",
    "SUPERDEAD",
    "SDL",
    "CM",
    "LIVE",
    "ROOF LIVE",
    "CV",
    "PESO PROPIO",
)
GRAVITY_NAMES = ("D", "L", "PP")


def check_settings(project: Project) -> StoreyCheckSettings:
    """The project's settings, or the defaults with the code of its design spectrum."""
    design = project.design
    if design is not None and design.storey_checks is not None:
        return design.storey_checks
    code = next(
        (t.kind for t in project.target_spectra if t.kind in STOREY_CHECK_CODES), "asce7_16"
    )
    return StoreyCheckSettings(code=code)  # type: ignore[arg-type]


@dataclass
class StoreyChecks:
    """The checks of every direction, and what kept a direction out."""

    settings: StoreyCheckSettings
    directions: list[DirectionChecks] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def scales(self) -> list[ScaleCheck]:
        return [d.scale for d in self.directions if d.scale is not None]


def _last(values: Mapping[int, np.ndarray]) -> dict[int, np.ndarray]:
    return {k: np.atleast_2d(np.asarray(v, dtype=float))[-1] for k, v in values.items()}


def _field(project: Project, result: StaticResults) -> LateralField:
    return LateralField(
        disp=_last(result.node_disp),
        storey_shear=_last(result.storey_shear),
        base_shear=base_shear_from_reactions(project, _last(result.node_reaction)),
    )


def _static_by_name(project: Project, results: Mapping[int, Any]) -> dict[str, StaticResults]:
    names = {c.id: c.name for c in project.analyses if isinstance(c, StaticCase)}
    return {
        names[cid]: r
        for cid, r in results.items()
        if isinstance(r, StaticResults) and cid in names and names[cid]
    }


def find_elf(
    static: Mapping[str, StaticResults], axis: str, wanted: str = ""
) -> tuple[str, StaticResults | None, list[StaticResults]]:
    """``(name, centred case or None, its ±e twins)`` of the ELF loads along ``axis``.

    ``wanted`` names the case (its twins are ``wanted +e`` / ``wanted -e``); empty
    picks the first ``EQ <axis>…`` with both twins, else ``EQ <axis>`` alone.
    """
    if wanted:
        stems = [wanted]
    else:
        prefix = f"EQ {axis}"
        paired = sorted(
            name[:-3]
            for name in static
            if name.endswith(" +e")
            and name.upper().startswith(prefix)
            and f"{name[:-3]} -e" in static
        )
        stems = paired or ([prefix] if prefix in static else [])
    for stem in stems:
        twins = [static[f"{stem} {s}"] for s in ("+e", "-e") if f"{stem} {s}" in static]
        centred = static.get(stem)
        if centred is not None or len(twins) == 2:
            shown = stem if centred is not None else f"{stem} ±e"
            return shown, centred, twins if len(twins) == 2 else []
    return (wanted or f"EQ {axis}"), None, []


def gravity_terms(project: Project, settings: StoreyCheckSettings) -> list[tuple[str, float]]:
    if settings.gravity:
        return [(t.case, t.factor) for t in settings.gravity]
    out = []
    for case in project.analyses:
        if not isinstance(case, StaticCase) or not case.name:
            continue
        upper = case.name.strip().upper()
        if upper in GRAVITY_NAMES or upper.startswith(GRAVITY_PREFIXES):
            out.append((case.name, 1.0))
    return out


def _gravity(
    project: Project,
    settings: StoreyCheckSettings,
    static: Mapping[str, StaticResults],
    storey_ids: list[int],
) -> tuple[np.ndarray | None, list[str]]:
    """P per storey (vertical cut force of the gravity cases), and the cases used."""
    vertical = project.ndm - 1
    total = np.zeros(len(storey_ids))
    used: list[str] = []
    for name, factor in gravity_terms(project, settings):
        result = static.get(name)
        if result is None or not result.storey_shear:
            continue
        cuts = _last(result.storey_shear)
        total += [factor * abs(float(cuts[s][vertical])) if s in cuts else 0.0 for s in storey_ids]
        used.append(name if factor == 1.0 else f"{factor:g} {name}")
    return (total if used else None), used


def _spectrum(
    project: Project,
    results: Mapping[int, Any],
    d: int,
    wanted: str,
) -> SpectrumShear | None:
    cases = {c.id: c for c in project.analyses if isinstance(c, ResponseSpectrumCase)}
    for cid, result in sorted(results.items()):
        case = cases.get(cid)
        if case is None or not isinstance(result, ResponseSpectrumResults):
            continue
        along = [
            (item, part)
            for item, part in zip(case.all_directions(), result.parts(), strict=False)
            if part.direction == d + 1
        ]
        if (wanted and case.name != wanted) or (not wanted and not along):
            continue
        # A case of several directions gives each axis its own direction's shear
        # and scale factor, not the peak joined over the directions.
        item, part = along[0] if along else (case.all_directions()[0], result.parts()[0])
        if not any(m.modal_peak_disp for m in part.modes):
            continue
        combined = direction_storey_response(project, result, part)
        return SpectrumShear(
            case.name, float(combined.base_shear[d]), item.scale_factor, item.direction
        )
    return None


def storey_checks(project: Project | None, results: Mapping[int, Any]) -> StoreyChecks | None:
    """Every storey check the case results allow; ``None`` without storeys or ELF results."""
    if project is None or not project.storeys:
        return None
    levels = tuple(storey_levels(project))
    if not levels:
        return None
    settings = check_settings(project)
    static = _static_by_name(project, results)
    out = StoreyChecks(settings)
    masses = effective_nodal_masses(project)
    weights = storey_weights(project, levels, masses, gravity(project.meta.units))
    p, used = _gravity(project, settings, static, [lv.storey.id for lv in levels])
    for d in lateral_axes(project.ndm):
        axis = AXES[d]
        wanted = settings.elf_x if d == 0 else settings.elf_y
        name, centred, twins = find_elf(static, axis, wanted)
        if centred is None and not twins:
            out.notes.append(f"{axis}: no results of the ELF case '{name}'.")
            continue
        twin_fields = [_field(project, r) for r in twins]
        centric = (
            _field(project, centred)
            if centred is not None
            else LateralField.mean(twin_fields[0], twin_fields[1])
        )
        data = StoreyData(levels=levels, weights=weights[:, d], gravity=p)
        checks = direction_checks(project, settings, d, name, centric, twin_fields, data)
        if used:
            checks.notes.append("P from: " + " + ".join(used) + ".")
        spectrum = _spectrum(
            project, results, d, settings.spectrum_x if d == 0 else settings.spectrum_y
        )
        if spectrum is not None:
            checks.scale = scale_check(settings, axis, checks.base_shear, spectrum)
        out.directions.append(checks)
    return out if out.directions else None


def scale_factor_updates(project: Project, checks: StoreyChecks) -> dict[ScaleKey, float]:
    """The scale factor each spectral case should carry, where it changes.

    The key is the case id, or ``(case id, DOF)`` for the factor of one of the
    other directions of a case that acts in several.
    """
    by_name = {
        c.name: c for c in project.analyses if isinstance(c, ResponseSpectrumCase) and c.name
    }
    out: dict[ScaleKey, float] = {}
    for scale in checks.scales:
        case = by_name.get(scale.case)
        needed = float(f"{scale.needed:.4g}")
        if case is not None and abs(scale.current - needed) > 1e-9 * needed:
            own = scale.direction in (0, case.direction)
            out[case.id if own else (case.id, scale.direction)] = needed
    return out


# ─────────────────────────── tables ───────────────────────────
def _status(ok: bool) -> str:
    return "OK" if ok else "Scale"


def scale_table(project: Project, checks: StoreyChecks) -> ResultTable | None:
    """The modal base shear of each direction against the code's target."""
    if not checks.scales:
        return None
    layout = Layout.of(project)
    f = layout.converter.factor("force")
    unit = layout.labels.force
    table = ResultTable(
        "Spectrum scaling",
        [
            "Direction",
            "Spectrum case",
            f"V ELF [{unit}]",
            f"Target [{unit}]",
            f"Vt [{unit}]",
            "Scale factor",
            "Needed",
            "Status",
        ],
    )
    for s in checks.scales:
        table.rows.append(
            [
                s.axis,
                s.case,
                s.elf_shear * f,
                s.target * f,
                s.spectrum_shear * f,
                s.current,
                s.needed,
                _status(s.ok),
            ]
        )
    table.notes.append(
        {
            "asce7_16": "ASCE 7-16 12.9.1.4.1: Vt raised to 100 % of the ELF base shear V.",
            "nscm2021": "NSCM 8.2.2.7, Ec. 8.2-14: Vt raised to 100 % of the static Vb.",
            "rnc07": "RNC-07 Art. 33 a: V0 raised to 0.8 a W0 / (Ω Q'), "
            "80 % of the static base shear with the period (Ec. 13).",
        }[checks.settings.code]
    )
    return table


def _code_ref(code: str) -> str:
    return STOREY_CHECK_CODES[code]


def direction_table(project: Project, checks: StoreyChecks, d: DirectionChecks) -> ResultTable:
    """Every storey of one direction, top first."""
    settings = checks.settings
    code = settings.code
    layout = Layout.of(project)
    length = layout.converter.factor("length")
    force = layout.converter.factor("force")
    labels = layout.labels
    three_d = project.ndm == 3
    columns = [
        "Storey",
        f"h [{labels.length}]",
        f"V [{labels.force}]",
        "V / Vb",
        f"Δe [{labels.length}]",
        "Δe / h",
        f"k [{labels.force}/{labels.length}]",
        f"W [{labels.force}]",
        f"P [{labels.force}]",
        "θ" if code != "rnc07" else "Δ P / (V H)",
    ]
    if three_d:
        columns += ["Δmax / Δavg", "Ax"]
        if code == "rnc07":
            columns.append("es / b")
        if code == "asce7_16" and any(r.bays is not None for r in d.rows):
            columns.append("Perimeter bays")
    columns.append("Irregularities")
    table = ResultTable(f"Storey checks {d.axis} — {_code_ref(code)}, case '{d.elf_case}'", columns)
    for row in reversed(d.rows):
        cells: list[Cell] = [
            row.name,
            row.height * length,
            row.shear * force,
            row.share,
            row.drift * length,
            row.drift_ratio,
            row.stiffness * force / length if np.isfinite(row.stiffness) else "∞",
            row.weight * force,
            row.gravity * force,
            row.theta,
        ]
        if three_d:
            cells += [row.torsion_ratio if row.torsion_ratio is not None else "", row.ax]
            if code == "rnc07":
                cells.append(row.es_ratio if row.es_ratio is not None else "")
            if code == "asce7_16" and any(r.bays is not None for r in d.rows):
                cells.append("" if row.bays is None else f"{row.bays[0]} / {row.bays[1]}")
        cells.append(", ".join(row.irregularities) or "-")
        table.rows.append(cells)
    table.notes += direction_notes(checks, d)
    return table


def direction_notes(checks: StoreyChecks, d: DirectionChecks) -> list[str]:
    """What a direction's table says under it: limits, verdicts, what was left out."""
    code = checks.settings.code
    notes: list[str] = []
    worst = max((r.theta for r in d.rows), default=0.0)
    if code == "rnc07":
        notes.append(
            f"Ec. 16: second-order effects may be neglected where Δ/H <= 0.08 V/P "
            f"(Δ = Q Ω Δe, Q = {checks.settings.q:g}); largest {worst:.3f}."
        )
    else:
        verdict = (
            "P-delta need not be considered"
            if worst <= 0.10
            else "amplify by 1/(1 - θ)"
            if worst <= d.theta_limit
            else "potentially unstable: redesign"
        )
        notes.append(
            f"θ = P Δe / (V h), largest {worst:.3f}; θmax = 0.5 / (β Cd) = {d.theta_limit:.3f}: "
            f"{verdict}."
        )
    if d.vertical_exempt:
        notes.append("Vertical irregularities 1 and 2 do not apply: " + d.vertical_exempt)
    for tag in d.irregular:
        notes.append(f"{tag}: {IRREGULARITY_LABELS[tag]}.")
    if d.redundancy is not None:
        notes.append(f"ρ = {d.redundancy:g}: {d.redundancy_note}")
    if d.plan_factor is not None and d.elevation_factor is not None:
        notes.append(
            f"ΦP = {d.plan_factor:g}, ΦE = {d.elevation_factor:g} (Table 5.4.1): "
            f"Ro = R × {d.plan_factor * d.elevation_factor:g}."
        )
    if d.regularity:
        notes.append(f"Art. 23 d: {RNC07_REGULARITY_LABELS[d.regularity]}.")
    notes.append(NOT_EVALUATED[code])
    notes += d.notes
    return notes


def storey_check_tables(project: Project | None, results: Mapping[int, Any]) -> list[ResultTable]:
    """Spectrum scaling, then one table per direction; empty when nothing can be checked."""
    checks = storey_checks(project, results)
    if checks is None or project is None:
        return []
    return check_tables(project, checks)


def check_tables(project: Project, checks: StoreyChecks) -> list[ResultTable]:
    """The tables of checks already made: the scaling first, then each direction."""
    tables = [direction_table(project, checks, d) for d in checks.directions]
    scale = scale_table(project, checks)
    if scale is not None:
        tables.insert(0, scale)
    if checks.notes:
        tables[0].notes += checks.notes
    return tables


__all__ = [
    "StoreyChecks",
    "check_settings",
    "check_tables",
    "direction_notes",
    "direction_table",
    "find_elf",
    "gravity_terms",
    "scale_factor_updates",
    "scale_table",
    "storey_check_tables",
    "storey_checks",
]
