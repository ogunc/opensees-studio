"""The coupling beam check (ACI 318-19 18.10.7) over the load sets of the wall check.

A coupling beam (:class:`core.design.wall_model.CouplingBeam`) is one or more
frame members spanning the clear length between two wall piers. Its demand is
the largest in-plane shear of its members over every load set (the shear of a
coupling beam is not amplified); its strength comes from the diagonal bars
(18.10.7.4) or, without them, from the stirrups as a beam (18.6.5, Vc = 0).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.design import aci318_coupling as cb
from opensees_studio.core.design.aci318 import Check
from opensees_studio.core.design.settings import ConcreteDesign
from opensees_studio.core.design.wall_model import CouplingBeam
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.sections.concrete import bar_size
from opensees_studio.core.units import UnitSystem, length_scale, stress_scale


@dataclass
class CouplingResult:
    """One coupling beam: its demand, strength and every check."""

    name: str
    status: str = "not designed"
    ratio: float = 0.0
    governing: str = ""
    ln: float = 0.0
    h: float = 0.0
    vu: float = 0.0
    load_set: str = ""
    diagonals_required: bool = False
    alpha: float = 0.0
    """Degrees."""
    avd: float = 0.0
    phi: float = 0.0
    vn: float = 0.0
    phi_vn: float = 0.0
    checks: list[Check] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _members(project: Any, beam: CouplingBeam) -> list[Any]:
    elements = {e.id: e for e in project.elements}
    return [
        elements[e]
        for e in beam.element_ids
        if e in elements and isinstance(elements[e], FRAME_ELEMENT_CLASSES)
    ]


def _length(project: Any, members: list[Any]) -> float:
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    total = 0.0
    for element in members:
        i, j = element.nodes[:2]
        total += float(np.linalg.norm(coords[j] - coords[i]))
    return total


def coupling_beam_checks(
    project: Any,
    concrete: ConcreteDesign,
    demands: Any,
    ratio_limit: float,
) -> list[CouplingResult]:
    """Check every coupling beam of ``concrete`` with the load sets of ``demands``."""
    units = project.meta.units
    mpa = stress_scale(UnitSystem.SI_MM_N, units)
    mm = length_scale(UnitSystem.SI_MM_N, units)
    out = []
    for beam in concrete.coupling_beams:
        result = CouplingResult(name=beam.name)
        members = _members(project, beam)
        if not members:
            result.notes.append("No frame member of the beam is in the model.")
        elif not demands.alternatives:
            result.notes.append("No load set with results.")
        else:
            _check(result, project, beam, members, demands, concrete.lam, units, mpa, mm)
            governing = max(result.checks, key=lambda c: c.ratio, default=None)
            if governing is not None:
                result.ratio, result.governing = governing.ratio, governing.name
                result.status = "NG" if result.ratio > ratio_limit else "OK"
        out.append(result)
    return out


def _demand(beam: CouplingBeam, members: list[Any], demands: Any) -> tuple[float, str]:
    component = "V2" if beam.in_plane == "M3" else "V3"
    worst, where = 0.0, ""
    for label, alt in demands.alternatives:
        for element in members:
            values = demands.values(alt, element.id)
            shear = np.asarray(values[component], dtype=float)
            peak = float(np.max(np.abs(shear))) if shear.size else 0.0
            if peak > worst:
                worst, where = peak, label
    return worst, where


def _check(
    result: CouplingResult,
    project: Any,
    beam: CouplingBeam,
    members: list[Any],
    demands: Any,
    lam: float,
    units: UnitSystem,
    mpa: float,
    mm: float,
) -> None:
    h, bw = beam.height, beam.width
    ln = beam.clear_length or _length(project, members)
    acw = bw * h
    fyt = beam.fyt or beam.fy
    result.ln, result.h = ln, h
    result.vu, result.load_set = _demand(beam, members, demands)
    vu = result.vu
    result.diagonals_required = cb.diagonals_required(
        ln=ln, h=h, vu=vu, fc=beam.fc, acw=acw, lam=lam, mpa=mpa
    )
    if ln / h >= 4.0:
        result.notes.append(
            "ln/h ≥ 4: design the beam as a beam of a special moment frame (18.10.7.1, 18.6)."
        )
    if beam.diagonal_bar is None:
        _beam_check(result, beam, ln, acw, fyt, units, mpa)
        return
    db, area = bar_size(beam.diagonal_bar, units)
    avd = beam.diagonal_bars * area
    if beam.alpha is not None:
        alpha = math.radians(beam.alpha)
    elif beam.diagonal_offset is not None:
        alpha = cb.diagonal_angle(h, ln, beam.diagonal_offset)
    else:
        alpha = cb.diagonal_angle(h, ln, 0.1 * h)
        result.notes.append(
            "No α nor diagonal offset: α taken with the groups 0.1h from the faces."
        )
    vn = cb.diagonal_strength(avd=avd, fy=beam.fy, alpha=alpha, fc=beam.fc, acw=acw, mpa=mpa)
    result.alpha, result.avd = math.degrees(alpha), avd
    result.phi, result.vn, result.phi_vn = cb.PHI_DIAGONAL, vn, cb.PHI_DIAGONAL * vn
    result.checks.append(
        Check(
            "Shear, diagonal bars",
            vu / result.phi_vn if result.phi_vn > 0.0 else math.inf,
            "18.10.7.4(a), 21.2.4.4",
            "Vu / φVn, Vn = 2 Avd fy sin α ≤ 0.83√f'c Acw",
        )
    )
    result.checks.append(
        Check("Bars per diagonal group", 4.0 / beam.diagonal_bars, "18.10.7.4(b)", "4 / bars")
    )
    _confinement_checks(result, beam, db, fyt, units, mpa, mm)


def _beam_check(
    result: CouplingResult,
    beam: CouplingBeam,
    ln: float,
    acw: float,
    fyt: float,
    units: UnitSystem,
    mpa: float,
) -> None:
    if result.diagonals_required:
        result.checks.append(
            Check(
                "Diagonal reinforcement",
                math.inf,
                "18.10.7.2",
                "ln/h < 2 and Vu ≥ 0.33λ√f'c Acw need two groups of diagonal bars",
            )
        )
    if beam.stirrup is None or beam.stirrup_spacing is None:
        result.notes.append("No diagonal bars and no stirrups: shear not checked.")
        return
    _db, area = bar_size(beam.stirrup, units)
    d = beam.height - beam.cover
    vn = cb.beam_strength(
        av=beam.stirrup_legs * area,
        fyt=fyt,
        d=d,
        s=beam.stirrup_spacing,
        fc=beam.fc,
        acw=acw,
        mpa=mpa,
    )
    result.phi, result.vn, result.phi_vn = cb.PHI_BEAM, vn, cb.PHI_BEAM * vn
    result.checks.append(
        Check(
            "Shear, stirrups",
            result.vu / result.phi_vn if result.phi_vn > 0.0 else math.inf,
            "18.10.7.3, 18.6.5",
            "Vu / φVn, Vn = Av fyt d / s (Vc = 0) ≤ 0.83√f'c Acw",
        )
    )


def _confinement_checks(
    result: CouplingResult,
    beam: CouplingBeam,
    db_diagonal: float,
    fyt: float,
    units: UnitSystem,
    mpa: float,
    mm: float,
) -> None:
    if beam.tie is None or beam.tie_spacing is None:
        result.checks.append(
            Check("Confinement of the diagonals", math.inf, "18.10.7.4(c), (d)", "no ties given")
        )
        return
    _dt, tie_area = bar_size(beam.tie, units)
    s, c = beam.tie_spacing, beam.cover
    if beam.confinement == "section":
        core_w, core_h = beam.width - 2.0 * c, beam.height - 2.0 * c
        ag, ach = beam.width * beam.height, core_w * core_h
        s_max = cb.section_tie_spacing(db_diagonal, mm)
        leg_max = 200.0 * mm
        clause = "18.10.7.4(d)"
    else:
        if beam.group_width is None or beam.group_depth is None:
            result.notes.append("Confinement of each group: give the group's outside dimensions.")
            return
        core_w, core_h = beam.group_width, beam.group_depth
        ag, ach = (core_w + 2.0 * c) * (core_h + 2.0 * c), core_w * core_h
        hx = max(
            cb.leg_spacing(core_w, beam.tie_legs_vertical),
            cb.leg_spacing(core_h, beam.tie_legs_horizontal),
        )
        s_max = cb.group_tie_spacing(db_diagonal, hx, mm)
        leg_max = 350.0 * mm
        clause = "18.10.7.4(c)"
        result.checks.append(
            Check(
                "Diagonal group width",
                (beam.width / 2.0) / core_w,
                clause,
                "bw/2 / outside width of the group",
            )
        )
        result.checks.append(
            Check(
                "Diagonal group depth",
                (beam.width / 5.0) / core_h,
                clause,
                "bw/5 / outside depth of the group",
            )
        )
    # Vertical legs are perpendicular to the core width, horizontal legs to its depth.
    for legs, bc, name in (
        (beam.tie_legs_vertical, core_w, "across the width"),
        (beam.tie_legs_horizontal, core_h, "over the depth"),
    ):
        need = cb.required_ash(s=s, bc=bc, ag=ag, ach=ach, fc=beam.fc, fyt=fyt)
        result.checks.append(
            Check(f"Confinement Ash, {name}", need / (legs * tie_area), clause, "Ash req / Ash")
        )
    result.checks.append(Check("Hoop spacing", s / s_max, clause, "s / s max"))
    widest = max(
        cb.leg_spacing(core_w, beam.tie_legs_vertical),
        cb.leg_spacing(core_h, beam.tie_legs_horizontal),
    )
    result.checks.append(Check("Spacing of legs", widest / leg_max, clause, "hx / hx max"))
    if beam.confinement == "diagonals":
        result.notes.append(
            "Longitudinal and transverse bars of at least 0.002 bw s around the perimeter "
            "(18.10.7.4(c)) are not checked."
        )


__all__ = ["CouplingResult", "coupling_beam_checks"]
