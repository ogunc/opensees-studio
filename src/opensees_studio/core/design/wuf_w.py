"""AISC 358-22 Chapter 8: welded unreinforced flange-welded web (WUF-W) moment connections.

The beam yields at the face of the column (``Sh = 0``, 8.6 Step 2), with
``Cpr = 1.4`` (Step 1), so ``Mf = Mpr`` (Step 4). :func:`check_wuf_w` checks:

- the prequalification limits of 8.3: beam depth up to W36 (36 in.), weight up
  to 150 lb/ft, flange thickness up to 1 in., clear span-to-depth ratio at
  least 7 (SMF) or 5 (IMF), column depth up to W36;
- the single plate of 8.5 (1): at least as thick as the beam web, and its weld
  to the column flange for ``0.6 Ry Fyp hp tp`` (8.5 (2)) when a weld is given;
- the beam's shear strength against ``Vu`` (Step 5, AISC 360 G2, passed in);
- whether continuity plates are needed (Step 6): the flange force
  ``Ffu = Mf / (d - tbf)`` against the column flange in local bending
  (AISC 360 J10.1, ``φ 6.25 Fyf tf²``), web local yielding (J10.2,
  ``(5k + lb) Fyw tw``, ``2.5k`` at the column top) and crippling (J10.3), and the force ``Fsu`` left for
  the plates.

Panel zone (Step 7) and column-beam moment ratio (Step 8) are the SMF joint
checks of the steel frame check. Pure; ``inch`` is one inch in the units used.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from opensees_studio.core.design.end_plate import Check, Member

#: AISC 358-22 8.6 Step 1.
CPR = 1.4


@dataclass(frozen=True)
class WufWPlate:
    """The single shear plate of Figure 8.2 and its weld to the column flange."""

    tp: float
    hp: float
    fyp: float
    weld_leg: float = 0.0
    """Fillet leg on each side of the plate; 0 = CJP or not checked."""
    fexx: float = 0.0


@dataclass
class WufWResult:
    """Section 8.6 for one beam end."""

    mpr: float
    mf: float
    ffu: float
    checks: list[Check] = field(default_factory=list)
    limits: list[Check] = field(default_factory=list)
    fsu: float = 0.0
    continuity_plates_required: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def ratio(self) -> float:
        return max((c.ratio for c in [*self.checks, *self.limits]), default=0.0)


def column_crippling(column: Member, lb: float, *, e: float, near_end: bool) -> float:
    """AISC 360 J10-4 (or J10-5a/b within d/2 of the column end), nominal."""
    tw, tf, d = column.tw, column.tf, column.d
    slender = float((tw / tf) ** 1.5)
    root = math.sqrt(e * column.fy * tf / tw)
    if not near_end:
        return 0.80 * tw**2 * (1 + 3 * (lb / d) * slender) * root
    if lb / d <= 0.2:
        return 0.40 * tw**2 * (1 + 3 * (lb / d) * slender) * root
    return 0.40 * tw**2 * (1 + (4 * lb / d - 0.2) * slender) * root


def check_wuf_w(
    beam: Member,
    column: Member,
    *,
    ry: float,
    vu: float,
    shear_strength: float,
    clear_span: float,
    beam_weight_plf: float | None,
    plate: WufWPlate | None,
    e: float,
    inch: float,
    system: str = "SMF",
    beam_nominal_depth: float | None = None,
    column_nominal_depth: float | None = None,
    column_top: bool = False,
    near_column_end: bool = False,
) -> WufWResult:
    """Section 8.6 for one beam end.

    ``vu`` is the required shear of 2.5 (Vh of Eq. 2.4-3 with this
    connection's Mpr plus the gravity next to the face), ``shear_strength`` the beam's design shear strength (AISC 360 G2),
    ``beam_weight_plf`` the beam's weight in lb/ft (None leaves 8.3.1 (3)
    out). The nominal depths (the 36 of W36, in
    inches) check the W36 limits; None leaves them out.
    """
    mpr = CPR * ry * beam.fy * beam.zx
    mf = mpr  # Sh = 0
    ffu = mf / (beam.d - beam.tf)
    out = WufWResult(mpr=mpr, mf=mf, ffu=ffu)
    out.checks.append(Check("Beam shear Vu", "AISC 358-22 8.6 Step 5", vu, shear_strength))
    if plate is not None:
        out.checks.append(Check("Single plate tw ≤ tp", "AISC 358-22 8.5 (1)", beam.tw, plate.tp))
        if plate.weld_leg > 0.0 and plate.fexx > 0.0:
            demand = 0.6 * ry * plate.fyp * plate.hp * plate.tp
            # Two fillets, AISC 360 J2-4: φ 0.75 · 0.6 Fexx · 0.707 w per length.
            capacity = 2.0 * 0.75 * 0.6 * plate.fexx * 0.707 * plate.weld_leg * plate.hp
            out.checks.append(
                Check("Single plate weld 0.6 Ry Fyp hp tp", "AISC 358-22 8.5 (2)", demand, capacity)
            )
    # Step 6: continuity plates (AISC 360 J10 at the beam flanges).
    lb = beam.tf
    flange_bending = 0.90 * 6.25 * column.fy * column.tf**2
    web_yield = 1.00 * ((2.5 if column_top else 5.0) * column.k + lb) * column.fy * column.tw
    crippling = 0.75 * column_crippling(column, lb, e=e, near_end=near_column_end)
    strengths = {
        "Column flange local bending Ffu": ("AISC 360-16 J10.1", flange_bending),
        "Column web local yielding Ffu": ("AISC 360-16 J10.2", web_yield),
        "Column web crippling Ffu": ("AISC 360-16 J10.3", crippling),
    }
    for name, (clause, strength) in strengths.items():
        out.checks.append(Check(name, clause, ffu, strength))
    weakest = min(flange_bending, web_yield, crippling)
    if weakest < ffu:
        out.continuity_plates_required = True
        out.fsu = ffu - weakest
        out.notes.append(
            "Continuity plates are required (8.6 Step 6); the J10 checks above are those "
            "of the unstiffened column."
        )
    # 8.3 prequalification limits.
    if beam_nominal_depth is not None:
        out.limits.append(
            Check("Beam W36 maximum", "AISC 358-22 8.3.1 (2)", beam_nominal_depth, 36.0)
        )
    if beam_weight_plf is not None:
        out.limits.append(
            Check("Beam weight ≤ 150 lb/ft", "AISC 358-22 8.3.1 (3)", beam_weight_plf, 150.0)
        )
    out.limits.append(Check("Beam flange tbf ≤ 1 in.", "AISC 358-22 8.3.1 (4)", beam.tf, inch))
    minimum = 7.0 if system == "SMF" else 5.0
    out.limits.append(
        Check(
            f"Clear span / depth ≥ {minimum:g}",
            "AISC 358-22 8.3.1 (5)",
            minimum,
            clear_span / beam.d if beam.d > 0 else 0.0,
        )
    )
    if column_nominal_depth is not None:
        out.limits.append(
            Check("Column W36 maximum", "AISC 358-22 8.3.2 (3)", column_nominal_depth, 36.0)
        )
    return out


__all__ = ["CPR", "WufWPlate", "WufWResult", "check_wuf_w", "column_crippling"]
