"""TIA-222-H ice on telecom structures.

A port of the ice functions of openXtorre (``src/calc.rs``: ``importancia_hielo``,
``espesor_hielo``, ``HIELO_PCF``, ``Perfil::area_hielo`` and ``ancho_viento``),
pinned against its own Rust functions (``tests/data/tia222_ice_openxtorre.json``).

* :func:`ice_importance` - ``Ii`` of table 2-3 by risk category: 0 in
  category I (no ice), 1.0 in II, 1.15 in III and 1.25 in IV;
* :func:`ice_thickness` - the design thickness at a height,
  ``tiz = ti Ii Kiz Kzt^0.35`` with ``Kiz = (z/33)^0.10`` at most 1.4
  (``z`` in ft, at least 1 ft); ``ti`` is the map value of TIA-222-H,
  which already is the design ice, so there is no factor 2.0 as in revision G;
* :func:`ice_area` - the cross-section of ice of thickness ``ti`` round a
  member of width ``w``, ``π ti (w + ti)``;
* :data:`ICE_DENSITY` - 56 lb/ft³ in N/m³.

A member with ice is ``w + 2 ti`` wide to the wind and its round members are
subcritical (``ice=True`` in :func:`~opensees_studio.core.towers.tia_wind.round_reduction`
and :func:`~opensees_studio.core.towers.tia_wind.pole_cf`).

⚠ The clause numbers and the coefficients follow openXtorre; they have not
been read again here against the text of TIA-222-H, which is not on hand.

Pure: no Qt, no OpenSees.
"""

from __future__ import annotations

import math

#: 56 lb/ft³ of glaze ice, N/m³.
ICE_DENSITY = 56.0 * 4.4482216152605 / 0.3048**3


def ice_importance(risk_category: int) -> float:
    """``Ii`` of TIA-222-H table 2-3; 0 in risk category I, which takes no ice."""
    if risk_category not in (1, 2, 3, 4):
        raise ValueError("The risk category is 1, 2, 3 or 4.")
    return {1: 0.0, 2: 1.0, 3: 1.15, 4: 1.25}[risk_category]


def ice_thickness(thickness: float, z_ft: float, risk_category: int, kzt: float = 1.0) -> float:
    """Design ice thickness at ``z_ft`` (in the units of ``thickness``)."""
    kiz = min(math.pow(max(z_ft, 1.0) / 33.0, 0.10), 1.4)
    return thickness * ice_importance(risk_category) * kiz * math.pow(kzt, 0.35)


def ice_area(width: float, thickness: float) -> float:
    """Area of ice round a member of ``width`` (units of the inputs, squared)."""
    return math.pi * thickness * (width + thickness)


__all__ = ["ICE_DENSITY", "ice_area", "ice_importance", "ice_thickness"]
