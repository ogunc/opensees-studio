"""An ordinary structural wall over the load sets (ACI 318-19 Chapter 11).

The part of :func:`services.concrete_walls.concrete_wall_check` for the walls whose
category is ``ordinary``: flexure with axial force (22.4), in-plane shear (11.5.4),
the axial strength for out-of-plane bending of the simplified method (11.5.3), the
least reinforcement (11.6) and its spacing (11.7). No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from opensees_studio.core.design import aci318_ordinary_walls as ow
from opensees_studio.core.design import aci318_walls as walls
from opensees_studio.core.design.aci318 import Check
from opensees_studio.core.design.wall_model import WallPier
from opensees_studio.core.sections.concrete import bar_size
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.services.flange_shear import AcrossShear
from opensees_studio.services.steel_demands import Alternative
from opensees_studio.services.wall_members import WallMember
from opensees_studio.services.wall_results import WallMemberResult, WallResult

#: Effective length factor of the simplified method: braced at each floor, free to rotate.
K = 1.0


def _strength(
    result: WallResult,
    row: WallMemberResult,
    member: WallMember,
    alternatives: Sequence[tuple[str, Alternative]],
    pier: WallPier,
    hw_lw: float,
    lam: float,
    mpa: float,
    mm: float,
) -> tuple[float, bool, bool]:
    """Fill ``row`` and add the axial check.

    ``(αc of the governing shear, whether it needs shear steel, whether it is low)``.
    """
    spec, acv = member.spec, member.acv
    ag = member.section.gross_area
    fyt = pier.fyt or pier.fy
    across = AcrossShear(member, row.rho_t, result.hw, pier.fc, fyt, lam, mpa)
    alpha_used, needs_steel, low = walls.alpha_c(hw_lw), False, True
    axial, off_centre = 0.0, False
    height = member.top - member.bottom
    phi_pn = ow.PHI_AXIAL * ow.simplified_axial(
        fc=pier.fc, ag=acv, k=K, lc=height, h=spec.thickness
    )
    for label, alt in alternatives:
        for at in member.read(alt):
            pu, vu, out = at.pu, at.vu, at.out_of_plane
            flexure, phi_mn = member.flexure(at)
            across.add(at)
            if flexure > row.flexure:
                row.flexure, row.pu, row.mu, row.phi_mn = flexure, pu, at.mu, phi_mn
                row.load_set = label
            alpha = ow.alpha_with_axial(hw_lw, pu, ag, mpa)
            phi_vn = ow.PHI_SHEAR * ow.shear_strength(
                alpha=alpha, acv=acv, fc=pier.fc, rho_t=row.rho_t, fyt=fyt, lam=lam, mpa=mpa
            )
            shear = abs(vu) / phi_vn if phi_vn > 0.0 else math.inf
            low = low and ow.low_shear(vu, alpha, acv, pier.fc, lam, mpa)
            if ow.required_rho_t(
                vu=vu,
                phi=ow.PHI_SHEAR,
                alpha=alpha,
                acv=acv,
                fc=pier.fc,
                fyt=fyt,
                lam=lam,
                mpa=mpa,
            ):
                needs_steel = True
            if shear > row.shear:
                row.shear, row.vu, row.ve, row.phi_vn = shear, vu, abs(vu), phi_vn
                alpha_used = alpha
            if pu > 0.0 and member.shape is None:
                if abs(out) <= pu * spec.thickness / 6.0:
                    axial = max(axial, pu / phi_pn if phi_pn > 0.0 else math.inf)
                else:
                    off_centre = True
    across.report(result, row.label, "11.5.4")
    if axial > 0.0:
        result.checks.append(
            Check(
                f"Axial force, out of plane, {row.label}",
                axial,
                "11.5.3.1",
                "Pu / φPn, Pn = 0.55 f'c Ag (1 - (k lc / 32h)²), k = 1",
            )
        )
        least = ow.simplified_thickness(height, spec.length, mm)
        result.checks.append(
            Check(f"Thickness, {row.label}", least / spec.thickness, "11.3.1.1", "h min / h")
        )
    if off_centre:
        result.notes.append(
            f"{row.label}: in some load set the out-of-plane eccentricity is above h/6; the "
            "bending out of the plane is not checked there (11.5.2, 11.8)."
        )
    return alpha_used, needs_steel, low


def _reinforcement(
    result: WallResult,
    row: WallMemberResult,
    member: WallMember,
    pier: WallPier,
    units: UnitSystem,
    *,
    hw_lw: float,
    low: bool,
    needs_steel: bool,
    mpa: float,
    mm: float,
) -> None:
    """11.6, 11.7.2, 11.7.3 and 11.7.4."""
    spec = member.spec
    bars = walls.wall_bars(spec, units)
    largest = max(bar_size(b, units)[0] for b in (spec.web_bar, spec.horizontal_bar))
    small = largest <= 16.0 * mm * (1.0 + 1e-9) and min(
        pier.fy, pier.fyt or pier.fy
    ) >= 420.0 * mpa * (
        1.0 - 0.02  # Grade 60 is 414 MPa
    )
    rho_l_min, rho_t_min = ow.minimum_ratios(
        low=low,
        small_bars=small,
        hw_lw=hw_lw,
        rho_t=row.rho_t,
        rho_t_required=row.rho_t_required,
    )
    clause = "11.6.1" if low else "11.6.2"
    s_vertical, s_horizontal = ow.spacing_limits(
        spec.thickness, spec.length, mm, shear_steel_needed=needs_steel
    )
    result.checks += [
        Check(
            f"Vertical steel ρl, {row.label}",
            rho_l_min * member.thickest / row.rho_l,
            clause,
            "ρl,min / ρl",
        ),
        Check(
            f"Horizontal steel ρt, {row.label}",
            rho_t_min * member.thickest / row.rho_t,
            clause,
            "ρt,min / ρt",
        ),
        Check(
            f"Vertical bar spacing, {row.label}",
            bars.web_spacing / s_vertical,
            "11.7.2.1",
            "s / s max",
        ),
        Check(
            f"Horizontal bar spacing, {row.label}",
            spec.horizontal_spacing / s_horizontal,
            "11.7.3.1",
            "s / s max",
        ),
    ]
    if spec.curtains < 2 and spec.thickness > 250.0 * mm * (1.0 + 1e-9):
        result.checks.append(
            Check(f"Two curtains, {row.label}", 2.0, "11.7.2.3", "one curtain given")
        )
    region = walls.boundary_region(spec)
    end = float(bars.ends[:, 2].sum()) / 2.0 / (spec.thickness * region) if region else 0.0
    if end > 0.01 or float(bars.all[:, 2].sum()) > 0.01 * spec.length * spec.thickness:
        row.boundary = "ties (11.7.4.1)"
        if spec.tie is None or spec.tie_spacing is None:
            result.notes.append(
                f"{row.label}: the steel ratio of the ends is above 0.01; bars needed in "
                "compression must be tied (11.7.4.1) and no ties are given."
            )
    else:
        row.boundary = "none required"


def check_ordinary_wall(
    result: WallResult,
    stack: Sequence[WallMember],
    alternatives: Sequence[tuple[str, Alternative]],
    pier: WallPier,
    *,
    units: UnitSystem,
    lam: float,
    mpa: float,
) -> None:
    """Every check of Chapter 11 on ``stack``, whose hw and lw ``result`` already has."""
    mm = length_scale(UnitSystem.SI_MM_N, units)
    hw_lw = result.hw / result.lw
    fyt = pier.fyt or pier.fy
    for member in stack:
        spec = member.spec
        row = WallMemberResult(
            element_id=member.key,
            label=member.label,
            bottom=member.bottom,
            top=member.top,
            spec=spec,
            flanges=member.flanges,
        )
        row.rho_l, row.rho_t = walls.web_ratios(spec, units)
        alpha, needs_steel, low = _strength(
            result, row, member, alternatives, pier, hw_lw, lam, mpa, mm
        )
        row.rho_t_required = ow.required_rho_t(
            vu=row.vu,
            phi=ow.PHI_SHEAR,
            alpha=alpha,
            acv=member.acv,
            fc=pier.fc,
            fyt=fyt,
            lam=lam,
            mpa=mpa,
        )
        result.checks += [
            Check(
                f"Flexure with axial force, {row.label}",
                row.flexure,
                "11.5.2.1, 22.4",
                "Mu / φMn at Pu"
                if member.shape is None
                else "M2 and M3 together over the strength in their direction, at Pu",
            ),
            Check(f"Shear, {row.label}", row.shear, "11.5.4", "Vu / φVn"),
        ]
        _reinforcement(
            result,
            row,
            member,
            pier,
            units,
            hw_lw=hw_lw,
            low=low,
            needs_steel=needs_steel,
            mpa=mpa,
            mm=mm,
        )
        result.members.append(row)


__all__ = ["K", "check_ordinary_wall"]
