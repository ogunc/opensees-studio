"""The coupling beam check (ACI 318 18.10.7) over the load sets of the wall check.

A coupling beam (:class:`core.design.wall_model.CouplingBeam`) is one or more
frame members spanning the clear length between two wall piers, or the shells of
a spandrel label (one beam per storey). Its demand is the largest in-plane shear
over every load set; its strength comes from the diagonal bars (18.10.7.4) or,
without them, from the stirrups as a beam (18.6.5, Vc = 0; the shear is then not
less than the 2 Mpr / ln of its longitudinal bars). The beams of an ordinary wall
have the shear strength of 22.5 and the limits of 9.9 where they are deep.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from opensees_studio.core.design import aci318_coupling as cb
from opensees_studio.core.design import aci318_ordinary_walls as ow
from opensees_studio.core.design.aci318 import Check
from opensees_studio.core.design.aci318_25_walls import coupling_tie_spacing
from opensees_studio.core.design.aci318_walls import sqrt_fc
from opensees_studio.core.design.settings import ConcreteDesign
from opensees_studio.core.design.wall_model import CouplingBeam
from opensees_studio.core.sections.concrete import bar_size
from opensees_studio.core.units import UnitSystem, length_scale, stress_scale
from opensees_studio.services.wall_members import BeamSpan, ShellForces, beam_spans

#: Modulus of the bars, MPa.
ES_MPA = 200_000.0


@dataclass
class CouplingResult:
    """One coupling beam: its demand, strength and every check."""

    name: str
    beam: CouplingBeam
    """What it is made of, as the design settings hold it."""
    element_ids: tuple[int, ...] = ()
    status: str = "not designed"
    ratio: float = 0.0
    governing: str = ""
    ln: float = 0.0
    h: float = 0.0
    bw: float = 0.0
    vu: float = 0.0
    mu: float = 0.0
    load_set: str = ""
    diagonals_required: bool = False
    alpha: float = 0.0
    """Degrees."""
    avd: float = 0.0
    phi: float = 0.0
    vn: float = 0.0
    phi_vn: float = 0.0
    phi_mn: float = 0.0
    """Zero where the flexure is not checked."""
    checks: list[Check] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def coupling_beam_checks(
    project: Any,
    concrete: ConcreteDesign,
    demands: Any,
    ratio_limit: float,
    shells: ShellForces,
) -> list[CouplingResult]:
    """Check every coupling beam of ``concrete`` with the load sets of ``demands``.

    A beam given by its spandrel label gives one result per storey it is at.
    """
    units = project.meta.units
    mpa = stress_scale(UnitSystem.SI_MM_N, units)
    mm = length_scale(UnitSystem.SI_MM_N, units)
    out = []
    for beam in concrete.coupling_beams:
        spans, notes = beam_spans(project, beam, demands, shells)
        if not spans:
            result = CouplingResult(name=beam.name, beam=beam, notes=notes)
            result.notes.append(
                f"No shell has the spandrel label {beam.spandrel_label}."
                if beam.spandrel_label
                else "No frame member of the beam is in the model."
            )
            out.append(result)
        for span in spans:
            result = CouplingResult(
                name=span.name, beam=beam, element_ids=span.element_ids, notes=notes
            )
            notes = []  # those of the label go on its first beam
            if not demands.alternatives:
                result.notes.append("No load set with results.")
            else:
                _check(result, beam, span, demands, concrete, units, mpa, mm)
                governing = max(result.checks, key=lambda c: c.ratio, default=None)
                if governing is not None:
                    result.ratio, result.governing = governing.ratio, governing.name
                    result.status = "NG" if result.ratio > ratio_limit else "OK"
            out.append(result)
    return out


def _demand(result: CouplingResult, span: BeamSpan, demands: Any) -> None:
    """The largest in-plane shear, with its load set, and the largest moment."""
    for label, alt in demands.alternatives:
        for actions in span.read(alt):
            if abs(actions.vu) > result.vu:
                result.vu, result.load_set = abs(actions.vu), label
            result.mu = max(result.mu, abs(actions.mu))


def _check(
    result: CouplingResult,
    beam: CouplingBeam,
    span: BeamSpan,
    demands: Any,
    concrete: ConcreteDesign,
    units: UnitSystem,
    mpa: float,
    mm: float,
) -> None:
    lam, latest = concrete.lam, concrete.code == "ACI 318-25"
    h, bw, ln = span.height, span.width, span.ln
    acw = bw * h
    fyt = beam.fyt or beam.fy
    result.ln, result.h, result.bw = ln, h, bw
    _demand(result, span, demands)
    vu = result.vu
    special = beam.category == "special"
    if special:
        result.diagonals_required = cb.diagonals_required(
            ln=ln, h=h, vu=vu, fc=beam.fc, acw=acw, lam=lam, mpa=mpa
        )
        if ln / h >= 4.0:
            result.notes.append(
                "ln/h ≥ 4: design the beam as a beam of a special moment frame (18.10.7.1, 18.6)."
            )
    if beam.diagonal_bar is None:
        if special:
            _beam_check(result, beam, ln, h, acw, fyt, units, mpa)
            if latest and ln / h < 4.0 and beam.stirrup is not None and beam.stirrup_spacing:
                bar = beam.longitudinal_bar
                db = bar_size(bar, units)[0] if bar else math.inf
                s_max = coupling_tie_spacing(beam.fy, db, mpa, mm)
                result.checks.append(
                    Check(
                        "Stirrup spacing",
                        beam.stirrup_spacing / s_max,
                        "18.10.7.3(b)(iii), Table 18.10.7.4",
                        "s / s max",
                    )
                )
        else:
            _ordinary_check(result, beam, fyt, lam, units, mpa, mm)
        _flexure_check(result, beam, units, mpa)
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
    s_max = coupling_tie_spacing(beam.fy, db, mpa, mm) if latest else math.inf
    _confinement_checks(result, beam, bw, h, db, fyt, units, mpa, mm, s_max)


def _beam_check(
    result: CouplingResult,
    beam: CouplingBeam,
    ln: float,
    h: float,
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
    d = _bar_depth(beam, h, units)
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
    ve = result.vu
    if beam.longitudinal_bar is not None:
        steel = beam.longitudinal_bars * bar_size(beam.longitudinal_bar, units)[1]
        pull = 1.25 * beam.fy * steel
        mpr = pull * (d - 0.5 * pull / (0.85 * beam.fc * result.bw))
        ve = max(ve, 2.0 * mpr / ln)
        result.notes.append(
            "Ve is not less than 2 Mpr / ln of the longitudinal bars (18.6.5.1); the "
            "gravity shear of the beam is not added to it."
        )
    result.checks.append(
        Check(
            "Shear, stirrups",
            ve / result.phi_vn if result.phi_vn > 0.0 else math.inf,
            "18.10.7.3, 18.6.5",
            "Ve / φVn, Vn = Av fyt d / s (Vc = 0) ≤ 0.83√f'c Acw",
        )
    )


def _bar_depth(beam: CouplingBeam, h: float, units: UnitSystem) -> float:
    """``d`` to the bars of one face: the cover, the stirrup and half a bar."""
    stirrup = bar_size(beam.stirrup, units)[0] if beam.stirrup else 0.0
    bar = bar_size(beam.longitudinal_bar, units)[0] if beam.longitudinal_bar else 0.0
    return h - beam.cover - stirrup - bar / 2.0


def _flexure_check(
    result: CouplingResult, beam: CouplingBeam, units: UnitSystem, mpa: float
) -> None:
    """Mu / φMn of a beam without diagonals, tension steel of one face (22.3)."""
    if beam.longitudinal_bar is None:
        result.notes.append("Give the longitudinal bars to check the flexure of the beam.")
        return
    d = _bar_depth(beam, result.h, units)
    steel = beam.longitudinal_bars * bar_size(beam.longitudinal_bar, units)[1]
    found = ow.beam_flexure(
        steel=steel, fy=beam.fy, fc=beam.fc, bw=result.bw, d=d, es=ES_MPA * mpa, mpa=mpa
    )
    result.phi_mn = found.phi_mn
    result.checks.append(
        Check(
            "Flexure, longitudinal bars",
            result.mu / found.phi_mn if found.phi_mn > 0.0 else math.inf,
            "22.3",
            "Mu / φMn, Mn = As fy (d - a/2)",
        )
    )
    # 9.6.1.2 (SI), which 18.6.3.1 and 9.9.3.2 also ask for.
    least = max(0.25 * sqrt_fc(beam.fc, mpa), 1.4 * mpa) / beam.fy * result.bw * d
    result.checks.append(Check("Least flexural steel", least / steel, "9.6.1.2", "As,min / As"))


def _ordinary_check(
    result: CouplingResult,
    beam: CouplingBeam,
    fyt: float,
    lam: float,
    units: UnitSystem,
    mpa: float,
    mm: float,
) -> None:
    """The shear of a beam of an ordinary wall: 22.5, and 9.9 where it is deep."""
    bw, s = result.bw, beam.stirrup_spacing
    d = _bar_depth(beam, result.h, units)
    av = beam.stirrup_legs * bar_size(beam.stirrup, units)[1] if beam.stirrup and s else 0.0
    found = ow.beam_shear(av=av, fyt=fyt, s=s, d=d, bw=bw, fc=beam.fc, lam=lam, mpa=mpa)
    result.phi, result.vn, result.phi_vn = ow.PHI_SHEAR, found.vn, ow.PHI_SHEAR * found.vn
    result.checks.append(
        Check(
            "Shear, stirrups",
            result.vu / result.phi_vn,
            "22.5.5, 22.5.8",
            "Vu / φVn, Vn = 0.17λ√f'c bw d + Av fyt d / s",
        )
    )
    deep = result.ln / result.h < 4.0
    if deep:
        result.notes.append(
            "ln/h < 4: a deep beam (9.9). Its nonlinear strain distribution is not modelled; "
            "the distributed steel of 9.9.3.1 is checked."
        )
        if s is None or av == 0.0:
            result.checks.append(
                Check("Distributed steel", math.inf, "9.9.3.1", "no stirrups given")
            )
            return
        result.checks += [
            Check("Distributed steel", 0.0025 * bw * s / av, "9.9.3.1", "0.0025 bw s / Av"),
            Check("Stirrup spacing", s / ow.deep_beam_spacing(d, mm), "9.9.4.3", "s / s max"),
        ]
    elif s is not None and av > 0.0:
        # 9.7.6.2.2: halved where Vs passes 0.33√f'c bw d.
        high = found.vs > 0.33 * sqrt_fc(beam.fc, mpa) * bw * d
        s_max = min(d / 4.0, 300.0 * mm) if high else min(d / 2.0, 600.0 * mm)
        result.checks.append(Check("Stirrup spacing", s / s_max, "9.7.6.2.2", "s / s max"))
    elif result.vu > ow.PHI_SHEAR * 0.083 * lam * sqrt_fc(beam.fc, mpa) * bw * d:
        result.checks.append(Check("Least stirrups", math.inf, "9.6.3.1", "no stirrups given"))


def _confinement_checks(
    result: CouplingResult,
    beam: CouplingBeam,
    bw: float,
    h: float,
    db_diagonal: float,
    fyt: float,
    units: UnitSystem,
    mpa: float,
    mm: float,
    grade_spacing: float,
) -> None:
    """``grade_spacing``: the limit of Table 18.10.7.4 of ACI 318-25."""
    if beam.tie is None or beam.tie_spacing is None:
        result.checks.append(
            Check("Confinement of the diagonals", math.inf, "18.10.7.4(c), (d)", "no ties given")
        )
        return
    _dt, tie_area = bar_size(beam.tie, units)
    s, c = beam.tie_spacing, beam.cover
    if beam.confinement == "section":
        core_w, core_h = bw - 2.0 * c, h - 2.0 * c
        ag, ach = bw * h, core_w * core_h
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
                (bw / 2.0) / core_w,
                clause,
                "bw/2 / outside width of the group",
            )
        )
        result.checks.append(
            Check(
                "Diagonal group depth",
                (bw / 5.0) / core_h,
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
    result.checks.append(Check("Hoop spacing", s / min(s_max, grade_spacing), clause, "s / s max"))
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
