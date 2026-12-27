"""The saved AISC 360 Chapter J checks of a project (Design → Connection Checks).

:func:`chapter_j_results` runs each :class:`ChapterJCheck` of the project through its
strength function of :mod:`core.design.chapter_j`, with the constants of the code
converted to the project's units.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from opensees_studio.core.design.calc import CalcStep
from opensees_studio.core.design.chapter_j import (
    bearing_strength,
    block_shear_strength,
    bolt_bearing_strength,
    bolt_shear_strength,
    bolt_tension_strength,
    concrete_bearing_strength,
    fillet_weld_strength,
    flange_local_bending,
    plate_shear_rupture,
    plate_shear_yielding,
    slip_critical_strength,
    splice_strength,
    web_compression_buckling,
    web_local_crippling,
    web_local_yielding,
    web_sidesway_buckling,
)
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.units import UnitSystem, labels_for, length_scale, stress_scale


@dataclass
class ChapterJResult:
    """One saved AISC 360 Chapter J check and its outcome."""

    check_id: int
    name: str
    check_type: str
    demand: float = 0.0
    nominal: float = 0.0
    available: float = 0.0
    ratio: float = 0.0
    status: str = "not checked"
    equation: str = ""
    steps: list[CalcStep] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _value(value: float | int | None, name: str) -> float:
    if value is None:
        raise ValueError(f"Missing {name} for this Chapter J check.")
    return float(value)


def _filler_constants(units: Any) -> tuple[float, float]:
    """J5.2 threshold and slope in the project's length units."""
    if units == UnitSystem.SI_MM_N:
        return 6.0, 0.0154
    if units == UnitSystem.SI_M_N:
        return 0.006, 15.4
    if units == UnitSystem.US_FT_KIP:
        return 0.25 / 12.0, 4.8
    if units == UnitSystem.US_IN_KIP:
        return 0.25, 0.4
    # Any other system: the SI values (6 mm, 0.0154 per mm) in its length unit;
    # US systems from the inch values.
    if labels_for(units).length in ("in", "ft"):
        inch = length_scale(UnitSystem.US_IN_KIP, units)
        return 0.25 * inch, 0.4 / inch
    mm = length_scale(UnitSystem.SI_MM_N, units)
    return 6.0 * mm, 0.0154 / mm


def _standard_hole(diameter: float, units: Any) -> float:
    """Standard hole of AISC 360 Table J3.3 (US) or J3.3M (SI) in the project's lengths."""
    if labels_for(units).length in ("in", "ft"):
        inch = length_scale(UnitSystem.US_IN_KIP, units)
        return diameter + (inch / 8.0 if diameter >= inch * (1.0 - 1e-9) else inch / 16.0)
    mm = length_scale(UnitSystem.SI_MM_N, units)
    return diameter + (3.0 * mm if diameter > 22.0 * mm * (1.0 + 1e-9) else 2.0 * mm)


def _sidesway_cr(units: Any) -> tuple[float, float]:
    """J10.4 Cr (low, high) in the project's stress unit."""
    if units == UnitSystem.SI_MM_N:
        return 3.3e6, 6.6e6
    if units == UnitSystem.SI_M_N:
        return 3.3e12, 6.6e12
    if units == UnitSystem.US_FT_KIP:
        return 480_000.0 * 144.0, 960_000.0 * 144.0
    if units == UnitSystem.US_IN_KIP:
        return 480_000.0, 960_000.0
    # Any other system: the SI (MPa) or US (ksi) values in its stress unit.
    if labels_for(units).length in ("in", "ft"):
        ksi = stress_scale(UnitSystem.US_IN_KIP, units)
        return 480_000.0 * ksi, 960_000.0 * ksi
    mpa = stress_scale(UnitSystem.SI_MM_N, units)
    return 3.3e6 * mpa, 6.6e6 * mpa


def chapter_j_strength(check: Any, method: Any, *, units: Any) -> Any:
    """Dispatch one saved Chapter J check to its strength function."""
    kind = check.check_type
    filler_threshold, filler_slope = _filler_constants(units)
    if kind == "fillet_weld":
        return fillet_weld_strength(
            fexx=_value(check.fexx, "fexx"),
            leg=_value(check.weld_leg, "weld_leg"),
            length=_value(check.weld_length, "weld_length"),
            both_sides=check.weld_both_sides,
            angle=check.weld_angle,
            hss_end_tension=check.weld_hss_end,
            filler_thickness=check.filler_thickness,
            filler_transfers_force=check.filler_transfers_force,
            method=method,
        )
    if kind == "bolt_shear":
        return bolt_shear_strength(
            fnv=_value(check.fn, "fn"),
            diameter=_value(check.bolt_diameter, "bolt_diameter"),
            count=int(_value(check.bolt_count, "bolt_count")),
            filler_thickness=check.filler_thickness,
            filler_threshold=filler_threshold,
            filler_slope=filler_slope,
            method=method,
        )
    if kind == "bolt_tension":
        return bolt_tension_strength(
            fnt=_value(check.fn, "fn"),
            diameter=_value(check.bolt_diameter, "bolt_diameter"),
            count=int(_value(check.bolt_count, "bolt_count")),
            method=method,
        )
    if kind == "bolt_bearing":
        diameter = _value(check.bolt_diameter, "bolt_diameter")
        return bolt_bearing_strength(
            fu=_value(check.fu, "fu"),
            thickness=_value(check.thickness, "thickness"),
            diameter=diameter,
            count=int(_value(check.bolt_count, "bolt_count")),
            edge_distance=_value(check.edge_distance, "edge_distance"),
            hole_diameter=check.hole_diameter or _standard_hole(diameter, units),
            deformation=check.deformation,
            method=method,
        )
    if kind == "slip_critical":
        return slip_critical_strength(
            mu=_value(check.mu, "mu"),
            tb=_value(check.tb, "tb"),
            ns=int(_value(check.slip_planes, "slip_planes")),
            count=int(_value(check.bolt_count, "bolt_count")),
            hole_type=check.hole_type,
            method=method,
        )
    if kind == "plate_shear_yielding":
        return plate_shear_yielding(
            fy=_value(check.fy, "fy"), agv=_value(check.agv, "agv"), method=method
        )
    if kind == "plate_shear_rupture":
        return plate_shear_rupture(
            fu=_value(check.fu, "fu"), anv=_value(check.anv, "anv"), method=method
        )
    if kind == "block_shear":
        return block_shear_strength(
            fy=_value(check.fy, "fy"),
            fu=_value(check.fu, "fu"),
            agv=_value(check.agv, "agv"),
            anv=_value(check.anv, "anv"),
            ant=float(check.ant or 0.0),
            uniform_tension=check.uniform_tension,
            method=method,
        )
    if kind == "bearing_strength":
        return bearing_strength(
            fy=_value(check.fy, "fy"),
            apb=_value(check.apb, "apb"),
            method=method,
        )
    if kind == "concrete_bearing":
        return concrete_bearing_strength(
            fc=_value(check.fc, "fc"),
            a1=_value(check.a1, "a1"),
            a2=check.a2,
            method=method,
        )
    if kind == "splice":
        return splice_strength(
            nominal=_value(check.splice_nominal, "splice_nominal"),
            method=method,
        )
    if kind == "flange_local_bending":
        return flange_local_bending(
            fyf=_value(check.fy, "fy"),
            tf=_value(check.flange_thickness, "flange_thickness"),
            bf=_value(check.flange_width, "flange_width"),
            lb=_value(check.bearing_length, "bearing_length"),
            distance_to_end=_value(check.distance_to_end, "distance_to_end"),
            method=method,
        )
    if kind == "web_local_yielding":
        return web_local_yielding(
            fyw=_value(check.fy, "fy"),
            tw=_value(check.web_thickness, "web_thickness"),
            k=_value(check.fillet_k, "fillet_k"),
            lb=_value(check.bearing_length, "bearing_length"),
            d=_value(check.member_depth, "member_depth"),
            distance_to_end=_value(check.distance_to_end, "distance_to_end"),
            method=method,
        )
    if kind == "web_local_crippling":
        return web_local_crippling(
            fyw=_value(check.fy, "fy"),
            e=_value(check.elastic_modulus, "elastic_modulus"),
            tw=_value(check.web_thickness, "web_thickness"),
            tf=_value(check.flange_thickness, "flange_thickness"),
            d=_value(check.member_depth, "member_depth"),
            lb=_value(check.bearing_length, "bearing_length"),
            distance_to_end=_value(check.distance_to_end, "distance_to_end"),
            qf=check.chord_factor,
            method=method,
        )
    if kind == "web_sidesway_buckling":
        cr_low, cr_high = _sidesway_cr(units)
        return web_sidesway_buckling(
            fy=_value(check.fy, "fy"),
            sx=_value(check.section_modulus, "section_modulus"),
            mr=_value(check.required_moment, "required_moment"),
            tw=_value(check.web_thickness, "web_thickness"),
            tf=_value(check.flange_thickness, "flange_thickness"),
            h=_value(check.clear_web_height, "clear_web_height"),
            bf=_value(check.flange_width, "flange_width"),
            lb=_value(check.bearing_length, "bearing_length"),
            restrained=check.flange_restrained,
            cr_low=cr_low,
            cr_high=cr_high,
            method=method,
        )
    if kind == "web_compression_buckling":
        return web_compression_buckling(
            e=_value(check.elastic_modulus, "elastic_modulus"),
            fyw=_value(check.fy, "fy"),
            tw=_value(check.web_thickness, "web_thickness"),
            h=_value(check.clear_web_height, "clear_web_height"),
            qf=check.chord_factor,
            distance_to_end=_value(check.distance_to_end, "distance_to_end"),
            d=_value(check.member_depth, "member_depth"),
            method=method,
        )
    raise ValueError(f"Unknown Chapter J check type {kind!r}.")


def chapter_j_results(project: Any, settings: DesignSettings) -> list[ChapterJResult]:
    """Run every saved Chapter J check with the design method."""
    out: list[ChapterJResult] = []
    for check in project.chapter_j_checks:
        result = ChapterJResult(
            check_id=check.id,
            name=check.name,
            check_type=check.check_type,
            demand=check.demand,
        )
        try:
            strength = chapter_j_strength(
                check,
                settings.method,
                units=project.meta.units,
            )
        except ValueError as exc:
            result.status = "invalid"
            result.notes.append(str(exc))
            out.append(result)
            continue
        result.nominal = strength.nominal
        result.available = strength.available
        if strength.available <= 0.0 and strength.nominal <= 0.0:
            result.status = "not required"
            result.ratio = 0.0
        else:
            result.ratio = (
                check.demand / strength.available if strength.available > 0.0 else math.inf
            )
            result.status = "OK" if result.ratio <= 1.0 else "NG"
        result.equation = strength.equation
        result.steps = list(strength.steps)
        result.notes = list(strength.notes)
        out.append(result)
    return out
