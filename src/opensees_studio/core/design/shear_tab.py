"""Single-plate shear connections (shear tabs): AISC Manual Part 10, AISC 360 Chapter J.

A plate welded to the support (a column flange or web, or a girder web) and
bolted to the web of a simply connected beam, in the **conventional
configuration**: one vertical row of ``n`` bolts at spacing ``s``, the bolt line
``a`` from the weld, edge distances ``Lev`` (vertical) and ``Leh`` (horizontal).

Every limit state the Manual lists for it, each from :mod:`core.design.chapter_j`:

* **Bolt shear** (J3.7) on the most loaded bolt of the group under the end
  shear at an eccentricity ``a`` (elastic method,
  :func:`core.design.bolt_groups.eccentric_bolt_group`). The Manual allows a
  smaller eccentricity for the conventional configuration; taking the full
  ``a`` is conservative.
* **Bolt bearing and tearout** (J3.11, J3.10 of 360-16) on the plate and on the beam web, each
  bolt with its own clear distance: ``Lev - dh/2`` for the end bolts (on the
  beam web too, which is conservative) and ``s - dh`` for the others, against
  that bolt's resultant from the same elastic method as the bolt shear.
* **Plate shear yielding and rupture** (J4.3, J4.4) and **block shear** (J4.5)
  of the plate.
* **Weld** (J2.4): fillet welds on both sides of the plate, full plate length;
  and the Manual's detailing rule ``w >= 5/8 tp``, which makes the weld stronger
  than the plate so the plate yields first.
* **Ductility** of the conventional configuration: ``tp <= d / 2 + 1/16 in``
  for the plate, so the bolts do not fracture before the plate deforms
  (reported as a ratio).

Axial force in the beam (a collector or drag strut) is not checked here, nor
are the detailing limits and the beam web and support (the notes list them).
No Qt, no OpenSees.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from opensees_studio.core.design.bolt_groups import eccentric_bolt_group
from opensees_studio.core.design.chapter_j import (
    block_shear_strength,
    bolt_bearing_strength,
    bolt_shear_strength,
    fillet_weld_strength,
    plate_shear_rupture,
    plate_shear_yielding,
)
from opensees_studio.core.design.shear_tab_model import BOLT_GRADES, ShearTabDesign

__all__ = ["BOLT_GRADES", "ShearTabDesign", "ShearTabResult", "TabCheck", "check_shear_tab"]


@dataclass
class TabCheck:
    name: str
    ratio: float
    reference: str


@dataclass
class ShearTabResult:
    checks: list[TabCheck] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def governing(self) -> TabCheck | None:
        return max(self.checks, key=lambda c: c.ratio, default=None)


def check_shear_tab(
    tab: ShearTabDesign,
    *,
    vu: float,
    fnv: float,
    plate_fy: float,
    plate_fu: float,
    web_thickness: float,
    web_fu: float,
    hole_extra: float,
    inch: float,
    method: str = "LRFD",
) -> ShearTabResult:
    """Every limit state of the tab under the end shear ``vu`` (consistent units).

    ``hole_extra`` is the standard hole's oversize (1/16 in in the project's
    length unit, twice that from a 1 in bolt up, Table J3.3) and the 1/16 in
    of B4.3b added to a hole for the net area; ``inch`` is one inch in it, for
    the ductility rule.
    """
    out = ShearTabResult()
    vu = abs(vu)
    d = tab.bolt_diameter
    hole = d + (2.0 * hole_extra if d >= inch * (1.0 - 1e-9) else hole_extra)
    n = tab.bolts

    def ratio(available: float) -> float:
        return vu / available if available > 0.0 else float("inf")

    # Bolt shear, most loaded bolt of the group with the shear at the weld line.
    ys = [k * tab.spacing for k in range(n)]
    group = eccentric_bolt_group([(0.0, y) for y in ys], px=0.0, py=vu, ex=-tab.weld_to_bolts)
    one_bolt = bolt_shear_strength(fnv=fnv, diameter=d, count=1, method=method)  # type: ignore[arg-type]
    out.checks.append(
        TabCheck(
            "Bolt shear (most loaded bolt, e = a)",
            group.max_force / one_bolt.available if one_bolt.available > 0.0 else float("inf"),
            "J3-1, Manual Part 7 elastic method",
        )
    )
    # Bearing and tearout of each bolt under its own resultant: the end bolts
    # with the edge distance, the others with the clear spacing s - dh.
    for name, thickness, fu in (
        ("Bolt bearing on the plate", tab.tp, plate_fu),
        ("Bolt bearing on the beam web", web_thickness, web_fu),
    ):
        worst, equation = 0.0, ""
        for k, force in enumerate(group.forces):
            end_bolt = k in (0, n - 1)
            bearing = bolt_bearing_strength(
                fu=fu,
                thickness=thickness,
                diameter=d,
                count=1,
                edge_distance=tab.edge_vertical if end_bolt else tab.spacing - hole / 2.0,
                hole_diameter=hole,
                method=method,  # type: ignore[arg-type]
            )
            r = force / bearing.available if bearing.available > 0.0 else float("inf")
            if r >= worst:
                worst, equation = r, bearing.equation
        out.checks.append(TabCheck(name, worst, equation))

    length = tab.length
    agv = length * tab.tp
    anv = (length - n * (hole + hole_extra)) * tab.tp
    yielding = plate_shear_yielding(fy=plate_fy, agv=agv, method=method)  # type: ignore[arg-type]
    out.checks.append(TabCheck("Plate shear yielding", ratio(yielding.available), "J4.3"))
    if anv > 0.0:
        rupture = plate_shear_rupture(fu=plate_fu, anv=anv, method=method)  # type: ignore[arg-type]
        out.checks.append(TabCheck("Plate shear rupture", ratio(rupture.available), "J4.4"))
    else:
        out.checks.append(TabCheck("Plate shear rupture", float("inf"), "J4.4"))
        out.notes.append("The holes take the whole plate length: no net section left.")
    agv_block = (length - tab.edge_vertical) * tab.tp
    anv_block = agv_block - (n - 0.5) * (hole + hole_extra) * tab.tp
    ant_block = max(0.0, (tab.edge_horizontal - 0.5 * (hole + hole_extra)) * tab.tp)
    if anv_block > 0.0:
        block = block_shear_strength(
            fy=plate_fy,
            fu=plate_fu,
            agv=agv_block,
            anv=anv_block,
            ant=ant_block,
            method=method,  # type: ignore[arg-type]
        )
        out.checks.append(TabCheck("Plate block shear", ratio(block.available), "J4.5"))

    weld = fillet_weld_strength(
        fexx=tab.fexx,
        leg=tab.weld_leg,
        length=length,
        both_sides=True,
        method=method,  # type: ignore[arg-type]
    )
    out.checks.append(TabCheck("Fillet welds to the support", ratio(weld.available), "J2.4"))
    out.checks.append(
        TabCheck(
            "Weld detailing w >= 5/8 tp",
            0.625 * tab.tp / tab.weld_leg,
            "Manual Part 10 (plate yields first)",
        )
    )
    out.checks.append(
        TabCheck(
            "Ductility tp <= d/2 + 1/16 in",
            tab.tp / (d / 2.0 + inch / 16.0),
            "Manual Part 10, conventional configuration",
        )
    )
    out.notes.append(
        "Not checked: the minimum spacing and edge distances (AISC 360 J3.3, "
        "J3.4), Leh >= 2 d on the plate and the beam web (Manual Part 10), the "
        "beam web's shear and block shear at a cope, and the support's own strength."
    )
    if tab.weld_to_bolts > 3.5 * inch:
        out.notes.append(
            "a > 3 1/2 in: outside the conventional configuration (Manual Table 10-9); "
            "design it as an extended configuration."
        )
    return out
