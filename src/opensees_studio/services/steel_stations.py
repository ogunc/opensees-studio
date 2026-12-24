"""One member of the steel frame check at its stations: the scalar check and the screen.

:func:`services.steel_design.steel_frame_check` reads, for every member, the
demands of every load set at :data:`~services.steel_design.STATIONS` points.
:func:`station_demand` and :func:`station_check` turn one of those points into
the member check; the frame check uses them for every station when it has to.

:func:`screen` finds the same answer for a whole member at once: the ratios of
every station from :mod:`core.design.station_ratios` (numpy, the same
arithmetic as the scalar check), checked against the scalar check at the
stations that decide the result.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from opensees_studio.core.design import aisc360_torsion, aisi_s100, ec3
from opensees_studio.core.design.aisc360 import (
    Demand,
    MemberCheck,
    Method,
    Steel,
    StrengthMemo,
    TorsionalBracing,
    check_member,
)
from opensees_studio.core.design.calc import LimitStateCheck
from opensees_studio.core.design.station_ratios import aisc_ratios, aisi_ratios

#: One ksi in MPa (the frame check carries one ksi in the project's stresses).
KSI_IN_MPA = 6.894757293168361


@dataclass
class MemberSetup:
    """Everything of one member's check but the demand."""

    shape: Any
    cold: bool
    """True for a cold-formed member (AISI S100), False for AISC 360."""
    steel: Steel
    method: Method
    length_x: float
    length_y: float
    length_ltb: float
    k_x: float
    k_y: float
    net_area: float | None
    shear_lag: float
    p_delta: bool
    memo: StrengthMemo
    ksi: float
    inch: float
    sheeted_side: float
    m_major: str
    m_minor: str
    v_major: str
    v_minor: str
    about_major: bool
    edition: str = "AISC 360-22"
    """The code of the design settings: an AISC 360 edition (360-22 adds H3 torsion of
    HSS) or :data:`core.design.ec3.EDITION`."""
    gamma_m: tuple[float, float, float] = (1.0, 1.0, 1.25)
    """The EN 1993-1-1 partial factors, read only under that code."""
    torsion: TorsionalBracing | None = None
    """How an I-shape is held against twist (AISC 360 E4), read only by that code."""


def scalar_only(code: str, shape: Any) -> bool:
    """True when the arrays of :func:`screen` cannot stand for the scalar check: the
    torsion of an HSS under AISC 360-22 (H3), and every member under EN 1993-1-1."""
    return code == ec3.EDITION or (code == "AISC 360-22" and aisc360_torsion.is_hss(shape))


def station_demand(
    setup: MemberSetup, values: Mapping[str, Sequence[float]], k: int, cb: float
) -> Demand:
    """The demand at station ``k`` (``values``: component name to Python floats per station).

    The diagrams draw compression positive (OpenSees' end-i axial force); the
    check takes tension positive.
    """
    if not setup.about_major:
        return Demand(
            axial=-values["N"][k],
            moment_major=0.0,
            moment_minor=values["M3"][k],
            shear_major=0.0,
            shear_minor=values["V2"][k],
        )
    return Demand(
        axial=-values["N"][k],
        moment_major=values[setup.m_major][k] if setup.m_major else 0.0,
        moment_minor=values[setup.m_minor][k] if setup.m_minor else 0.0,
        shear_major=values[setup.v_major][k] if setup.v_major else 0.0,
        shear_minor=values[setup.v_minor][k] if setup.v_minor else 0.0,
        cb=cb,
        torsion=values["T"][k] if setup.edition == "AISC 360-22" and "T" in values else 0.0,
    )


def _sheeted(setup: MemberSetup) -> bool:
    return bool(setup.cold and setup.sheeted_side and setup.m_major and setup.about_major)


def station_check(setup: MemberSetup, demand: Demand, *, records: bool) -> MemberCheck:
    """The member check of one demand: AISI S100 for a cold-formed member, else AISC 360
    or EN 1993-1-1 by the settings' code."""
    if not setup.cold and setup.edition == ec3.EDITION:
        return ec3.check_member(
            setup.shape,
            setup.steel,
            demand,
            length_x=setup.length_x,
            length_y=setup.length_y,
            length_ltb=setup.length_ltb,
            k_x=setup.k_x,
            k_y=setup.k_y,
            net_area=setup.net_area,
            mpa=setup.ksi / KSI_IN_MPA,
            mm=setup.inch / 25.4,
            factors=ec3.PartialFactors(*setup.gamma_m),
            records=records,
        )
    extra: dict[str, Any] = {}
    if setup.cold:
        # One ksi in the project's stresses, for the Fy limit of B4.1.
        extra["ksi"] = setup.ksi
    else:
        extra["torsion"] = setup.torsion
    if _sheeted(setup):
        # True when this station's moment compresses the sheeted flange.
        extra["sheeted"] = setup.sheeted_side * demand.moment_major >= 0.0
        extra["inch"] = setup.inch
    return (aisi_s100.check_member if setup.cold else check_member)(
        setup.shape,
        setup.steel,
        setup.method,
        demand,
        length_x=setup.length_x,
        length_y=setup.length_y,
        length_ltb=setup.length_ltb,
        k_x=setup.k_x,
        k_y=setup.k_y,
        net_area=setup.net_area,
        shear_lag=setup.shear_lag,
        p_delta=setup.p_delta,
        memo=setup.memo,
        records=records,
        **extra,
    )


def _arrays(
    setup: MemberSetup, plan: Sequence[tuple[Mapping[str, np.ndarray], float]]
) -> tuple[np.ndarray, ...]:
    """Axial force, moments, shears and Cb of every station of ``plan``, flattened."""

    def stacked(name: str) -> np.ndarray:
        return np.concatenate([values[name] for values, _ in plan]) if name else zeros

    stations = len(plan[0][0]["N"])
    zeros = np.zeros(stations * len(plan))
    axial = -np.concatenate([values["N"] for values, _ in plan])
    if not setup.about_major:
        return axial, zeros, stacked("M3"), zeros, stacked("V2"), np.ones_like(zeros)
    cb = np.repeat([float(value) for _, value in plan], stations)
    return (
        axial,
        stacked(setup.m_major),
        stacked(setup.m_minor),
        stacked(setup.v_major),
        stacked(setup.v_minor),
        cb,
    )


def _ratios(setup: MemberSetup, arrays: tuple[np.ndarray, ...]) -> dict[str, np.ndarray] | None:
    common: dict[str, Any] = {
        "length_x": setup.length_x,
        "length_y": setup.length_y,
        "length_ltb": setup.length_ltb,
        "k_x": setup.k_x,
        "k_y": setup.k_y,
        "net_area": setup.net_area,
        "shear_lag": setup.shear_lag,
        "p_delta": setup.p_delta,
        "memo": setup.memo,
    }
    if not setup.cold:
        return aisc_ratios(
            setup.shape, setup.steel, setup.method, *arrays, torsion=setup.torsion, **common
        )
    sheeted = setup.sheeted_side * arrays[1] >= 0.0 if _sheeted(setup) else None
    return aisi_ratios(
        setup.shape,
        setup.steel,
        setup.method,
        *arrays,
        sheeted=sheeted,
        inch=setup.inch,
        ksi=setup.ksi,
        **common,
    )


def limit_states(
    governing: MemberCheck, at_maximum: Mapping[str, MemberCheck]
) -> list[LimitStateCheck]:
    """Every limit state of a member, each where its own ratio is largest.

    ``governing`` is the check of the governing station with its records and
    ``at_maximum`` the check, with records, of the station where each named
    ratio is largest. The limit states of the governing station keep their
    order; the ones that do not act there (tension in a member that governs in
    compression) follow. One without a ratio of its own stays as it was at the
    governing station.
    """
    found = {check.name: check for check in governing.checks}
    for name, at in at_maximum.items():
        for check in at.checks:
            if check.name == name:
                found[name] = check
    return list(found.values())


def screen(
    setup: MemberSetup, plan: Sequence[tuple[Mapping[str, np.ndarray], float]]
) -> tuple[dict[str, tuple[float, int, int]], tuple[float, int, int]] | None:
    """The largest of each ratio and the governing station over ``plan``, or None.

    ``plan`` holds, per load alternative, its demands at the stations
    (component name to array) and its ``Cb``. The answer is what checking
    every station in order with :func:`station_check` gives: ``{ratio name:
    (largest value, alternative index, station index)}`` in the order the names
    first appear, and the same three of the governing ratio; the station is the
    first that reaches the value.

    The array ratios are the scalar ones bit for bit; as a guard, the station
    of each largest ratio and the governing station are checked again with the
    scalar check, and any difference gives None. None also when the arrays
    cannot stand in for the scalar check (a NaN, a zero strength): the caller
    then checks every station.
    """
    if not plan:
        return None
    arrays = _arrays(setup, plan)
    ratios = _ratios(setup, arrays)
    if ratios is None:
        return None
    stations = len(plan[0][0]["N"])
    exact: dict[int, MemberCheck] = {}

    def checked(index: int) -> MemberCheck:
        found = exact.get(index)
        if found is None:
            alternative, k = divmod(index, stations)
            values, cb = plan[alternative]
            rows = {name: array.tolist() for name, array in values.items()}
            found = exact[index] = station_check(
                setup, station_demand(setup, rows, k, cb), records=False
            )
        return found

    largest: dict[str, tuple[float, int, int]] = {}
    governing = np.full(len(arrays[0]), -np.inf)
    tension = arrays[0] >= 0.0
    everywhere = np.ones_like(tension)
    for name, values in ratios.items():
        applies = {"Tension": tension, "Compression": ~tension}.get(name, everywhere)
        if not applies.any():
            continue
        if np.isnan(values[applies]).any() or (values[applies] < 0.0).any():
            # 0 times an infinite amplifier: leave such a member to the scalar loop.
            return None
        where = int(np.argmax(np.where(applies, values, -np.inf)))
        top = float(values[where])
        if checked(where).ratios.get(name) != top:
            return None
        largest[name] = (top, *divmod(where, stations))
        governing = np.where(applies, np.maximum(governing, values), governing)
    # The first station that reaches the largest governing ratio, as the scalar
    # loop keeps it (a later station replaces it only with a larger ratio).
    index = int(np.argmax(governing))
    check = checked(index)
    ratio = max(check.ratios.values()) if check.ratios else 0.0
    if ratio != float(governing[index]):
        return None
    return largest, (ratio, *divmod(index, stations))
