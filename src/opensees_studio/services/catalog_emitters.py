"""Emit a gidopensees catalog material: as its Studio material, or by its own signature.

The catalog's Specs are schema, not signatures: a Spec mixes UI discriminators
with physical parameters, and one gidopensees object maps to different values
depending on its formulation. Emitting positionally from a Spec would produce
*wrong models instead of errors*. So every material is wired by hand:

- most are a Studio material already (``core.catalog_conversion``): the catalog
  material is converted to it and emitted by the same emitter as one made in the
  Material Library (``services/material_emitters.py``), so the two cannot
  behave differently;
- the few with no Studio class are emitted here, each by a signature confirmed
  against the live solver (``tests/integration/test_catalog_materials.py``);
- the rest cannot be analysed by this OpenSees build, and say why
  (:data:`NOT_AVAILABLE`).

The catalog's other names are elements, sections and conditions, not materials.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from opensees_studio.core import CatalogMaterial
from opensees_studio.core.catalog_conversion import CONVERSIONS, studio_material
from opensees_studio.core.units import UnitSystem
from opensees_studio.services.material_emitters import emit_material

#: Returns ``(open_sees_command, positional_args)`` for a catalog material.
CatalogEmitter = Callable[[CatalogMaterial], tuple[str, list[Any]]]

CATALOG_EMITTERS: dict[str, CatalogEmitter] = {}


@dataclass(frozen=True)
class CatalogContext:
    """What an emitter needs besides the material: the project around it."""

    materials: Iterable[Any] = field(default_factory=tuple)
    ndm: int = 3
    units: UnitSystem | None = None


#: Emits a catalog material that has no Studio class, from its own signature.
DirectEmitter = Callable[[CatalogMaterial, CatalogContext, Any], None]

DIRECT_EMITTERS: dict[str, DirectEmitter] = {}

#: Catalog materials this build cannot analyse, and why.
NOT_AVAILABLE: dict[str, str] = {
    "Ramberg-Osgood steel": (
        "OpenSees removed RambergOsgoodSteel from its compiled versions (known issues, "
        "unreliable results); use Steel02 or Reinforcing_steel."
    ),
    "Damage2p": "the OpenSeesPy build this application uses does not have Damage2p.",
    "User_Material": (
        "it is a material compiled by the user into OpenSees, which no OpenSeesPy wheel holds."
    ),
}


#: The direct emitters that write an ``nDMaterial`` (no uniaxial form).
ND_CATALOG_NAMES = frozenset(
    {
        "PressureIndependMultiYield",
        "PressureDependMultiYield",
        "PressureDependMultiYield02",
        "Contact",
    }
)


def catalog_emitter(gid_name: str) -> Callable[[CatalogEmitter], CatalogEmitter]:
    """Register the positional uniaxial emitter for a gidopensees material name."""

    def _register(func: CatalogEmitter) -> CatalogEmitter:
        if gid_name in CATALOG_EMITTERS:
            raise RuntimeError(f"two catalog emitters registered for {gid_name!r}")
        CATALOG_EMITTERS[gid_name] = func
        return func

    return _register


def direct_emitter(gid_name: str) -> Callable[[DirectEmitter], DirectEmitter]:
    """Register the emitter of a catalog material with no Studio class."""

    def _register(func: DirectEmitter) -> DirectEmitter:
        if gid_name in DIRECT_EMITTERS:
            raise RuntimeError(f"two catalog emitters registered for {gid_name!r}")
        DIRECT_EMITTERS[gid_name] = func
        return func

    return _register


def wired_names() -> list[str]:
    """The gidopensees names that can actually be analysed, sorted."""
    return sorted(set(CATALOG_EMITTERS) | set(CONVERSIONS) | set(DIRECT_EMITTERS))


def _required(material: CatalogMaterial, *names: str) -> list[float]:
    """The named parameters, or a message saying which one is missing."""
    missing = [name for name in names if name not in material.parameters]
    if missing:
        raise ValueError(
            f"{material.gid_name} needs {', '.join(missing)}; "
            f"it has {', '.join(sorted(material.parameters)) or 'nothing'}."
        )
    return [material.parameters[name] for name in names]


def emit_catalog_material(
    material: CatalogMaterial, ops: Any, context: CatalogContext | None = None
) -> None:
    """Emit a catalog material, or explain why this one cannot be emitted."""
    context = context or CatalogContext()
    func = CATALOG_EMITTERS.get(material.gid_name)
    if func is not None:
        command, args = func(material)
        ops.uniaxialMaterial(command, material.id, *args)
        return
    direct = DIRECT_EMITTERS.get(material.gid_name)
    if direct is not None:
        direct(material, context, ops)
        return
    studio = studio_material(material, context.materials)
    if studio is not None:
        emit_material(studio, ops)
        return
    why = NOT_AVAILABLE.get(material.gid_name, "it is not a material (an element or a section).")
    raise NotImplementedError(
        f"The gidopensees material {material.gid_name!r} cannot be analysed: {why}"
    )


# ─────────────────────── positional uniaxial ───────────────────────
@catalog_emitter("Elastic")
def _elastic(material: CatalogMaterial) -> tuple[str, list[Any]]:
    """``uniaxialMaterial Elastic tag E`` (the stress-strain formulation's modulus).

    Verified against the solver: the tester's monotonic protocol gives exactly
    ``sigma = E * eps`` (``tests/integration/test_catalog_materials.py``).
    """
    return "Elastic", _required(material, "elastic_modulus_e")


# ─────────────────────── no Studio class ───────────────────────
@direct_emitter("Hyperbolic_Gap")
def _hyperbolic_gap(material: CatalogMaterial, context: CatalogContext, ops: Any) -> None:
    """``uniaxialMaterial HyperbolicGapMaterial tag Kmax Kur Rf Fult gap``.

    A compression-only passive soil spring behind an abutment: no force until
    the (negative) gap closes, then a hyperbola towards the (negative) Fult.
    """
    ops.uniaxialMaterial(
        "HyperbolicGapMaterial",
        material.id,
        *_required(
            material,
            "initial_stiffness",
            "unloading_reloading_stiffness",
            "failure_ratio",
            "ultimate_passive_resistance",
            "initial_gap",
        ),
    )


@direct_emitter("BondSP01")
def _bond_sp01(material: CatalogMaterial, context: CatalogContext, ops: Any) -> None:
    """``uniaxialMaterial Bond_SP01 tag Fy Sy Fu Su b R`` (strain penetration of a bar).

    OpenSees takes its values in ksi and inches (it says so when it is
    created), so a model in other units would be wrong without an error: it is
    refused unless the project is in kip-in.
    """
    if context.units is not None and context.units is not UnitSystem.US_IN_KIP:
        raise ValueError(
            f"BondSP01 {material.name!r}: OpenSees' Bond_SP01 works in ksi and inches, so it "
            "is analysed only in a project in US (in, kip) units."
        )
    force = material.choice("formulation", "Stress-Slip") == "Force-Slip"
    fy, fu = (
        ("yield_force_fy", "ultimate_force_fu")
        if force
        else ("yield_stress_fy", "ultimate_stress_fu")
    )
    Fy, Sy, Fu, Su, b, R = _required(
        material,
        fy,
        "rebar_slip_at_fy",
        fu,
        "rebar_slip_at_the_loaded_end_at_the_bar_fracture_strength",
        "initial_hardening",
        "pinching_factor_for_the_cyclic_slip_vs_bar_response",
    )
    ops.uniaxialMaterial("Bond_SP01", material.id, Fy, Sy, Fu, Su, b, R)


def _nd(context: CatalogContext) -> int:
    return 2 if context.ndm == 2 else 3


def _elastic_stage_only(material: CatalogMaterial) -> int:
    """The number of yield surfaces, refusing what the application cannot do yet."""
    if material.choice("activate_plastic_response", "0") == "1":
        raise ValueError(
            f"{material.gid_name} {material.name!r}: the plastic response is switched on "
            "between analysis stages (updateMaterialStage), which this application does "
            "not run; leave activate_plastic_response off to analyse it elastic."
        )
    if material.choice("automatic_surface_generation", "1") != "1":
        raise ValueError(
            f"{material.gid_name} {material.name!r}: user-defined yield surfaces are not "
            "supported; use automatic_surface_generation."
        )
    return int(material.parameters.get("yield_surfaces", 20))


@direct_emitter("PressureIndependMultiYield")
def _pimy(material: CatalogMaterial, context: CatalogContext, ops: Any) -> None:
    """``nDMaterial PressureIndependMultiYield tag nd rho G K c gamma phi pr d nSurf``."""
    surfaces = _elastic_stage_only(material)
    rho, G, K, c, gamma = _required(
        material,
        "saturated_soil_mass_density",
        "reference_shear_modulus_gr",
        "reference_bulk_modulus",
        "apparent_cohesion",
        "shear_strain_at_which_maximum_stress_is_reached",
    )
    p = material.parameters
    ops.nDMaterial(
        "PressureIndependMultiYield",
        material.id,
        _nd(context),
        rho,
        G,
        K,
        c,
        gamma,
        p.get("friction_angle", 0.0),
        _required(material, "reference_mean_effective_confining_pressure_pr")[0],
        p.get("positive_constant_d", 0.0),
        surfaces,
    )


_PDMY_HEAD = (
    "saturated_soil_mass_density",
    "reference_shear_modulus_gr",
    "reference_bulk_modulus",
    "friction_angle",
    "shear_strain_at_which_maximum_stress_is_reached",
    "reference_mean_effective_confining_pressure_pr",
    "positive_constant_d",
    "phase_transformation_angle",
)
_PDMY_TAIL = (
    "initial_void_ratio",
    "critical_straight_line_parameter_cs1",
    "critical_straight_line_parameter_cs2",
    "critical_straight_line_parameter_cs3",
    "atmospheric_pressure_for_normalization",
    "numerical_constant",
)


@direct_emitter("PressureDependMultiYield")
def _pdmy(material: CatalogMaterial, context: CatalogContext, ops: Any) -> None:
    """``nDMaterial PressureDependMultiYield tag nd rho G K phi gamma pr d PT contrac
    dilat1 dilat2 liq1 liq2 liq3 nSurf e cs1 cs2 cs3 pa c``."""
    surfaces = _elastic_stage_only(material)
    head = _required(material, *_PDMY_HEAD)
    middle = _required(
        material,
        "contraction_rate_constant",
        "dilation_rate_constant_1",
        "dilation_rate_constant_2",
        "liquefaction_parameter_1",
        "liquefaction_parameter_2",
        "liquefaction_parameter_3",
    )
    tail = _required(material, *_PDMY_TAIL)
    ops.nDMaterial(
        "PressureDependMultiYield",
        material.id,
        _nd(context),
        *head,
        *middle,
        surfaces,
        *tail,
    )


@direct_emitter("PressureDependMultiYield02")
def _pdmy02(material: CatalogMaterial, context: CatalogContext, ops: Any) -> None:
    """``nDMaterial PressureDependMultiYield02 tag nd rho G K phi gamma pr d PT contrac1
    contrac3 dilat1 dilat3 nSurf contrac2 dilat2 liq1 liq2 e cs1 cs2 cs3 pa c``."""
    surfaces = _elastic_stage_only(material)
    head = _required(material, *_PDMY_HEAD)
    c1, c3, d1, d3 = _required(
        material,
        "contraction_constant_1",
        "contraction_constant_3",
        "dilation_rate_constant_1",
        "dilation_rate_constant_3",
    )
    c2, d2, l1, l2 = _required(
        material,
        "contraction_constant_2",
        "dilation_rate_constant_2",
        "liquefaction_parameter_1",
        "liquefaction_parameter_2",
    )
    tail = _required(material, *_PDMY_TAIL)
    ops.nDMaterial(
        "PressureDependMultiYield02",
        material.id,
        _nd(context),
        *head,
        c1,
        c3,
        d1,
        d3,
        surfaces,
        c2,
        d2,
        l1,
        l2,
        *tail,
    )


@direct_emitter("Contact")
def _contact(material: CatalogMaterial, context: CatalogContext, ops: Any) -> None:
    """``nDMaterial ContactMaterial2D|3D tag mu G c t`` (for contact elements)."""
    command = "ContactMaterial2D" if context.ndm == 2 else "ContactMaterial3D"
    ops.nDMaterial(
        command,
        material.id,
        *_required(
            material,
            "frictional_coefficient",
            "stiffness_parameter",
            "cohesive_intercept",
            "tensile_strength",
        ),
    )
