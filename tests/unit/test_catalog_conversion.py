"""Every gidopensees catalog material is analysed as a verified material, or says why not."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from opensees_studio.core import CatalogMaterial, ElasticUniaxial
from opensees_studio.core.catalog import CATALOG
from opensees_studio.core.catalog_conversion import (
    CONVERSIONS,
    CatalogConversionError,
    studio_material,
)
from opensees_studio.core.materials import Steel01, Steel02
from opensees_studio.core.materials.library import (
    material_reference_problems,
    materials_in_emission_order,
)
from opensees_studio.core.units import UnitSystem
from opensees_studio.services.catalog_emitters import (
    NOT_AVAILABLE,
    CatalogContext,
    emit_catalog_material,
    wired_names,
)
from opensees_studio.services.material_emitters import emit_material

MATERIAL_NAMES = sorted(n for n, s in CATALOG.items() if next(iter(s.model_fields)) == "material")


def _calls(ops: MagicMock) -> list[Any]:
    return [c for c in ops.mock_calls if c[0] in ("uniaxialMaterial", "nDMaterial")]


def test_every_catalog_material_is_wired_or_says_why_not() -> None:
    assert len(MATERIAL_NAMES) == 34
    assert set(MATERIAL_NAMES) == set(wired_names()) | set(NOT_AVAILABLE)
    assert not set(wired_names()) & set(NOT_AVAILABLE)


@pytest.mark.parametrize("gid_name", sorted(NOT_AVAILABLE))
def test_what_cannot_be_analysed_says_why(gid_name: str) -> None:
    ops = MagicMock()
    with pytest.raises(NotImplementedError, match="cannot be analysed: "):
        emit_catalog_material(CatalogMaterial(id=1, gid_name=gid_name), ops)
    assert not _calls(ops)


def test_a_converted_material_emits_exactly_what_the_library_one_does() -> None:
    catalog = CatalogMaterial(
        id=4,
        name="S",
        gid_name="Steel02",
        parameters={
            "yield_stress_fy": 350.0,
            "initial_elastic_tangent_e0": 2e5,
            "strain_hardening_ratio_b": 0.01,
            "parameter_r0": 20.0,
            "parameter_cr1": 0.925,
            "parameter_cr2": 0.15,
        },
    )
    library = Steel02(id=4, name="S", Fy=350.0, E0=2e5, b=0.01, R0=20.0)
    by_catalog, by_library = MagicMock(), MagicMock()
    emit_catalog_material(catalog, by_catalog)
    emit_material(library, by_library)
    assert _calls(by_catalog) == _calls(by_library) != []


def test_the_formulation_picks_its_own_fields() -> None:
    catalog = CatalogMaterial(
        id=2,
        gid_name="Steel01",
        parameters={
            "yield_stress_fy": 500.0,
            "force_fy": 80.0,
            "initial_elastic_tangent_e0": 2e5,
            "initial_stiffness_k": 4000.0,
            "strain_hardening_ratio_b": 0.02,
        },
        options={"formulation": "Force-Deformation"},
    )
    steel = studio_material(catalog)
    assert isinstance(steel, Steel01) and (steel.Fy, steel.E0) == (80.0, 4000.0)


def test_a_missing_value_names_itself() -> None:
    with pytest.raises(CatalogConversionError, match="strain_hardening_ratio_b"):
        studio_material(
            CatalogMaterial(
                id=1,
                gid_name="Steel01",
                parameters={"yield_stress_fy": 1.0, "initial_elastic_tangent_e0": 1.0},
            )
        )


def test_steel02_refuses_what_its_studio_class_would_drop() -> None:
    catalog = CatalogMaterial.from_schema_defaults("Steel02", 1)
    catalog.parameters["isotropic_hardening_parameter_a1"] = 0.1
    with pytest.raises(CatalogConversionError, match="a1"):
        studio_material(catalog)


@pytest.mark.parametrize(
    ("gid_name", "studio_type"),
    [
        ("Concrete01_(Zero_tensile_strength)", "Concrete01"),
        ("Concrete02_(Linear_tension_softening)", "Concrete02"),
        ("Concrete04_(Popovics_concrete)", "Concrete04"),
        ("ConcreteCM", "ConcreteCM"),
        ("Elastic_Perfectly_Plastic", "ElasticPP"),
        ("Elastic_Perfectly_Plastic_with_Gap", "ElasticPPGap"),
        ("Hysteretic", "Hysteretic"),
        ("Reinforcing_steel", "ReinforcingSteel"),
        ("Steel01", "Steel01"),
        ("Steel02", "Steel02"),
        ("Viscous_Damper", "ViscousDamper"),
        ("PySimple1", "PySimple1"),
        ("QzSimple1", "QzSimple1"),
        ("TzSimple1", "TzSimple1"),
        ("Elastic_Isotropic", "ElasticIsotropic"),
        ("Elastic_Orthotropic", "ElasticOrthotropic"),
    ],
)
def test_the_schema_defaults_convert_to_their_studio_material(
    gid_name: str, studio_type: str
) -> None:
    material = studio_material(CatalogMaterial.from_schema_defaults(gid_name, 9, "M"))
    assert material is not None and material.type == studio_type
    assert (material.id, material.name) == (9, "M")


def test_the_soil_curves_map_to_opensees_types() -> None:
    sand = CatalogMaterial.from_schema_defaults("PySimple1", 1)
    sand.options["p_y_backbone_curve"] = "Sand"
    assert studio_material(sand).soilType == 2  # type: ignore[union-attr]
    mosher = CatalogMaterial.from_schema_defaults("TzSimple1", 1)
    mosher.options["t_z_backbone_curve"] = "Mosher_relation"
    assert studio_material(mosher).soilType == 2  # type: ignore[union-attr]


def test_a_gap_length_counts_only_when_activated() -> None:
    damper = CatalogMaterial.from_schema_defaults("Viscous_Damper", 1)
    assert studio_material(damper).LGap == 0.0  # type: ignore[union-attr]
    damper.parameters["activate_gap_length"] = 1.0
    assert studio_material(damper).LGap == pytest.approx(0.05)  # type: ignore[union-attr]


# ─────────────────────────── wrappers ───────────────────────────
def _parallel(*names: str) -> CatalogMaterial:
    options: dict[str, str] = {}
    for i, name in enumerate(names, start=1):
        options[f"activate_{('1st', '2nd', '3rd')[i - 1]}_material"] = "1"
        options[f"material_{i}"] = name
    return CatalogMaterial(id=10, name="P", gid_name="Parallel", options=options)


def test_a_wrapper_finds_its_materials_by_name_or_id_and_comes_after_them() -> None:
    springs = [ElasticUniaxial(id=1, name="soft", E=1.0), ElasticUniaxial(id=2, name="hard", E=9.0)]
    parallel = _parallel("hard", "1")
    converted = studio_material(parallel, springs)
    assert converted.material_ids == [2, 1] and converted.factors == [1.0, 1.0]  # type: ignore[union-attr]
    order = materials_in_emission_order([parallel, *springs])
    assert [m.id for m in order] == [2, 1, 10]
    assert material_reference_problems([parallel, *springs]) == []


def test_a_wrapper_of_an_unknown_material_is_reported() -> None:
    springs = [ElasticUniaxial(id=1, name="soft", E=1.0)]
    parallel = _parallel("soft", "missing")
    with pytest.raises(CatalogConversionError, match="'missing'"):
        studio_material(parallel, springs)
    assert any("'missing'" in p for p in material_reference_problems([parallel, *springs]))


def test_min_max_wraps_the_material_of_its_formulation() -> None:
    springs = [ElasticUniaxial(id=3, name="spring", E=1.0)]
    minmax = CatalogMaterial(
        id=4,
        gid_name="MinMax",
        parameters={"minimum_deformation": -0.1, "maximum_deformation": 0.2},
        options={
            "formulation": "Force-Deformation",
            "material_for_defining_force_deformation_behaviour": "spring",
        },
    )
    converted = studio_material(minmax, springs)
    assert (converted.material_id, converted.min_strain, converted.max_strain) == (3, -0.1, 0.2)  # type: ignore[union-attr]


# ─────────────────────────── direct signatures ───────────────────────────
def test_hyperbolic_gap_signature() -> None:
    ops = MagicMock()
    emit_catalog_material(CatalogMaterial.from_schema_defaults("Hyperbolic_Gap", 3), ops)
    ops.uniaxialMaterial.assert_called_once_with(
        "HyperbolicGapMaterial", 3, 20300.0, 20300.0, 0.7, -326.0, -2.54
    )


def test_bond_sp01_only_in_kip_inch() -> None:
    bond = CatalogMaterial.from_schema_defaults("BondSP01", 3)
    ops = MagicMock()
    emit_catalog_material(bond, ops, CatalogContext(units=UnitSystem.US_IN_KIP))
    ops.uniaxialMaterial.assert_called_once_with("Bond_SP01", 3, 500.0, 1.0, 675.0, 2.0, 0.4, 0.5)
    with pytest.raises(ValueError, match="ksi and inches"):
        emit_catalog_material(bond, MagicMock(), CatalogContext(units=UnitSystem.SI_M_KN))


@pytest.mark.parametrize(
    ("ndm", "nd", "contact"), [(2, 2, "ContactMaterial2D"), (3, 3, "ContactMaterial3D")]
)
def test_nd_soil_and_contact_signatures_follow_the_model_dimension(
    ndm: int, nd: int, contact: str
) -> None:
    context = CatalogContext(ndm=ndm)
    ops = MagicMock()
    emit_catalog_material(
        CatalogMaterial.from_schema_defaults("PressureIndependMultiYield", 5), ops, context
    )
    ops.nDMaterial.assert_called_once_with(
        "PressureIndependMultiYield", 5, nd, 1.5, 60.0, 300.0, 37.0, 0.1, 0.0, 100.0, 0.0, 20
    )
    ops = MagicMock()
    emit_catalog_material(
        CatalogMaterial.from_schema_defaults("PressureDependMultiYield02", 6), ops, context
    )
    args = ops.nDMaterial.call_args.args
    # contrac1 contrac3 dilat1 dilat3, then the surfaces, then contrac2 dilat2 liq1 liq2.
    assert args[:3] == ("PressureDependMultiYield02", 6, nd)
    assert args[11:20] == (0.87, 0.18, 0.0, 0.0, 20, 5.0, 0.0, 10.0, 0.02)
    ops = MagicMock()
    emit_catalog_material(CatalogMaterial.from_schema_defaults("Contact", 7), ops, context)
    ops.nDMaterial.assert_called_once_with(contact, 7, 0.1, 1000.0, 0.0, 0.0)


def test_a_staged_plastic_soil_is_refused_not_run_elastic() -> None:
    soil = CatalogMaterial.from_schema_defaults("PressureDependMultiYield", 1)
    soil.parameters["activate_plastic_response"] = 1.0
    with pytest.raises(ValueError, match="updateMaterialStage"):
        emit_catalog_material(soil, MagicMock())


def test_every_conversion_is_registered_once() -> None:
    assert len(CONVERSIONS) == 24
