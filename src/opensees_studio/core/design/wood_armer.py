"""Design forces for the reinforcement of a shell: Wood-Armer and the sandwich model.

Reinforcement runs along the element's local 1 and 2 axes, in two layers: one
near the ``+3`` face (the side the element's normal points to) and one near the
``-3`` face. What a layer has to carry follows from the eight resultants of
:mod:`opensees_studio.core.shell_results` by mechanics alone; no factor of a
code enters here (the strength reduction, the durability factor ``Sd`` of
ACI 350, the minimum steel and the cracking limits are applied after).

**Sign.** A positive ``M11`` or ``M22`` puts the ``+3`` face in tension, as
OpenSees reports them (pinned in ``tests/integration/test_wood_armer_sign.py`` against a
simply supported plate: a load towards ``-3`` gives a negative moment at the
middle, with the ``-3`` face in tension).

**Bending only (Wood 1968; Armer 1968).** The moments the layers must resist,
per unit length, so that the normal moment they provide is at least the one
acting in *every* direction:

* ``+3`` face: ``M1* = m11 + |m12|``, ``M2* = m22 + |m12|``; when one is
  negative it is set to zero and the other becomes ``m + m12² / |m'|`` (with
  ``m'`` the moment of the zeroed direction); when both stay negative, the
  face needs none.
* ``-3`` face: the same on ``-m11``, ``-m22``, ``m12``.

The values are magnitudes (zero or positive): a moment that puts that face in
tension.

**Membrane and bending (sandwich model).** With a lever arm ``z`` between the
two layers, each carries half the membrane forces plus the moments over ``z``,
``n = N/2 ± M/z`` (``+`` for the ``+3`` face, shear ``N12/2 ± M12/z``), and the
tension its bars must carry follows from the same rule on those in-plane forces
(Nielsen; the compression goes to the concrete between cracks):
``T1 = n11 + |n12|``, ``T2 = n22 + |n12|``, with the same correction when one
is negative. The concrete struts are not checked here.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

from opensees_studio.core.shell_results import named_values

#: Below this fraction of the largest input, a value counts as zero.
_TINY = 1e-12


@dataclass(frozen=True)
class LayerDemand:
    """What one face's bars must carry along local 1 and 2 (zero or positive)."""

    along_1: float
    along_2: float


@dataclass(frozen=True)
class FaceDemands:
    """The two faces of a shell: ``plus`` is the ``+3`` face, ``minus`` the ``-3`` face."""

    plus: LayerDemand
    minus: LayerDemand


def orthogonal_demand(a: float, b: float, ab: float) -> LayerDemand:
    """Tension two orthogonal bar layers need for the tensor ``[[a, ab], [ab, b]]``.

    The Wood-Armer / Nielsen rule: positive is tension (or a moment putting the
    layer's face in tension). Returns zeros when the tensor is compression in
    every direction.
    """
    shear = abs(ab)
    scale = max(abs(a), abs(b), shear, 1.0)
    first, second = a + shear, b + shear
    if first < 0.0 and second < 0.0:
        return LayerDemand(0.0, 0.0)
    if first < 0.0:
        # a < -|ab|, so |a| > 0: the 2-direction takes the whole twist.
        first, second = 0.0, b + ab * ab / abs(a)
    elif second < 0.0:
        first, second = a + ab * ab / abs(b), 0.0
    if second < 0.0 or first < 0.0:
        return LayerDemand(max(first, 0.0), max(second, 0.0))
    tiny = _TINY * scale
    return LayerDemand(first if first > tiny else 0.0, second if second > tiny else 0.0)


def wood_armer(values: Iterable[float]) -> FaceDemands:
    """Design moments per unit length of each face from the eight resultants."""
    named = named_values(values)
    m11, m22, m12 = named["M11"], named["M22"], named["M12"]
    return FaceDemands(
        plus=orthogonal_demand(m11, m22, m12),
        minus=orthogonal_demand(-m11, -m22, m12),
    )


def sandwich(values: Iterable[float], lever_arm: float) -> FaceDemands:
    """Tension per unit length each face's bars carry, membrane and bending together.

    ``lever_arm`` is the distance between the two layers of bars (the
    thickness less the cover and half the bars on each side), in the model's
    length unit; the result is a force per length.

    Raises:
        ValueError: when ``lever_arm`` is not positive.
    """
    if not lever_arm > 0.0 or not math.isfinite(lever_arm):
        raise ValueError("The lever arm between the bar layers must be positive.")
    named = named_values(values)
    n11, n22, n12 = named["N11"], named["N22"], named["N12"]
    m11, m22, m12 = named["M11"], named["M22"], named["M12"]
    z = lever_arm
    return FaceDemands(
        plus=orthogonal_demand(n11 / 2.0 + m11 / z, n22 / 2.0 + m22 / z, n12 / 2.0 + m12 / z),
        minus=orthogonal_demand(n11 / 2.0 - m11 / z, n22 / 2.0 - m22 / z, n12 / 2.0 - m12 / z),
    )


#: The contour fields of the Wood-Armer moments: key -> (face, direction).
WOOD_ARMER_FIELDS: dict[str, tuple[str, int]] = {
    "MW1+": ("plus", 1),
    "MW2+": ("plus", 2),
    "MW1-": ("minus", 1),
    "MW2-": ("minus", 2),
}

WOOD_ARMER_LABELS: dict[str, str] = {
    "MW1+": "M1* +3 face — Wood-Armer design moment along 1",
    "MW2+": "M2* +3 face — Wood-Armer design moment along 2",
    "MW1-": "M1* -3 face — Wood-Armer design moment along 1",
    "MW2-": "M2* -3 face — Wood-Armer design moment along 2",
}


def wood_armer_field(values: Iterable[float], key: str) -> float:
    """One Wood-Armer contour field (:data:`WOOD_ARMER_FIELDS`) of a resultant row."""
    face, direction = WOOD_ARMER_FIELDS[key]
    faces = wood_armer(values)
    demand = faces.plus if face == "plus" else faces.minus
    return demand.along_1 if direction == 1 else demand.along_2


__all__ = [
    "WOOD_ARMER_FIELDS",
    "WOOD_ARMER_LABELS",
    "FaceDemands",
    "LayerDemand",
    "orthogonal_demand",
    "sandwich",
    "wood_armer",
    "wood_armer_field",
]
