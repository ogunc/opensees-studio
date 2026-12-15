"""Design → Moment Connections: the project's AISC 358-22 end plates and WUF-W connections.

For each entry of ``Project.moment_connections`` :func:`moment_connection_results`
reads the beam and column shapes (AISC I-shapes, the member overrides of the
steel check), the beam's steel (Fy, Fu and Ry of Design → Steel Frame Check),
and the gravity shear of the static cases named ``DEAD``, ``LIVE`` and
``SNOW`` (1.2D + 0.5L + 0.2S, as the SMF joint check), and runs
:func:`core.design.end_plate.check_end_plate` or
:func:`core.design.wuf_w.check_wuf_w`:

    Mpr = Cpr Ry Fy Zb                                  (2.4-1, Cpr 2.4-2 or 1.4)
    Vh  = 2 Mpr / Lh + Vgravity                         (2.4-3)
    Mf  = Mpr + Vh Sh                                   (2.4-4)

``Lh`` is the beam's length less half the depth of the column at each end and
``2 Sh``. The required shear of the connection ``Vu`` is taken as ``Vh``. The
column's ``kdes`` is not in the shape table: it is taken as ``tf + 1.2 tw``
(within 3 % of the tabulated value for W14 to W36). No Qt.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.aisc import SOURCE_UNITS, get_shape
from opensees_studio.core.analysis import StaticCase
from opensees_studio.core.design import end_plate as ep
from opensees_studio.core.design.aisc360 import IShape, Steel
from opensees_studio.core.design.moment_connections import (
    BOLT_STRESSES,
    EndPlateConnection,
    WufWConnection,
)
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.wuf_w import CPR, WufWPlate, check_wuf_w
from opensees_studio.core.labels import element_label
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import length_scale, stress_scale
from opensees_studio.services.member_steel import member_ry, member_steel
from opensees_studio.services.results import StaticResults
from opensees_studio.services.smf_hinges import (
    gravity_alternative,
    gravity_shear_at_hinge,
    hinge_shear,
)
from opensees_studio.services.steel_design import shape_in_units, static_field


@dataclass
class MomentConnectionResult:
    """One connection, its forces and its checks."""

    connection_id: int
    label: str
    kind: str
    beam: str
    column: str
    mpr: float = 0.0
    sh: float = 0.0
    vh: float = 0.0
    mf: float = 0.0
    checks: list[ep.Check] = field(default_factory=list)
    limits: list[ep.Check] = field(default_factory=list)
    continuity_plates_required: bool = False
    fsu: float = 0.0
    notes: list[str] = field(default_factory=list)

    @property
    def ratio(self) -> float:
        return max((c.ratio for c in [*self.checks, *self.limits]), default=0.0)

    @property
    def status(self) -> str:
        if not self.checks:
            return "Not checked"
        return "OK" if self.ratio <= 1.0 else "NG"


def connection_label(connection: EndPlateConnection | WufWConnection) -> str:
    prefix = "EP" if isinstance(connection, EndPlateConnection) else "WUF"
    return connection.name or f"{prefix}{connection.id}"


def _member(shape: IShape, fy: float, fu: float) -> ep.Member:
    return ep.Member(
        d=shape.d,
        bf=shape.bf,
        tf=shape.tf,
        tw=shape.tw,
        fy=fy,
        fu=fu,
        zx=shape.Zx,
        k=shape.tf + 1.2 * shape.tw,
    )


def _table_weight(name: str) -> float | None:
    """The AISC table weight in lb/ft; None for a shape that is not in the table."""
    try:
        weight = get_shape(name).weight
    except KeyError:
        return None
    return float(weight) if weight is not None else None


def _nominal_depth(name: str) -> float | None:
    """The 36 of ``W36X150``; None for a name that is not an AISC W, M, S or HP."""
    try:
        shape = get_shape(name)
    except KeyError:
        return None
    digits = shape.name[len(shape.family) :].split("X", 1)[0]
    try:
        return float(digits)
    except ValueError:
        return None


class _Frame:
    """What the checks read of the project, built once."""

    def __init__(self, project: Any, results: Mapping[int, Any]) -> None:
        self.project = project
        self.units = project.meta.units
        self.settings = project.design if project.design is not None else DesignSettings()
        self.sections = {s.id: s for s in project.sections}
        self.elements = {e.id: e for e in project.elements}
        self.coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
        self.inch = length_scale(SOURCE_UNITS, self.units)
        self.ksi = stress_scale(SOURCE_UNITS, self.units)
        self.e = 29000.0 * self.ksi
        self.fields = {
            case.id: static_field(project, results[case.id])
            for case in project.analyses
            if isinstance(case, StaticCase) and isinstance(results.get(case.id), StaticResults)
        }
        self.gravity = gravity_alternative(project, self.fields)

    def name(self, element: Any) -> str:
        member = self.settings.member(element.id)
        section = self.sections.get(getattr(element, "section_id", -1))
        return member.shape or (getattr(section, "name", "") or "")

    def shape(self, element: Any) -> IShape | None:
        try:
            found = shape_in_units(self.name(element), self.units, self.settings.built_up_by_name())
        except (KeyError, ValueError):
            return None
        return found if isinstance(found, IShape) else None

    def length(self, element: Any) -> float:
        i, j = element.nodes[:2]
        return float(np.linalg.norm(self.coords[j] - self.coords[i]))

    def is_vertical(self, element: Any) -> bool:
        i, j = element.nodes[:2]
        axis = self.coords[j] - self.coords[i]
        norm = float(np.linalg.norm(axis))
        return norm > 0.0 and abs(axis[2]) / norm > 0.8

    def column_depth(self, node_id: int) -> float:
        depths = [
            shape.d
            for element in self.project.elements
            if node_id in getattr(element, "nodes", ())
            and len(element.nodes) == 2
            and self.is_vertical(element)
            for shape in [self.shape(element)]
            if shape is not None
        ]
        return max(depths, default=0.0)

    def column_top(self, column: Any, node_id: int) -> bool:
        """True when no column continues above the joint."""
        other = column.nodes[1] if column.nodes[0] == node_id else column.nodes[0]
        if self.coords[other][2] > self.coords[node_id][2]:
            return False
        return not any(
            element is not column
            and node_id in getattr(element, "nodes", ())
            and len(element.nodes) == 2
            and self.is_vertical(element)
            and max(self.coords[n][2] for n in element.nodes) > self.coords[node_id][2] + 1e-9
            for element in self.project.elements
        )


def _check_one(
    frame: _Frame, connection: EndPlateConnection | WufWConnection
) -> MomentConnectionResult:
    kind = connection.kind if isinstance(connection, EndPlateConnection) else "WUF-W"
    beam = frame.elements.get(connection.beam_element_id)
    column = frame.elements.get(connection.column_element_id)
    result = MomentConnectionResult(
        connection.id,
        connection_label(connection),
        kind,
        element_label(beam) if beam is not None else str(connection.beam_element_id),
        element_label(column) if column is not None else str(connection.column_element_id),
    )
    if beam is None or column is None:
        result.notes.append("The beam or the column element no longer exists.")
        return result
    joint = set(beam.nodes) & set(column.nodes)
    if not joint:
        result.notes.append("The beam and the column do not share a joint.")
        return result
    node_id = int(next(iter(joint)))
    beam_shape, column_shape = frame.shape(beam), frame.shape(column)
    if beam_shape is None or column_shape is None:
        result.notes.append("Beam and column must both be AISC I-shapes (W, M, S, HP or built-up).")
        return result
    member = frame.settings.member(beam.id)
    fy, fu, _ = member_steel(frame.settings, "W", member, frame.units)
    ry = member_ry(frame.settings, "W", member)
    column_fy, column_fu, _ = member_steel(
        frame.settings, "W", frame.settings.member(column.id), frame.units
    )
    beam_m = _member(beam_shape, fy, fu)
    column_m = _member(column_shape, column_fy, column_fu)
    if isinstance(connection, EndPlateConnection):
        plate = _plate(frame, connection)
        result.sh = ep.hinge_offset(plate, beam_m)
        result.mpr = ep.probable_moment(ry, fy, fu, beam_shape.Zx)
    else:
        result.sh = 0.0
        result.mpr = CPR * ry * fy * beam_shape.Zx
    length = frame.length(beam)
    far = beam.nodes[1] if beam.nodes[0] == node_id else beam.nodes[0]
    dc_near, dc_far = column_shape.d, frame.column_depth(int(far))
    near = gravity_shear_at_hinge(
        frame.fields, frame.gravity, beam, node_id, length=length, dc_near=dc_near, sh=result.sh
    )
    far_shear = gravity_shear_at_hinge(
        frame.fields, frame.gravity, beam, int(far), length=length, dc_near=dc_far, sh=result.sh
    )
    result.vh = hinge_shear(
        result.mpr,
        length=length,
        dc_near=dc_near,
        dc_far=dc_far,
        sh=result.sh,
        gravity_near=near,
        gravity_far=far_shear,
    )
    if not frame.gravity:
        result.notes.append(
            "No static case named DEAD, LIVE or SNOW has results: Vgravity is taken as zero."
        )
    top = frame.column_top(column, node_id)
    if isinstance(connection, EndPlateConnection):
        outcome = ep.check_end_plate(
            plate,
            beam_m,
            column_m,
            mpr=result.mpr,
            vh=result.vh,
            vu=result.vh,
            e=frame.e,
            inch=frame.inch,
            column_top=top,
            near_column_end=top,
        )
        result.mf = outcome.mf
        result.checks, result.limits = outcome.checks, outcome.limits
        result.continuity_plates_required = outcome.continuity_plates_required
        result.fsu = outcome.fsu
        result.notes += outcome.notes
    else:
        steel = Steel(Fy=fy, E=frame.e, G=frame.e / 2.6, Fu=fu)
        shear = beam_shape.shear_major(steel, "LRFD", length=length).available
        wuf_plate = WufWPlate(
            tp=connection.plate_thickness or beam_shape.tw,
            hp=connection.plate_height or 0.0,
            fyp=connection.plate_fy or 50.0 * frame.ksi,
            weld_leg=(connection.weld_leg or 0.0) if connection.plate_height else 0.0,
            fexx=connection.fexx or 70.0 * frame.ksi,
        )
        clear = max(length - 0.5 * (dc_near + dc_far), 0.0)
        outcome_w = check_wuf_w(
            beam_m,
            column_m,
            ry=ry,
            vu=result.vh,
            shear_strength=shear,
            clear_span=clear,
            beam_weight_plf=_table_weight(frame.name(beam)),
            plate=wuf_plate,
            e=frame.e,
            inch=frame.inch,
            system=_system(frame.settings),
            beam_nominal_depth=_nominal_depth(frame.name(beam)),
            column_nominal_depth=_nominal_depth(frame.name(column)),
            column_top=top,
            near_column_end=top,
        )
        result.mf = outcome_w.mf
        result.checks, result.limits = outcome_w.checks, outcome_w.limits
        result.continuity_plates_required = outcome_w.continuity_plates_required
        result.fsu = outcome_w.fsu
        result.notes += outcome_w.notes
    if isinstance(connection, EndPlateConnection):
        clear = max(length - 0.5 * (dc_near + dc_far), 0.0)
        minimum = 7.0 if _system(frame.settings) == "SMF" else 5.0
        result.limits.append(
            ep.Check(
                f"Clear span / depth ≥ {minimum:g}",
                "AISC 358-22 6.3.1 (5)",
                minimum,
                clear / beam_shape.d if beam_shape.d > 0 else 0.0,
            )
        )
    return result


def _system(settings: DesignSettings) -> str:
    return "IMF" if settings.seismic_system == "IMF" else "SMF"


def _plate(frame: _Frame, connection: EndPlateConnection) -> ep.EndPlate:
    ksi = frame.ksi
    fnt, fnv_n, fnv_x = BOLT_STRESSES[connection.bolt_group]
    fyp = connection.fyp or 50.0 * ksi
    return ep.EndPlate(
        kind=connection.kind,
        bp=connection.bp,
        tp=connection.tp,
        g=connection.g,
        pfi=connection.pfi,
        pfo=connection.pfo,
        de=connection.de,
        fyp=fyp,
        fup=connection.fup or 65.0 * ksi,
        db=connection.db,
        fnt=fnt * ksi,
        fnv=(fnv_x if connection.threads_excluded else fnv_n) * ksi,
        pb=connection.pb or 0.0,
        ts=connection.ts or 0.0,
        fys=connection.fys or fyp,
        tcp=connection.tcp or 0.0,
        weld=connection.weld_leg or 0.0,
    )


def moment_connection_results(
    project: Any, results: Mapping[int, Any]
) -> list[MomentConnectionResult]:
    """Every moment connection of the project, checked."""
    if not project.moment_connections:
        return []
    frame = _Frame(project, results)
    return [_check_one(frame, connection) for connection in project.moment_connections]


SUMMARY_HEADERS = [
    "Connection",
    "Type",
    "Beam",
    "Column",
    "Mpr",
    "Sh",
    "Vh",
    "Mf",
    "Ratio",
    "Status",
]
DETAIL_HEADERS = ["Check", "Demand", "Capacity", "Ratio", "Clause"]


def summary_rows(results: list[MomentConnectionResult]) -> list[list[int | float | str]]:
    return [
        [
            r.label,
            r.kind,
            r.beam,
            r.column,
            format_number(r.mpr),
            format_number(r.sh),
            format_number(r.vh),
            format_number(r.mf),
            format_number(r.ratio) if r.checks else "",
            r.status,
        ]
        for r in results
    ]


def detail_rows(result: MomentConnectionResult) -> list[list[int | float | str]]:
    return [
        [
            c.name,
            format_number(c.demand),
            format_number(c.capacity),
            format_number(c.ratio) if math.isfinite(c.ratio) else "∞",
            c.clause,
        ]
        for c in [*result.checks, *result.limits]
    ]


__all__ = [
    "DETAIL_HEADERS",
    "SUMMARY_HEADERS",
    "MomentConnectionResult",
    "connection_label",
    "detail_rows",
    "moment_connection_results",
    "summary_rows",
]


#: The report's Spanish (``report_i18n`` reads this table too).
SPANISH_MOMENT_CONNECTIONS: dict[str, str] = {
    "Moment connections — AISC 358-22 end plates and WUF-W": (
        "Conexiones a momento — placas extremas y WUF-W de AISC 358-22"
    ),
    "Connection": "Conexión",
    "Type": "Tipo",
    "Check": "Verificación",
    "Demand": "Demanda",
    "Capacity": "Capacidad",
    "Clause": "Cláusula",
    "Not checked": "No verificada",
    "Continuity plates required, Fsu": "Placas de continuidad requeridas, Fsu",
    "Bolt diameter db,req ≤ db": "Diámetro de perno db,req ≤ db",
    "End plate tp,req ≤ tp": "Placa extrema tp,req ≤ tp",
    "Extension shear yielding Ffu/2": "Fluencia por corte de la extensión Ffu/2",
    "Extension shear rupture Ffu/2": "Rotura por corte de la extensión Ffu/2",
    "Stiffener ts,req ≤ ts": "Rigidizador ts,req ≤ ts",
    "Stiffener hst/ts": "Rigidizador hst/ts",
    "Compression bolts shear Vu": "Corte en pernos de compresión Vu",
    "Bearing/tearout, end plate": "Aplastamiento/desgarro, placa extrema",
    "Bearing/tearout, column flange": "Aplastamiento/desgarro, ala de la columna",
    "Column flange tcf,req ≤ tcf": "Ala de la columna tcf,req ≤ tcf",
    "Column flange tcf,req (stiffened) ≤ tcf": "Ala de la columna tcf,req (rigidizada) ≤ tcf",
    "Column web local yielding Ffu": "Fluencia local del alma de la columna Ffu",
    "Column web crippling Ffu": "Aplastamiento del alma de la columna Ffu",
    "Column flange local bending Ffu": "Flexión local del ala de la columna Ffu",
    "Beam shear Vu": "Corte en la viga Vu",
    "Single plate tw ≤ tp": "Placa simple tw ≤ tp",
    "Single plate weld 0.6 Ry Fyp hp tp": "Soldadura de la placa simple 0,6 Ry Fyp hp tp",
    "Gage g ≤ bbf": "Gramil g ≤ bbf",
    "End plate width bbf ≤ bp": "Ancho de la placa extrema bbf ≤ bp",
    "Beam W36 maximum": "Viga W36 como máximo",
    "Column W36 maximum": "Columna W36 como máximo",
    "Beam weight ≤ 150 lb/ft": "Peso de la viga ≤ 150 lb/ft",
    "Beam flange tbf ≤ 1 in.": "Ala de la viga tbf ≤ 1 in.",
    "Clear span / depth ≥ 7": "Luz libre / altura ≥ 7",
    "Clear span / depth ≥ 5": "Luz libre / altura ≥ 5",
}


def moment_connections_section(project: Any, results: Mapping[int, Any], table: Any) -> str:
    """The report's chapter: the summary and every check of each connection."""
    checked = moment_connection_results(project, results)
    if not checked:
        return ""
    out = [
        "<h2>Moment connections — AISC 358-22 end plates and WUF-W</h2>",
        table(SUMMARY_HEADERS, summary_rows(checked)),
    ]
    for result in checked:
        out.append(f"<h3>{result.label}</h3>")
        rows = detail_rows(result)
        if result.continuity_plates_required and result.fsu > 0.0:
            rows.append(["Continuity plates required, Fsu", format_number(result.fsu), "", "", ""])
        if rows:
            out.append(table(DETAIL_HEADERS, rows))
        out += [f"<p class='note'>{note}</p>" for note in result.notes]
    return "".join(out)
