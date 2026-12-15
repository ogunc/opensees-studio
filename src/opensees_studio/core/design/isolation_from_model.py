"""The isolator types of Design → Isolation System read from the model's bearings.

Every bearing element becomes a bilinear loop and equal loops are grouped into
one isolator type with their count:

* an elastomeric bearing (``elastomericBearingPlasticity`` or ``…BoucWen``):
  Qd, K2 = α1 Kinit and Dy = Qd / (Kinit - K2);
* a friction pendulum (``singleFPBearing``): Qd = μ W and K2 = W / Reff, and a
  flat slider: Qd = μ W, K2 = 0, both with Dy = μ W / Kinit. W is the share of
  the weight above the isolators each unit carries, taken as W over the number
  of units, since a bearing's own axial load is not known before an analysis;
* a ``twoNodeLink`` with a linear elastic material in a shear direction (a plain
  rubber bearing modelled as a spring): Qd = 0, K2 = that stiffness.

μ is the friction model's coefficient (μfast of a velocity-dependent one, the
sliding coefficient of an earthquake). The λ factors start at
1.0: the nominal properties are the model's.
"""

from __future__ import annotations

from collections import Counter

from opensees_studio.core.design.isolation_model import IsolatorType
from opensees_studio.core.friction import CoulombFriction, VelDependentFriction
from opensees_studio.core.geometry.bearings import (
    ELASTOMERIC_BEARING_CLASSES,
    FlatSliderBearingElement,
    SingleFPBearingElement,
)
from opensees_studio.core.geometry.links import TwoNodeLinkElement
from opensees_studio.core.materials import ElasticUniaxial

#: Local shear directions of a twoNodeLink (2: y, 3: z).
_SHEAR_DIRS = (2, 3)


def _round(value: float) -> float:
    return float(f"{value:.12g}")


def isolators_from_model(project: object, weight: float) -> tuple[list[IsolatorType], list[str]]:
    """The isolator types of the model's bearings and links, and notes on what was
    assumed or left out. ``weight`` is W above the isolators."""
    elements = list(getattr(project, "elements", []))
    units = [
        e
        for e in elements
        if isinstance(
            e, (*ELASTOMERIC_BEARING_CLASSES, SingleFPBearingElement, FlatSliderBearingElement)
        )
        or (isinstance(e, TwoNodeLinkElement) and _link_shear_stiffness(project, e) is not None)
    ]
    notes: list[str] = []
    if not units:
        return [], ["The model has no bearing or shear link."]
    share = weight / len(units)
    loops: Counter[tuple[str, float, float, float]] = Counter()
    for e in units:
        if isinstance(e, ELASTOMERIC_BEARING_CLASSES):
            k2 = e.alpha1 * e.k_init
            dy = e.qd / (e.k_init - k2)
            loops["Elastomeric", _round(e.qd), _round(k2), _round(dy)] += 1
        elif isinstance(e, (SingleFPBearingElement, FlatSliderBearingElement)):
            mu = _friction(project, e.friction_model_id)
            if mu is None:
                notes.append(f"Bearing {e.id}: its friction model has no single μ; left out.")
                continue
            qd = mu * share
            k2 = share / e.r_eff if isinstance(e, SingleFPBearingElement) else 0.0
            kind = "Friction pendulum" if isinstance(e, SingleFPBearingElement) else "Flat slider"
            loops[kind, _round(qd), _round(k2), _round(qd / e.k_init)] += 1
        else:
            k = _link_shear_stiffness(project, e)
            assert k is not None
            loops["Linear", 0.0, _round(k), 0.0] += 1
    if any(isinstance(e, (SingleFPBearingElement, FlatSliderBearingElement)) for e in units):
        notes.append("Sliding bearings: each carries W / N, N being the number of units.")
    isolators = [
        IsolatorType(name=f"{kind} {n + 1}", count=count, qd=qd, k2=k2, dy=dy)
        for n, ((kind, qd, k2, dy), count) in enumerate(sorted(loops.items()))
    ]
    return isolators, notes


def _friction(project: object, friction_id: int) -> float | None:
    for model in getattr(project, "friction_models", []):
        if model.id == friction_id:
            if isinstance(model, CoulombFriction):
                return float(model.mu)
            if isinstance(model, VelDependentFriction):
                return float(model.mu_fast)
            return None
    return None


def _link_shear_stiffness(project: object, link: TwoNodeLinkElement) -> float | None:
    materials = {m.id: m for m in getattr(project, "materials", [])}
    for mat_id, direction in zip(link.material_ids, link.dirs, strict=True):
        material = materials.get(mat_id)
        if direction in _SHEAR_DIRS and isinstance(material, ElasticUniaxial):
            return float(material.E)
    return None
