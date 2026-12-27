"""Flange-plated moment connections, bolted or welded to the beam (AISC 360-22 Ch. J).

The beam's moment goes to the column flange as a couple in two plates and its shear through
a single web plate; the plates take the whole moment, so the web plate is checked without
eccentricity (AISC Design Examples v16, II.B-1 and II.B-2):

    Puf = |M| / dm + |N| / 2

``dm`` is the beam depth ``d`` for the bolts or welds on the beam flange, and ``d`` plus the
mean plate thickness for the plates and the column. Loads reverse, so each plate is checked
in tension and in compression. The column is checked for J10.1, J10.2, J10.3, J10.5 (when a
beam frames in from the other side) and the panel zone, J10.6. No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from opensees_studio.core.design import chapter_j
from opensees_studio.core.design.aisc360 import IShape, Method
from opensees_studio.core.design.joint_parts import (
    Bolt,
    Check,
    Limit,
    Ply,
    available,
    bolt_group,
    bolted_block_shear,
    fillet,
    flange_force,
    minimum_fillet,
    plate_compression,
)
from opensees_studio.core.design.steel_joint_model import FlangePlateJoint

#: Fabrication tolerance on the beam's length and slack before a weld starts, in inches.
UNDERRUN = 0.25
WELD_START = 0.5


@dataclass(frozen=True)
class SteelMember:
    """A rolled or welded I-shape and its steel."""

    shape: IShape
    fy: float
    fu: float

    @property
    def k(self) -> float:
        """``kdes``, which the shape table does not have: ``tf + 1.2 tw``."""
        return self.shape.tf + 1.2 * self.shape.tw


@dataclass(frozen=True)
class FlangePlateForces:
    """The forces of one load set at the joint; signs do not matter."""

    m: float
    v: float
    n: float = 0.0
    m_joint: float | None = None
    """The moment the beams of both sides leave in the column (None: this beam's alone)."""
    n_column: float = 0.0


@dataclass(frozen=True)
class ColumnSite:
    """Where the beam meets the column."""

    end_distance: float
    """From the nearest flange plate to the column's end (a large number: it goes on)."""
    opposite: bool = False
    """Another beam frames into the opposite flange."""


def flange_plate_checks(
    joint: FlangePlateJoint,
    beam: SteelMember,
    column: SteelMember,
    forces: FlangePlateForces,
    site: ColumnSite,
    *,
    plate_steel: tuple[float, float],
    fnv: float,
    e: float,
    inch: float,
    method: Method = "LRFD",
) -> list[Check]:
    """Every limit state of the connection under one load set."""
    b, c = beam.shape, column.shape
    fyp, fup = plate_steel
    bolt = Bolt(joint.bolt_diameter, fnv, inch)
    arm = b.d + (joint.top_thickness + joint.bottom_thickness) / 2.0
    p_beam = flange_force(forces.m, forces.n, b.d)
    p_plate = flange_force(forces.m, forces.n, arm)
    out: list[Check] = []

    def add(name: str, clause: str, demand: float, nominal: float, phi: float) -> None:
        out.append(Check(name, clause, demand, available(nominal, phi, method)))

    plates = (
        ("Top plate", joint.top_width, joint.top_thickness, joint.top_weld_length),
        ("Bottom plate", joint.bottom_width, joint.bottom_thickness, joint.bottom_weld_length),
    )
    if joint.attachment == "bolted":
        _beam_flange_rupture(add, beam, bolt, forces.m)
    for name, width, thickness, weld in plates:
        area = width * thickness
        add(f"{name}: tension yielding", "J4-1", p_plate, fyp * area, 0.90)
        if joint.attachment == "bolted":
            _bolted_plate(add, name, joint, bolt, beam, (fyp, fup), width, thickness, p_beam)
            net = (width - 2.0 * bolt.net_hole) * thickness
            add(f"{name}: tension rupture", "J4-2", p_plate, fup * net, 0.75)
            side = (width - joint.gage) / 2.0
            block = bolted_block_shear(
                bolt,
                fyp,
                fup,
                thickness=thickness,
                lines=2,
                rows=joint.bolt_rows,
                spacing=joint.bolt_spacing,
                gage=joint.gage,
                end=joint.edge,
                sides=(side, side),
            )
            add(f"{name}: block shear", "J4-5", p_plate, block, 0.75)
            free = max(joint.bolt_spacing, joint.first_bolt)
        else:
            _welded_plate(add, name, joint, beam, width, thickness, weld, p_beam, (fyp, fup))
            free = joint.setback + (UNDERRUN + WELD_START) * inch
        compression = plate_compression(fyp, e, area, thickness, 0.65 * free)
        add(f"{name}: compression", "J4.4", p_plate, compression, 0.90)
        if joint.column_weld_leg > 0.0:
            weld_strength = fillet(joint.fexx, joint.column_weld_leg, 2.0 * width, kds=1.5)
            add(f"{name}: weld to the column", "J2-4", p_plate, weld_strength, 0.75)
            least = minimum_fillet(min(thickness, c.tf), inch)
            out.append(Limit(f"{name}: minimum fillet", "Table J2.4", least, joint.column_weld_leg))
    out += _web_plate(joint, beam, column, forces.v, bolt, (fyp, fup), method)
    out += _column(joint, beam, column, forces, site, arm, p_plate, fyp, e, inch, method)
    return out


def _beam_flange_rupture(add, beam: SteelMember, bolt: Bolt, m: float) -> None:  # type: ignore[no-untyped-def]
    """F13.1: the holes in the tension flange of the beam."""
    b = beam.shape
    gross = b.bf * b.tf
    net = gross - 2.0 * bolt.net_hole * b.tf
    yt = 1.0 if beam.fy / beam.fu <= 0.8 else 1.1
    if beam.fu * net < yt * beam.fy * gross:
        add(
            "Beam: flange rupture at the bolt holes",
            "F13-1",
            abs(m),
            beam.fu * net / gross * b.Sx,
            0.90,
        )


def _bolted_plate(  # type: ignore[no-untyped-def]
    add,
    name: str,
    joint: FlangePlateJoint,
    bolt: Bolt,
    beam: SteelMember,
    plate_steel: tuple[float, float],
    width: float,
    thickness: float,
    demand: float,
) -> None:
    b = beam.shape
    beam_edge = joint.first_bolt - joint.setback - UNDERRUN * bolt.inch
    group = bolt_group(
        bolt,
        lines=2,
        rows=joint.bolt_rows,
        spacing=joint.bolt_spacing,
        plies=[Ply(thickness, plate_steel[1], joint.edge), Ply(b.tf, beam.fu, beam_edge)],
    )
    add(f"{name}: bolts, bearing and tearout", "J3.7, J3.11", demand, group, 0.75)
    side = (b.bf - joint.gage) / 2.0
    block = bolted_block_shear(
        bolt,
        beam.fy,
        beam.fu,
        thickness=b.tf,
        lines=2,
        rows=joint.bolt_rows,
        spacing=joint.bolt_spacing,
        gage=joint.gage,
        end=max(beam_edge, 0.0),
        sides=(side, side),
        inner=False,  # the web holds the block between the lines
    )
    add(f"{name}: block shear of the beam flange", "J4-5", demand, block, 0.75)


def _welded_plate(  # type: ignore[no-untyped-def]
    add,
    name: str,
    joint: FlangePlateJoint,
    beam: SteelMember,
    width: float,
    thickness: float,
    length: float,
    demand: float,
    plate_steel: tuple[float, float],
) -> None:
    """J2.4(b): two longitudinal fillets, and one across the end of a plate inside the flange."""
    b = beam.shape
    longitudinal = fillet(joint.fexx, joint.beam_weld_leg, 2.0 * length)
    transverse = fillet(joint.fexx, joint.beam_weld_leg, width) if width < b.bf else 0.0
    group = max(longitudinal + transverse, 0.85 * longitudinal + 1.5 * transverse)
    add(f"{name}: weld to the beam", "J2-6", demand, group, 0.75)
    # The base metal along the longitudinal welds: the thinner of the plate and the flange.
    base = min(thickness * plate_steel[1], b.tf * beam.fu)
    edge = 2.0 * length + (width if width < b.bf else 0.0)
    add(f"{name}: base metal at the weld", "J4-4", demand, 0.60 * base * edge, 0.75)


def _web_plate(
    joint: FlangePlateJoint,
    beam: SteelMember,
    column: SteelMember,
    v: float,
    bolt: Bolt,
    plate_steel: tuple[float, float],
    method: Method,
) -> list[Check]:
    fyp, fup = plate_steel
    v = abs(v)
    n, t = joint.web_bolts, joint.web_thickness
    length = (n - 1) * joint.web_spacing + 2.0 * joint.web_edge_vertical
    group = bolt_group(
        bolt,
        lines=1,
        rows=n,
        spacing=joint.web_spacing,
        plies=[Ply(t, fup, joint.web_edge_vertical), Ply(beam.shape.tw, beam.fu)],
    )
    block = bolted_block_shear(
        bolt,
        fyp,
        fup,
        thickness=t,
        lines=1,
        rows=n,
        spacing=joint.web_spacing,
        gage=0.0,
        end=joint.web_edge_vertical,
        sides=(joint.web_edge_horizontal,),
    )
    rupture = 0.60 * fup * max(length - n * bolt.net_hole, 0.0) * t
    clear = beam.shape.d - 2.0 * beam.shape.tf
    return [
        Check(
            "Web plate: bolts, bearing and tearout",
            "J3.7, J3.11",
            v,
            available(group, 0.75, method),
        ),
        Check(
            "Web plate: shear yielding", "J4-3", v, available(0.60 * fyp * length * t, 1.0, method)
        ),
        Check("Web plate: shear rupture", "J4-4", v, available(rupture, 0.75, method)),
        Check("Web plate: block shear", "J4-5", v, available(block, 0.75, method)),
        Check(
            "Web plate: weld to the column",
            "J2-4",
            v,
            available(fillet(joint.fexx, joint.web_weld_leg, 2.0 * length), 0.75, method),
        ),
        Check(
            "Column flange: shear rupture at the web plate weld",
            "J4-4",
            v,
            available(0.60 * column.fu * 2.0 * length * column.shape.tf, 0.75, method),
        ),
        Limit("Web plate: fits between the beam flanges", "", length, clear),
    ]


def _column(
    joint: FlangePlateJoint,
    beam: SteelMember,
    column: SteelMember,
    forces: FlangePlateForces,
    site: ColumnSite,
    arm: float,
    p: float,
    fyp: float,
    e: float,
    inch: float,
    method: Method,
) -> list[Check]:
    c = column.shape
    widest = max(joint.top_width, joint.bottom_width)
    thinnest = min(joint.top_thickness, joint.bottom_thickness)
    end = max(site.end_distance, 1e-9 * c.d)
    out: list[Check] = []
    # J10.8: stiffeners add their own yielding to the strength of the bare column.
    stiffener = 0.0
    tcp = joint.continuity_thickness
    if tcp > 0.0:
        each = min(widest, c.bf) / 2.0 - c.tw / 2.0
        effective = max(each - 0.75 * inch, 0.0)
        stiffener = available(fyp * 2.0 * effective * tcp, 0.90, method)
        thickest = max(joint.top_thickness, joint.bottom_thickness)
        out += [
            Limit("Continuity plates: thickness", "J10.8", thickest / 2.0, tcp),
            Limit("Continuity plates: b/t ≤ 16", "J10.8", each / tcp, 16.0),
        ]
    bending = chapter_j.flange_local_bending(
        fyf=column.fy, tf=c.tf, bf=c.bf, lb=widest, distance_to_end=end, method=method
    )
    if bending.available > 0.0:
        out.append(Check("Column: flange local bending", "J10-1", p, bending.available + stiffener))
    yielding = chapter_j.web_local_yielding(
        fyw=column.fy,
        tw=c.tw,
        k=column.k,
        lb=thinnest,
        d=c.d,
        distance_to_end=end,
        method=method,
    )
    out.append(Check("Column: web local yielding", "J10-2", p, yielding.available + stiffener))
    crippling = chapter_j.web_local_crippling(
        fyw=column.fy,
        e=e,
        tw=c.tw,
        tf=c.tf,
        d=c.d,
        lb=thinnest,
        distance_to_end=end,
        method=method,
    )
    out.append(Check("Column: web local crippling", "J10-4", p, crippling.available + stiffener))
    if site.opposite:
        buckling = chapter_j.web_compression_buckling(
            e=e,
            fyw=column.fy,
            tw=c.tw,
            h=c.d - 2.0 * column.k,
            distance_to_end=end,
            d=c.d,
            method=method,
        )
        out.append(
            Check("Column: web compression buckling", "J10-8", p, buckling.available + stiffener)
        )
    # J10.6, without the reduction the storey shear gives; the frame's analysis does not
    # model the panel zone, so J10-9 and J10-10 apply.
    joint_moment = abs(forces.m if forces.m_joint is None else forces.m_joint)
    squash = column.fy * c.A * (1.0 if method == "LRFD" else 0.6)
    axial = abs(forces.n_column) / squash
    panel = 0.60 * column.fy * c.d * c.tw * (1.0 if axial <= 0.4 else max(1.4 - axial, 0.0))
    out.append(
        Check(
            "Column: panel zone shear",
            "J10-9" if axial <= 0.4 else "J10-10",
            joint_moment / arm,
            available(panel, 0.90, method),
        )
    )
    return out


def continuity_plates_needed(checks: list[Check]) -> bool:
    """True when a check that continuity plates would cure fails."""
    cured = ("J10-1", "J10-2", "J10-4", "J10-8")
    return any(math.isfinite(c.ratio) and c.ratio > 1.0 and c.clause in cured for c in checks)


__all__ = [
    "ColumnSite",
    "FlangePlateForces",
    "SteelMember",
    "continuity_plates_needed",
    "flange_plate_checks",
]
