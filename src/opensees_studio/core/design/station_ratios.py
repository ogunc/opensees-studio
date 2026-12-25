"""The ratios of a member check for many demands at once, with numpy.

A steel frame check evaluates every member at every station of every load set:
on a model with hundreds of combinations that is millions of calls of
:func:`core.design.aisc360.check_member` or :func:`core.design.aisi_s100.check_member`.
These functions compute the same ratios for a whole member in a few array
operations. They follow the scalar formulas operation by operation with
the same IEEE arithmetic, so the values are the scalar check's to the last
bit; the scalar functions stay the reference, and the caller checks the
stations that govern again with them.

Each function returns ``{ratio name: array}`` in the order the scalar check
fills ``MemberCheck.ratios``, with NaN where a ratio does not apply (``Tension``
at a station in compression and the other way round), or None when the scalar
check would not give a plain number (a zero strength, a length the P-delta
amplifier refuses): the caller then falls back to the scalar check.
"""

from __future__ import annotations

import math

import numpy as np

from opensees_studio.core.design import aisi_s100
from opensees_studio.core.design.aisc360 import (
    Method,
    Steel,
    SteelShape,
    StrengthMemo,
    TorsionalBracing,
    member_strengths,
    squash_load,
)

Ratios = dict[str, np.ndarray]


def _groups(
    tension: np.ndarray, cb: np.ndarray, sheeted: np.ndarray | None
) -> tuple[np.ndarray, np.ndarray]:
    """``(keys, inverse)``: the distinct (tension, Cb, sheeted) of the demands."""
    columns = [tension.astype(float), cb]
    if sheeted is not None:
        columns.append(sheeted.astype(float))
    keys, inverse = np.unique(np.column_stack(columns), axis=0, return_inverse=True)
    return keys, inverse.reshape(-1)


def _amplified(
    axial: np.ndarray,
    moment_major: np.ndarray,
    moment_minor: np.ndarray,
    *,
    factor: float,
    steel: Steel,
    py: float,
    ix: float,
    iy: float,
    length_x: float,
    length_y: float,
    k_x: float,
    k_y: float,
    method: Method,
) -> tuple[np.ndarray, np.ndarray] | None:
    """The moments times ``B1`` where the member is in compression (A-8-3, ``factor`` tau_b EI).

    ``py`` is what ``tau_b`` divides by: ``Pns`` of C2.3 for AISC 360.
    """
    if length_x <= 0.0 or k_x <= 0.0 or length_y <= 0.0 or k_y <= 0.0:
        return None
    mrx = moment_major.copy()
    mry = moment_minor.copy()
    compressed = axial < 0.0
    if not compressed.any():
        return mrx, mry
    alpha = 1.0 if method == "LRFD" else 1.6
    pr = -axial[compressed]
    if py <= 0.0:
        tau = np.ones_like(pr)
    else:
        ratio = alpha * np.maximum(0.0, pr) / py
        tau = np.where(
            ratio <= 0.5, 1.0, np.maximum(0.0, np.minimum(1.0, 4.0 * ratio * (1.0 - ratio)))
        )
    rigidity = factor * tau * steel.E
    with np.errstate(divide="ignore", invalid="ignore"):
        for inertia, length, k, moments in (
            (ix, length_x, k_x, mrx),
            (iy, length_y, k_y, mry),
        ):
            pe = math.pi**2 * rigidity * inertia / (k * length) ** 2
            denominator = 1.0 - alpha * pr / pe
            amplifier = np.where(
                pr <= 0.0,
                1.0,
                np.where(
                    pe <= 0.0,
                    math.inf,
                    np.where(denominator <= 0.0, math.inf, np.maximum(1.0, 1.0 / denominator)),
                ),
            )
            moments[compressed] = moments[compressed] * amplifier
    return mrx, mry


def aisc_ratios(
    shape: SteelShape,
    steel: Steel,
    method: Method,
    axial: np.ndarray,
    moment_major: np.ndarray,
    moment_minor: np.ndarray,
    shear_major: np.ndarray,
    shear_minor: np.ndarray,
    cb: np.ndarray,
    *,
    length_x: float,
    length_y: float,
    length_ltb: float,
    k_x: float = 1.0,
    k_y: float = 1.0,
    net_area: float | None = None,
    shear_lag: float = 1.0,
    torsion: TorsionalBracing | None = None,
    p_delta: bool = False,
    memo: StrengthMemo | None = None,
) -> Ratios | None:
    """:func:`~opensees_studio.core.design.aisc360.check_member`'s ratios for every demand.

    None for a shape checked about its principal axes (an unequal-leg angle):
    the scalar check handles it.
    """
    if hasattr(shape, "principal_moments"):
        return None
    tension = axial >= 0.0
    keys, inverse = _groups(tension, cb, None)
    capacities = np.empty((len(keys), 5))
    for row, (in_tension, group_cb) in enumerate(keys):
        found = member_strengths(
            shape,
            steel,
            method,
            tension=bool(in_tension),
            cb=float(group_cb),
            length_x=length_x,
            length_y=length_y,
            length_ltb=length_ltb,
            k_x=k_x,
            k_y=k_y,
            net_area=net_area,
            shear_lag=shear_lag,
            torsion=torsion,
            memo=memo,
        )
        capacities[row] = [strength.available for strength in found]
    if not (capacities > 0.0).all() or not np.isfinite(capacities).all():
        return None
    pa, mcx, mcy, vcx, vcy = (capacities[inverse, column] for column in range(5))
    mrx, mry = moment_major, moment_minor
    if p_delta:
        amplified = _amplified(
            axial,
            moment_major,
            moment_minor,
            factor=0.8,
            steel=steel,
            py=squash_load(shape, steel, method, memo),
            ix=shape.Ix,
            iy=shape.Iy,
            length_x=length_x,
            length_y=length_y,
            k_x=k_x,
            k_y=k_y,
            method=method,
        )
        if amplified is None:
            return None
        mrx, mry = amplified
    axial_ratio = np.abs(axial) / pa
    major = np.abs(mrx) / mcx
    minor = np.abs(mry) / mcy
    p = np.abs(axial) / pa
    m = np.abs(mrx) / mcx + np.abs(mry) / mcy
    interaction = np.where(p >= 0.2, p + 8.0 / 9.0 * m, p / 2.0 + m)
    first = "Tension" if tension[0] else "Compression"
    other = "Compression" if tension[0] else "Tension"
    out: Ratios = {first: np.where(tension if tension[0] else ~tension, axial_ratio, np.nan)}
    out["Major flexure"] = major
    out["Minor flexure"] = minor
    out["Major shear"] = np.abs(shear_major) / vcx
    out["Minor shear"] = np.abs(shear_minor) / vcy
    out["P-M interaction"] = interaction
    out[other] = np.where(~tension if tension[0] else tension, axial_ratio, np.nan)
    return out


def aisi_ratios(
    member: aisi_s100.ColdFormedMember,
    steel: Steel,
    method: Method,
    axial: np.ndarray,
    moment_major: np.ndarray,
    moment_minor: np.ndarray,
    shear_major: np.ndarray,
    shear_minor: np.ndarray,
    cb: np.ndarray,
    *,
    sheeted: np.ndarray | None,
    length_x: float,
    length_y: float,
    length_ltb: float,
    k_x: float = 1.0,
    k_y: float = 1.0,
    net_area: float | None = None,
    shear_lag: float = 1.0,
    p_delta: bool = False,
    inch: float = 1.0,
    ksi: float = 1.0,
    memo: StrengthMemo | None = None,
) -> Ratios | None:
    """:func:`~opensees_studio.core.design.aisi_s100.check_member`'s ratios for every demand.

    ``sheeted`` is the ``sheeted`` argument of each demand, or None for a
    member without sheeting.
    """
    tension = axial >= 0.0
    keys, inverse = _groups(tension, cb, sheeted)
    capacities = np.empty((len(keys), 8))
    for row, key in enumerate(keys):
        found = aisi_s100.member_strengths(
            member,
            steel,
            method,
            tension=bool(key[0]),
            cb=float(key[1]),
            sheeted=None if sheeted is None else bool(key[2]),
            length_x=length_x,
            length_y=length_y,
            length_ltb=length_ltb,
            k_x=k_x,
            k_y=k_y,
            net_area=net_area,
            shear_lag=shear_lag,
            inch=inch,
            ksi=ksi,
            memo=memo,
        )
        capacities[row] = [
            found.axial.available,
            found.major.available,
            found.minor.available,
            found.v_major.available,
            found.v_minor.available,
            found.mxt,
            found.myt,
            found.mao,
        ]
    if not (capacities > 0.0).all() or not np.isfinite(capacities).all():
        return None
    pa, mcx, mcy, vcx, vcy, mxt, myt, mao = (capacities[inverse, column] for column in range(8))
    mrx, mry = moment_major, moment_minor
    if p_delta:
        amplified = _amplified(
            axial,
            moment_major,
            moment_minor,
            factor=0.9,
            steel=steel,
            py=steel.Fy * member.A,
            ix=member.Ix,
            iy=member.Iy,
            length_x=length_x,
            length_y=length_y,
            k_x=k_x,
            k_y=k_y,
            method=method,
        )
        if amplified is None:
            return None
        mrx, mry = amplified
    axial_ratio = np.abs(axial) / pa
    major = np.abs(mrx) / mcx
    minor = np.abs(mry) / mcy
    v_major = np.abs(shear_major) / vcx
    p = np.abs(axial) / pa
    on_tension = np.abs(mrx) / mxt + np.abs(mry) / myt + p
    on_compression = major + minor - p
    interaction = np.where(tension, np.maximum(on_tension, on_compression), p + major + minor)
    first = "Tension" if tension[0] else "Compression"
    other = "Compression" if tension[0] else "Tension"
    out: Ratios = {first: np.where(tension if tension[0] else ~tension, axial_ratio, np.nan)}
    out["Major flexure"] = major
    out["Minor flexure"] = minor
    out["Major shear"] = v_major
    out["Minor shear"] = np.abs(shear_minor) / vcy
    out["P-M interaction"] = interaction
    # math.hypot, not numpy's: the two may differ in the last bit.
    bending = (np.abs(mrx) / mao).tolist()
    out["Flexure and shear"] = np.array(list(map(math.hypot, bending, v_major.tolist())))
    out[other] = np.where(~tension if tension[0] else tension, axial_ratio, np.nan)
    return out
