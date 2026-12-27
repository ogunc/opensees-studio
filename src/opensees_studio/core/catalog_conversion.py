"""A gidopensees catalog material as the Studio material it already is.

Most catalog materials have a hand-written Studio class whose emitter was
checked against the solver (``services/material_emitters.py``): ``Steel02`` is
``Steel02``, ``Concrete01_(Zero_tensile_strength)`` is ``Concrete01``. Rather
than a second, positional emitter per name, a catalog material is *converted*
to that class, field by field, and emitted by the same code as the one made in
the Material Library. So a catalog Steel02 and a Library Steel02 cannot behave
differently.

A Spec field holds one physical value per *formulation* (``Stress-Strain``,
``Force-Deformation``, ``Moment-Rotation``): the conversion reads the field of
the formulation in ``options`` (``Stress-Strain`` when absent). A wrapper
(``MinMax``, ``Parallel``, ``Series``, ``Initial_Strain``, ``Initial_Stress``)
names the materials it wraps in ``options``, by name or by id, as gidopensees
does; they are looked up among the project's materials.

Values are in the project's units, like every other model value; a missing
parameter or an unknown wrapped material raises :class:`CatalogConversionError`
naming it. Pure Python: no Qt, no OpenSees.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any, Literal

from opensees_studio.core.catalog_material import CatalogMaterial
from opensees_studio.core.materials import (
    Concrete01,
    Concrete02,
    Concrete04,
    ElasticIsotropic,
    ElasticPP,
    HystereticMaterial,
    Steel01,
    Steel02,
)
from opensees_studio.core.materials.library import (
    Concrete06,
    ConcreteCM,
    ElasticOrthotropic,
    ElasticPPGap,
    InitStrainMaterial,
    InitStressMaterial,
    J2Plasticity,
    MinMaxMaterial,
    ParallelMaterial,
    PySimple1,
    QzSimple1,
    ReinforcingSteel,
    SeriesMaterial,
    TzSimple1,
    Viscous,
    ViscousDamper,
)


class CatalogConversionError(ValueError):
    """The catalog material lacks a value, or wraps a material the project does not hold."""


Converter = Callable[["_Reader"], Any]

#: gidopensees name → the Studio material it converts to.
CONVERSIONS: dict[str, Converter] = {}

_STRESS, _FORCE, _MOMENT = "Stress-Strain", "Force-Deformation", "Moment-Rotation"


def _converts(gid_name: str) -> Callable[[Converter], Converter]:
    def _register(func: Converter) -> Converter:
        CONVERSIONS[gid_name] = func
        return func

    return _register


class _Reader:
    """The catalog material's values, read for one conversion."""

    def __init__(self, material: CatalogMaterial, materials: Iterable[Any]) -> None:
        self.material = material
        self._materials = [m for m in materials if m.id != material.id]
        self.formulation = material.choice("formulation", _STRESS)

    @property
    def common(self) -> dict[str, Any]:
        return {"id": self.material.id, "name": self.material.name}

    def value(self, field: str, default: float | None = None) -> float:
        params = self.material.parameters
        if field in params:
            return params[field]
        if default is not None:
            return default
        raise CatalogConversionError(
            f"{self.material.gid_name} {self.material.name!r} needs {field}; "
            f"it has {', '.join(sorted(params)) or 'no values'}."
        )

    def by_formulation(
        self, stress: str, force: str, moment: str, default: float | None = None
    ) -> float:
        field = {_STRESS: stress, _FORCE: force, _MOMENT: moment}.get(self.formulation)
        if field is None:
            raise CatalogConversionError(
                f"{self.material.gid_name} {self.material.name!r}: unknown formulation "
                f"{self.formulation!r} (one of {_STRESS}, {_FORCE}, {_MOMENT})."
            )
        return self.value(field, default)

    def option(self, field: str, default: str) -> str:
        return self.material.choice(field, default)

    def material_id(self, field: str) -> int:
        """The id of the project material named (or numbered) in option ``field``."""
        ref = self.material.choice(field, "").strip()
        if not ref:
            raise CatalogConversionError(
                f"{self.material.gid_name} {self.material.name!r} needs {field}: the name "
                "of the material it wraps."
            )
        for m in self._materials:
            if m.name == ref or (ref.isdigit() and m.id == int(ref)):
                return int(m.id)
        raise CatalogConversionError(
            f"{self.material.gid_name} {self.material.name!r} wraps {ref!r}, which is not "
            "a material of this project."
        )


def referenced_material_names(material: CatalogMaterial) -> list[str]:
    """The names (or ids) of the materials a catalog wrapper refers to, in order."""
    if material.gid_name in ("Parallel", "Series"):
        return [
            material.choice(f"material_{i}", "").strip()
            for i in range(1, 6)
            if material.choice(f"activate_{_ORDINALS[i]}_material", "0") == "1"
            and material.choice(f"material_{i}", "").strip()
        ]
    field = _WRAPPED_FIELD.get(material.gid_name)
    if field is None:
        return []
    key = field(material.choice("formulation", _STRESS)) if callable(field) else field
    name = material.choice(key, "").strip()
    return [name] if name else []


def referenced_material_ids(material: CatalogMaterial, materials: Iterable[Any]) -> list[int]:
    """The ids of the project materials a catalog wrapper refers to (unknown names skipped)."""
    pool = list(materials)
    ids: list[int] = []
    for ref in referenced_material_names(material):
        for m in pool:
            if m.id != material.id and (m.name == ref or (ref.isdigit() and m.id == int(ref))):
                ids.append(int(m.id))
                break
    return ids


def studio_material(material: CatalogMaterial, materials: Iterable[Any] = ()) -> Any | None:
    """The Studio material ``material`` is, or None for a name with no Studio class.

    ``materials`` are the project's, for the wrappers. Raises
    :class:`CatalogConversionError` for a missing value or wrapped material, and
    the Studio class's own validation error for a value it refuses.
    """
    convert = CONVERSIONS.get(material.gid_name)
    if convert is None:
        return None
    return convert(_Reader(material, materials))


# ─────────────────────────── uniaxial ───────────────────────────
@_converts("Steel01")
def _steel01(r: _Reader) -> Steel01:
    return Steel01(
        **r.common,
        Fy=r.by_formulation("yield_stress_fy", "force_fy", "moment_my"),
        E0=r.by_formulation(
            "initial_elastic_tangent_e0", "initial_stiffness_k", "moment_per_rotation_unit"
        ),
        b=r.value("strain_hardening_ratio_b"),
        # OpenSees' own defaults when the catalog leaves them out.
        a1=r.value("isotropic_hardening_parameter_a1", 0.0),
        a2=r.value("isotropic_hardening_parameter_a2", 1.0),
        a3=r.value("isotropic_hardening_parameter_a3", 0.0),
        a4=r.value("isotropic_hardening_parameter_a4", 1.0),
    )


@_converts("Steel02")
def _steel02(r: _Reader) -> Steel02:
    # Studio's Steel02 has no isotropic hardening or initial stress: refuse a
    # value that would be dropped instead of dropping it.
    dropped = {
        "isotropic_hardening_parameter_a1": 0.0,
        "isotropic_hardening_parameter_a2": 1.0,
        "isotropic_hardening_parameter_a3": 0.0,
        "isotropic_hardening_parameter_a4": 1.0,
        "initial_stress": 0.0,
        "initial_force": 0.0,
        "initial_moment": 0.0,
    }
    used = [f for f, neutral in dropped.items() if r.value(f, neutral) != neutral]
    if used:
        raise CatalogConversionError(
            f"Steel02 {r.material.name!r}: {', '.join(used)} is not supported; use "
            "Steel01 for isotropic hardening, or leave them at their defaults."
        )
    return Steel02(
        **r.common,
        Fy=r.by_formulation("yield_stress_fy", "force_fy", "moment_my"),
        E0=r.by_formulation(
            "initial_elastic_tangent_e0", "initial_stiffness_k", "moment_per_rotation_unit"
        ),
        b=r.value("strain_hardening_ratio_b"),
        R0=r.value("parameter_r0", 18.0),
        cR1=r.value("parameter_cr1", 0.925),
        cR2=r.value("parameter_cr2", 0.15),
    )


@_converts("Reinforcing_steel")
def _reinforcing_steel(r: _Reader) -> ReinforcingSteel:
    return ReinforcingSteel(
        **r.common,
        fy=r.value("yield_stress_fy"),
        fu=r.value("ultimate_stress_fsu"),
        Es=r.value("initial_elastic_tangent_es"),
        Esh=r.value("tangent_at_initial_strain_hardening_esh"),
        eps_sh=r.value("strain_corresponding_to_initial_strain_hardening_esh"),
        eps_ult=r.value("strain_at_peak_stress_esu"),
    )


@_converts("Concrete01_(Zero_tensile_strength)")
def _concrete01(r: _Reader) -> Concrete01:
    return Concrete01(
        **r.common,
        fpc=r.value("compressive_strength_fpc"),
        epsc0=r.value("strain_at_maximum_strength_epsc0"),
        fpcu=r.value("crushing_strength_fpcu"),
        epsU=r.value("strain_at_crushing_strength_epscu"),
    )


@_converts("Concrete02_(Linear_tension_softening)")
def _concrete02(r: _Reader) -> Concrete02:
    return Concrete02.model_validate(
        {
            **r.common,
            "fpc": r.value("compressive_strength_fpc"),
            "epsc0": r.value("strain_at_maximum_strength_epsc0"),
            "fpcu": r.value("crushing_strength_fpcu"),
            "epsU": r.value("strain_at_crushing_strength_epscu"),
            "lambda": r.value("ratio_between_unloading_slope_at_epscu_and_initial_slope_lambda"),
            "ft": r.value("tensile_strength_ft"),
            "Ets": r.value("tension_softening_stiffness_ets"),
        }
    )


@_converts("Concrete04_(Popovics_concrete)")
def _concrete04(r: _Reader) -> Concrete04:
    params = r.material.parameters
    return Concrete04(
        **r.common,
        fpc=r.value("compressive_strength"),
        epsc0=r.value("strain_at_maximum_strength"),
        epscu=r.value("strain_at_crushing_strength"),
        Ec=r.value("initial_stiffness"),
        fct=params.get("maximum_tensile_strength"),
        et=params.get("ultimate_tensile_strain"),
    )


@_converts("Concrete06")
def _concrete06(r: _Reader) -> Concrete06:
    return Concrete06(
        **r.common,
        fc=r.value("concrete_compressive_strength_fc"),
        e0=r.value("strain_at_compressive_strength_e0"),
        n=r.value("compressive_shape_factor_n"),
        k=r.value("post_peak_compressive_shape_factor_k"),
        alpha1=r.value("parameter_a1_for_compressive_plastic_strain_definition"),
        fcr=r.value("tensile_strength_fcr"),
        ecr=r.value("tensile_strain_at_peak_stress_ecr"),
        b=r.value("exponent_of_the_tension_stiffering_curve_b"),
        alpha2=r.value("parameter_a2_for_tensile_plastic_strain_definition"),
    )


@_converts("ConcreteCM")
def _concrete_cm(r: _Reader) -> ConcreteCM:
    gap = r.option("consider_gap_closure", "0")
    return ConcreteCM(
        **r.common,
        fpcc=r.value("concrete_compressive_strength_fpcc"),
        epcc=r.value("strain_at_compressive_strength_epcc"),
        Ec=r.value("initial_tangent_modulus_ec"),
        rc=r.value("shape_parameter_rc_in_tsai_s_equation_for_compression"),
        xcrn=r.value("critical_strain_on_compression_envelope"),
        ft=r.value("tensile_strength_ft"),
        et=r.value("strain_at_tensile_strength_et"),
        rt=r.value("shape_parameter_rc_in_tsai_s_equation_for_tension"),
        xcrp=r.value("critical_strain_on_tension_envelope"),
        gap_close=1 if gap == "1" else 0,
    )


@_converts("Elastic_Perfectly_Plastic")
def _elastic_pp(r: _Reader) -> ElasticPP:
    return ElasticPP(
        **r.common,
        E=r.by_formulation("elastic_modulus_e", "stiffness_k", "moment_per_rotation_unit"),
        epsy_pos=r.by_formulation("strain_epsp", "deformation_epsp", "rotation_epsp"),
        epsy_neg=r.by_formulation("strain_epsn", "deformation_epsn", "rotation_epsn"),
        eps0=r.by_formulation(
            "initial_strain_eps0", "initial_deformation_eps0", "initial_rotation_eps0", 0.0
        ),
    )


@_converts("Elastic_Perfectly_Plastic_with_Gap")
def _elastic_pp_gap(r: _Reader) -> ElasticPPGap:
    return ElasticPPGap(
        **r.common,
        E=r.by_formulation("elastic_modulus_e", "stiffness_k", "moment_per_rotation_unit"),
        Fy=r.by_formulation("yield_stress_fy", "force_fy", "moment_my"),
        gap=r.by_formulation("strain_gap", "deformation_gap", "rotation_gap"),
    )


@_converts("Hysteretic")
def _hysteretic(r: _Reader) -> HystereticMaterial:
    points: dict[str, float] = {}
    for side in ("p", "n"):
        for k in (1, 2, 3):
            points[f"s{k}{side}"] = r.by_formulation(
                f"stress_s{k}{side}", f"force_s{k}{side}", f"moment_s{k}{side}"
            )
            points[f"e{k}{side}"] = r.by_formulation(
                f"strain_e{k}{side}", f"displacement_e{k}{side}", f"rotation_e{k}{side}"
            )
    return HystereticMaterial.model_validate(
        {
            **r.common,
            **points,
            "px": r.value("pinching_factor_for_strain_deformation", 1.0),
            "py": r.value("pinching_factor_for_stress_force", 1.0),
            "d1": r.value("damage_due_to_ductility", 0.0),
            "d2": r.value("damage_due_to_energy", 0.0),
            "beta": r.value("beta_power", 0.0),
        }
    )


@_converts("Viscous")
def _viscous(r: _Reader) -> Viscous:
    return Viscous(
        **r.common, C=r.value("damping_coefficient_c"), alpha=r.value("power_factor_alpha")
    )


@_converts("Viscous_Damper")
def _viscous_damper(r: _Reader) -> ViscousDamper:
    gap = r.value("gap_length", 0.0) if r.option("activate_gap_length", "0") == "1" else 0.0
    return ViscousDamper(
        **r.common,
        K_el=r.value("elastic_stiffness"),
        Cd=r.value("damping_coefficient_cd"),
        alpha=r.value("velocity_exponent_alpha"),
        LGap=gap,
    )


def _soil_type(r: _Reader, field: str, types: tuple[str, str], default: str) -> Literal[1, 2]:
    """1 for the first curve of ``types`` (clay), 2 for the second (sand)."""
    choice = r.option(field, default)
    if choice not in types:
        raise CatalogConversionError(
            f"{r.material.gid_name} {r.material.name!r}: {field} {choice!r} is not one of "
            f"{', '.join(types)}."
        )
    return 1 if choice == types[0] else 2


@_converts("PySimple1")
def _py_simple1(r: _Reader) -> PySimple1:
    return PySimple1(
        **r.common,
        soilType=_soil_type(r, "p_y_backbone_curve", ("Soft_clay", "Sand"), "Soft_clay"),
        pult=r.value("ultimate_capacity_pult"),
        Y50=r.value("displacement_at_which_the_50_of_pult_is_mobilized_in_monotonic_loading"),
        Cd=r.value("coefficient_cd", 0.0),
        c=r.value("viscous_damping_coefficient", 0.0),
    )


@_converts("QzSimple1")
def _qz_simple1(r: _Reader) -> QzSimple1:
    types = ("Reese_and_O'Neill_relation", "Vijayvergiya_relation")
    return QzSimple1(
        **r.common,
        qzType=_soil_type(r, "q_z_backbone_curve", types, "Reese_and_O'Neill_relation"),
        qult=r.value("ultimate_capacity_qult"),
        Z50=r.value("displacement_at_which_the_50_of_qult_is_mobilized_in_monotonic_loading"),
        suction=r.value("suction", 0.0),
        c=r.value("viscous_damping_coefficient", 0.0),
    )


@_converts("TzSimple1")
def _tz_simple1(r: _Reader) -> TzSimple1:
    types = ("Reese_and_O'Neill_relation", "Mosher_relation")
    return TzSimple1(
        **r.common,
        soilType=_soil_type(r, "t_z_backbone_curve", types, "Reese_and_O'Neill_relation"),
        tult=r.value("ultimate_capacity_tult"),
        z50=r.value("displacement_at_which_the_50_of_tult_is_mobilized_in_monotonic_loading"),
        c=r.value("viscous_damping_coefficient", 0.0),
    )


# ─────────────────────────── wrappers ───────────────────────────
_ORDINALS = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th", 5: "5th"}

_MINMAX_FIELDS = {
    _STRESS: "material_for_defining_stress_strain_behaviour",
    _FORCE: "material_for_defining_force_deformation_behaviour",
    _MOMENT: "material_for_defining_moment_rotation_behaviour",
}

_WRAPPED_FIELD: dict[str, Any] = {
    "MinMax": lambda formulation: _MINMAX_FIELDS.get(formulation, ""),
    "Initial_Strain": "material_for_defining_initial_strain",
    "Initial_Stress": "material_for_defining_initial_stress",
}


def _active_materials(r: _Reader) -> list[int]:
    ids = [
        r.material_id(f"material_{i}")
        for i in range(1, 6)
        if r.option(f"activate_{_ORDINALS[i]}_material", "0") == "1"
    ]
    if not ids:
        raise CatalogConversionError(
            f"{r.material.gid_name} {r.material.name!r} activates no material."
        )
    return ids


@_converts("Parallel")
def _parallel(r: _Reader) -> ParallelMaterial:
    ids = _active_materials(r)
    return ParallelMaterial(**r.common, material_ids=ids, factors=[1.0] * len(ids))


@_converts("Series")
def _series(r: _Reader) -> SeriesMaterial:
    return SeriesMaterial(**r.common, material_ids=_active_materials(r))


@_converts("MinMax")
def _min_max(r: _Reader) -> MinMaxMaterial:
    return MinMaxMaterial(
        **r.common,
        material_id=r.material_id(_MINMAX_FIELDS.get(r.formulation, "formulation")),
        min_strain=r.by_formulation(
            "minimum_strain", "minimum_deformation", "minimum_rotation", -1e16
        ),
        max_strain=r.by_formulation(
            "maximum_strain", "maximum_deformation", "maximum_rotation", 1e16
        ),
    )


@_converts("Initial_Strain")
def _init_strain(r: _Reader) -> InitStrainMaterial:
    return InitStrainMaterial(
        **r.common,
        material_id=r.material_id("material_for_defining_initial_strain"),
        initStrain=r.value("initial_strain"),
    )


@_converts("Initial_Stress")
def _init_stress(r: _Reader) -> InitStressMaterial:
    return InitStressMaterial(
        **r.common,
        material_id=r.material_id("material_for_defining_initial_stress"),
        initStress=r.value("initial_stress"),
    )


# ─────────────────────────── nD ───────────────────────────
@_converts("Elastic_Isotropic")
def _elastic_isotropic(r: _Reader) -> ElasticIsotropic:
    return ElasticIsotropic(
        **r.common,
        E=r.value("elastic_modulus_e"),
        nu=r.value("poisson_s_ratio"),
        rho=r.value("mass_density", 0.0),
    )


@_converts("Elastic_Orthotropic")
def _elastic_orthotropic(r: _Reader) -> ElasticOrthotropic:
    return ElasticOrthotropic(
        **r.common,
        Ex=r.value("elastic_modulus_ex"),
        Ey=r.value("elastic_modulus_ey"),
        Ez=r.value("elastic_modulus_ez"),
        vxy=r.value("poisson_s_ratio_vxy"),
        vyz=r.value("poisson_s_ratio_vyz"),
        vzx=r.value("poisson_s_ratio_vzx"),
        Gxy=r.value("shear_modulus_gxy"),
        Gyz=r.value("shear_modulus_gyz"),
        Gzx=r.value("shear_modulus_gzx"),
        rho=r.value("mass_density", 0.0),
    )


@_converts("J2Plasticity")
def _j2_plasticity(r: _Reader) -> J2Plasticity:
    return J2Plasticity(
        **r.common,
        K=r.value("bulk_modulus"),
        G=r.value("shear_modulus"),
        sig0=r.value("initial_yield_stress"),
        sigInf=r.value("final_saturation_yield_stress"),
        delta=r.value("exp_hardening_parameter_delta"),
        H=r.value("linear_hardening_parameter"),
    )
