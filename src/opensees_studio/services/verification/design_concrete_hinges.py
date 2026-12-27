"""Existing concrete buildings: the hinges of ACI 369.1-22 (ASCE 41-23)."""

from __future__ import annotations

from opensees_studio.services.verification.base import Case, Check
from opensees_studio.services.verification.sources import ACI_369_1_22, READ, Citation

#: Table R4.2.2.2b: NUD/(Ag f'cE), ρt, VMCyDE/VOE, then a and b of a tied and of a spiral column.
COLUMN_HINGES = (
    (0.0, 0.0005, 0.2, 0.038, 0.090, 0.053, 0.120),
    (0.0, 0.0005, 1.5, 0.008, 0.090, 0.005, 0.120),
    (0.0, 0.0175, 0.2, 0.048, 0.090, 0.075, 0.120),
    (0.0, 0.0175, 1.5, 0.019, 0.090, 0.027, 0.120),
    (0.7, 0.0005, 0.2, 0.008, 0.008, 0.011, 0.011),
    (0.7, 0.0175, 0.2, 0.018, 0.018, 0.033, 0.033),
)


def _column_hinges() -> list[Check]:
    from opensees_studio.core.design.aci369 import column_limits

    out = []
    for n, rho, shear, *values in COLUMN_HINGES:
        for spiral, (a, b) in ((False, values[:2]), (True, values[2:])):
            found = column_limits(
                theta_y=0.0,
                axial_ratio=n,
                rho_t=rho,
                rho_l=0.02,
                fyt=1.0,
                fyl=1.0,
                fc=0.067,
                shear_ratio=shear,
                spiral=spiral,
            )
            kind = "spiral" if spiral else "ties"
            at = f"N = {n:g}, ρt = {rho:g}, V = {shear:g}"
            # The table prints three decimals: half a thousandth.
            out.append(Check(f"a, {kind} ({at})", "rad", found.a, a, 0.0005 / a + 1e-6))
            out.append(Check(f"b, {kind} ({at})", "rad", found.b, b, 0.0005 / b + 1e-6))
    return out


CASES = [
    Case(
        "D-57",
        "Hinges of concrete columns: plastic rotations",
        "Design, ACI 369.1-22",
        "Parameters a and b of Tables 4.2.2.2.2b and c, against the values the commentary "
        "prints for the ends of their range (three decimals). The rows that are zero are left out.",
        "Columns with ties and with spirals, f'cE / fytE = 0.067; N = NUD / (Ag f'cE), "
        "V = VMCyDE / VOE.",
        _column_hinges,
        source=(Citation(ACI_369_1_22, item="Table R4.2.2.2b", page="45", checked=READ),),
    ),
]
