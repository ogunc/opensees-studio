"""Design → Deck Diaphragms: ASCE 7-16 12.10 forces and SDI deck strength of floor diaphragms.

For each diaphragm of ``DesignSettings.diaphragms`` (a storey of the model, a
direction, a span between two lines of resistance and a depth across the load):

- **Fpx** (Eq. 12.10-1 to 12.10-3) from the storey forces of the equivalent
  lateral force case along that direction (the differences of its storey
  shears) and the weights of the levels (the mass the solver gets, times g);
  ``SDS`` is the design settings' and ``Ie`` the diaphragm settings'.
- The diaphragm as a simple beam under ``Fpx`` spread over its span: the end
  shear ``Fpx / 2`` and the unit shear ``v`` over the depth, the chord force
  ``Fpx L / (8 D)``, and the collector force ``Fc / Fpx × v × Lc``, with the
  level force of 12.10.2.1 (SDC C to F) ``Fc = max(Ω0 Fx, Ω0 Fpx, Fpx,min)``,
  not more than ``Fpx,max``.
- The deck (:mod:`core.design.deck_diaphragm`): the connection strength
  ``min(Sne, Sni, Snc)`` and plate buckling ``Snb``, each with its seismic φ or
  Ω (DDM4 Table 2.4), against ``v``; and the stiffness ``G'``.

No Qt.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.design import deck_diaphragm as dd
from opensees_studio.core.design.diaphragm_model import DeckDiaphragm, DiaphragmSettings
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.mass_source import effective_nodal_masses
from opensees_studio.core.number_format import format_number
from opensees_studio.core.storey_checks import storey_weights
from opensees_studio.core.storeys import storey_levels
from opensees_studio.core.units import UnitSystem, force_scale, gravity, length_scale, stress_scale
from opensees_studio.services.results import StaticResults
from opensees_studio.services.storey_checks import _static_by_name, find_elf

_KIP_IN = UnitSystem.US_IN_KIP
_WELDS = {"weld_5/8": 0.625, "weld_3/4": 0.75}
_GOVERNS = {
    "interior": "interior panel (S310 D1-1)",
    "edge": "edge panel (S310 D1-3)",
    "corner": "corner fastener (S310 D1-2)",
    "buckling": "plate buckling (DDM4 2.3-2)",
}


@dataclass
class DiaphragmRow:
    """One diaphragm of the report (project units, except the deck in kip/ft)."""

    index: int
    name: str
    storey: str = ""
    direction: str = "X"
    case: str = ""
    force: float = 0.0
    """Storey force Fx of the ELF case."""
    weight: float = 0.0
    fpx: float = 0.0
    fpx_formula: float = 0.0
    fpx_min: float = 0.0
    fpx_max: float = 0.0
    shear: float = 0.0
    """End shear Fpx / 2."""
    unit_shear: float = 0.0
    """v = Fpx / (2 D), force per length."""
    chord: float = 0.0
    collector: float = 0.0
    """Force at the end of the collector: ``Fcollector / Fpx × v × Lc``."""
    collector_level: float = 0.0
    """The level force of 12.10.2.1: max(Ω0 Fx, Ω0 Fpx, Fpx,min) ≤ Fpx,max."""
    omega0: float = 0.0
    # Deck, kip/ft and kip/in.
    v_deck: float = 0.0
    sne: float = 0.0
    sni: float = 0.0
    snc: float = 0.0
    snb: float = 0.0
    available: float = 0.0
    """Least of the available connection and buckling strengths, kip/ft."""
    governs: str = ""
    g_prime: float = 0.0
    pnf: float = 0.0
    pns: float = 0.0
    notes: list[str] = field(default_factory=list)

    @property
    def ratio(self) -> float:
        return self.v_deck / self.available if self.available > 0.0 else 0.0

    @property
    def status(self) -> str:
        if self.available <= 0.0 or self.fpx <= 0.0:
            return "-"
        return "OK" if self.ratio <= 1.0 + 1e-9 else "NG"


@dataclass
class DiaphragmReport:
    rows: list[DiaphragmRow] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    method: str = "LRFD"

    @property
    def failing(self) -> list[DiaphragmRow]:
        return [r for r in self.rows if r.status == "NG"]

    def summary(self) -> str:
        if not self.rows:
            return "No deck diaphragms."
        worst = max(self.rows, key=lambda r: r.ratio)
        return (
            f"{len(self.rows)} deck diaphragm(s) checked, {len(self.failing)} not satisfied; "
            f"largest deck shear ratio {format_number(worst.ratio)} ({worst.name})."
        )


def _last(values: np.ndarray) -> np.ndarray:
    last: np.ndarray = np.atleast_2d(np.asarray(values, dtype=float))[-1]
    return last


def _storey_forces(
    project: Any, result: StaticResults | None, d: int, ids: list[int]
) -> list[float] | None:
    if result is None or not result.storey_shear:
        return None
    shears = [
        abs(float(_last(result.storey_shear[i])[d])) if i in result.storey_shear else 0.0
        for i in ids
    ]
    del project
    return [shears[k] - (shears[k + 1] if k + 1 < len(shears) else 0.0) for k in range(len(shears))]


def _support_strength(diaphragm: DeckDiaphragm, t: float, fu: float) -> tuple[float, str, float]:
    """``(Pnf kips, fastener kind for the factors, support flexibility in/kip)``."""
    if diaphragm.support in _WELDS:
        return dd.arc_spot_weld(_WELDS[diaphragm.support], t, fu), "weld", dd.flexibility("weld", t)
    d = dd.SCREW_DIAMETER[diaphragm.support.removeprefix("screw_")]
    # Into a support at least 2.5 times as thick: bearing on the deck.
    return dd.screw_bearing(d, t, fu, 2.5 * t, fu), "screw", dd.flexibility("screw", t)


def _sidelap_strength(diaphragm: DeckDiaphragm, t: float, fu: float) -> tuple[float, float]:
    """``(Pns kips, sidelap flexibility in/kip)``; no connector: 0 and a large flexibility."""
    kind = diaphragm.sidelap
    if kind == "weld_5/8":
        return dd.sidelap_weld(0.625, t, fu), dd.flexibility("sidelap_weld", t)
    if kind == "button_punch":
        return 240.0 * t**2, dd.flexibility("button_punch", t)
    if kind == "none":
        return 0.0, 1e9
    d = dd.SCREW_DIAMETER[kind.removeprefix("screw_")]
    return dd.screw_bearing(d, t, fu, t, fu), dd.flexibility("sidelap_screw", t)


def _deck(row: DiaphragmRow, diaphragm: DeckDiaphragm, method: str, ksi: float) -> None:
    """Fill the deck strength of ``row`` (US units of the SDI manual)."""
    profile = dd.PROFILES[diaphragm.profile]
    t = profile.thickness[diaphragm.gauge]
    fu = (diaphragm.fu / ksi) if diaphragm.fu else 45.0
    lv = diaphragm.deck_span  # feet: the caller converts it
    pnf, kind, sf = _support_strength(diaphragm, t, fu)
    pns, ss = _sidelap_strength(diaphragm, t, fu)
    edge = (
        diaphragm.sidelaps_per_span if diaphragm.edge_per_span is None else diaphragm.edge_per_span
    )
    spans = diaphragm.spans
    end, inner = dd.PATTERNS[diaphragm.end_pattern], dd.PATTERNS[diaphragm.interior_pattern]
    conn = dd.connection_strength(
        length=spans * lv,
        lv=lv,
        h=profile.depth,
        t=t,
        end=end,
        interior=inner,
        n_interior=spans - 1,
        n_sidelap=spans * diaphragm.sidelaps_per_span,
        n_edge=spans * edge,
        pnf=pnf,
        pns=pns,
        pnfs=pns if pns > 0.0 else pnf,
    )
    snb = dd.buckling_strength(
        lv, profile.inertia[diaphragm.gauge], t, profile.pitch, profile.developed
    )
    omega, phi = dd.FACTORS[("seismic", kind)]
    omega_b, phi_b = dd.BUCKLING_FACTORS
    a_conn = dd.available(conn.nominal, omega, phi, method)
    a_buck = dd.available(snb, omega_b, phi_b, method)
    row.sne, row.sni, row.snc, row.snb = conn.edge, conn.interior, conn.corner, snb
    row.available = min(a_conn, a_buck)
    row.governs = _GOVERNS[conn.governing] if a_conn <= a_buck else _GOVERNS["buckling"]
    row.pnf, row.pns = pnf, pns
    warping = profile.warping[diaphragm.gauge][dd.VALLEYS[diaphragm.end_pattern]]
    row.g_prime = dd.stiffness(
        t=t,
        d=profile.pitch,
        s=profile.developed,
        pitch_width=profile.width,
        length=spans * lv,
        end=end,
        interior=inner,
        n_interior=spans - 1,
        n_sidelap=spans * diaphragm.sidelaps_per_span,
        sf=sf,
        ss=ss,
        warping=warping,
        spans=spans,
    )[0]


def diaphragm_check(
    project: Any, results: Mapping[int, Any], settings: DesignSettings | None = None
) -> DiaphragmReport:
    """ASCE 7 12.10 and the SDI deck check of every diaphragm of ``settings.diaphragms``."""
    settings = settings or getattr(project, "design", None) or DesignSettings()
    report = DiaphragmReport(method=settings.method)
    ds: DiaphragmSettings | None = settings.diaphragms
    if ds is None or not ds.diaphragms:
        return report
    units = project.meta.units
    levels = storey_levels(project)
    ids = [int(level.storey.id) for level in levels]
    names = {int(level.storey.id): level.storey.name for level in levels}
    weights = storey_weights(project, levels, effective_nodal_masses(project), gravity(units))
    static = _static_by_name(project, results)
    sds = settings.sds or 1.0
    omega0 = settings.omega0() or 0.0
    if settings.sds is None:
        report.notes.append("SDS not given in the design settings: 1.0 used.")
    to_kip = force_scale(units, _KIP_IN)
    to_ft = length_scale(units, UnitSystem.US_FT_KIP)
    ksi = stress_scale(_KIP_IN, units)
    per_direction: dict[str, tuple[str, list[tuple[float, float, float, float]], list[float]]] = {}
    for axis in ("X", "Y"):
        d = 0 if axis == "X" else 1
        wanted = ds.case_x if axis == "X" else ds.case_y
        name, centred, twins = find_elf(static, axis, wanted)
        forces = _storey_forces(project, centred or (twins[0] if twins else None), d, ids)
        if forces is None:
            continue
        w = [float(v) for v in weights[:, d]]
        per_direction[axis] = (name, dd.fpx(forces, w, sds, ds.ie), forces)
    for index, diaphragm in enumerate(ds.diaphragms):
        row = DiaphragmRow(
            index=index,
            name=diaphragm.name
            or f"{names.get(diaphragm.storey_id, diaphragm.storey_id)} {diaphragm.direction}",
            storey=str(names.get(diaphragm.storey_id, diaphragm.storey_id)),
            direction=diaphragm.direction,
            omega0=omega0,
        )
        report.rows.append(row)
        found = per_direction.get(diaphragm.direction)
        if diaphragm.storey_id not in ids:
            row.notes.append("The storey is not in the model.")
            continue
        if found is None:
            row.notes.append(f"No ELF case along {diaphragm.direction} with results: run it first.")
            continue
        k = ids.index(diaphragm.storey_id)
        row.case = found[0]
        row.fpx, row.fpx_formula, row.fpx_min, row.fpx_max = found[1][k]
        row.force, row.weight = (
            found[2][k],
            float(weights[k, 0 if diaphragm.direction == "X" else 1]),
        )
        row.shear = row.fpx / 2.0
        row.unit_shear = row.shear / diaphragm.depth
        row.chord = row.fpx * diaphragm.span / (8.0 * diaphragm.depth)
        row.collector_level = dd.collector_force(
            row.force, row.fpx_formula, row.fpx_min, row.fpx_max, omega0
        )
        row.collector = row.collector_level / row.fpx * row.unit_shear * diaphragm.collector
        if diaphragm.collector > 0.0 and omega0 <= 0.0:
            row.notes.append(
                "No seismic system in the design settings: Ω0 of the collector unknown."
            )
        lv_ft = diaphragm.deck_span * to_ft
        _deck(row, diaphragm.model_copy(update={"deck_span": lv_ft}), settings.method, ksi)
        row.v_deck = row.unit_shear * to_kip / to_ft
    return report


__all__ = ["DiaphragmReport", "DiaphragmRow", "diaphragm_check"]
