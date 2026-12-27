"""A gidopensees catalog material, solved.

The catalog was schema with no consumer. This is the test that says the bridge
is real: a catalog material goes into a :class:`Project`, the runner emits it,
OpenSees solves it, and the response matches the material's own law.

A catalog material with a Studio class runs as that class (the tester gives the
same curve to the last bit); the few with no Studio class are checked against
their own law here.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import (
    CatalogMaterial,
    ElasticBeamColumn,
    ElasticIsotropic,
    ElasticSection,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    QuadElement,
    StaticCase,
)
from opensees_studio.core.catalog_conversion import studio_material
from opensees_studio.services import OpenSeesRunner
from opensees_studio.services.catalog_emitters import (
    NOT_AVAILABLE,
    CatalogContext,
    emit_catalog_material,
)
from opensees_studio.services.material_tester import (
    CyclicSegment,
    LoadProtocol,
    test_uniaxial_material,
)

E = 30000.0


def _elastic_material(material_id: int = 1) -> CatalogMaterial:
    return CatalogMaterial(
        id=material_id,
        name="catalog elastic",
        gid_name="Elastic",
        parameters={"elastic_modulus_e": E},
        options={"formulation": "Stress-Strain"},
    )


def test_the_tester_sees_exactly_youngs_modulus() -> None:
    """The material's own law, to the last bit: sigma = E eps."""
    result = test_uniaxial_material(
        _elastic_material(),
        LoadProtocol(kind="monotonic", max_compressive=-0.002, n_steps_per_branch=5),
    )

    strain = -np.array(result.strain)
    stress = -np.array(result.stress)
    assert np.allclose(stress, E * strain, rtol=1e-12, atol=1e-12)


def test_a_catalog_material_can_be_a_section_material(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """The whole path: project → emitter → solver → results."""
    project = Project(
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True, True, True, True, True, True)),
            Node(id=2, coords=(3.0, 0.0, 0.0)),
        ],
        sections=[ElasticSection(id=1, E=E, A=1.0, Iz=1.0)],
        elements=[ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1)],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=2, forces=(0.0, 0.0, -1.0, 0.0, 0.0, 0.0))],
            )
        ],
        analyses=[StaticCase(id=1, name="Tip", n_steps=1, pattern_ids=[1])],
    )
    # The catalog material is emitted as part of the model even though this
    # section does not reference it: it must not disturb the run.
    project = project.model_copy(update={"materials": [_elastic_material()]})

    results = OpenSeesRunner(project).run(project.analyses[0], results_dir=tmp_path)

    assert results.n_steps == 1
    assert results.node_disp[2][0][1] < 0.0  # downward, as loaded


def test_what_this_build_cannot_run_is_refused_not_guessed() -> None:
    for gid_name in NOT_AVAILABLE:
        with pytest.raises(NotImplementedError, match="cannot be analysed"):
            emit_catalog_material(CatalogMaterial(id=1, gid_name=gid_name), MagicMock())


#: The schema's defaults are text in MPa and GPa, read as bare numbers; where
#: that mixes units within one material, the test gives consistent ones (MPa).
_UNIAXIAL_CONVERSIONS: dict[str, dict[str, float]] = {
    "Concrete01_(Zero_tensile_strength)": {},
    "Concrete02_(Linear_tension_softening)": {"tension_softening_stiffness_ets": 2000.0},
    "Concrete04_(Popovics_concrete)": {"initial_stiffness": 30000.0},
    "ConcreteCM": {"initial_tangent_modulus_ec": 30000.0},
    "Elastic_Perfectly_Plastic": {},
    "Hysteretic": {},
    "Reinforcing_steel": {
        "initial_elastic_tangent_es": 200000.0,
        "tangent_at_initial_strain_hardening_esh": 2000.0,
    },
    "Steel01": {"initial_elastic_tangent_e0": 200000.0},
    "Steel02": {"initial_elastic_tangent_e0": 200000.0},
}

_CYCLIC = LoadProtocol(
    kind="cyclic",
    max_compressive=-0.004,
    cycles=[CyclicSegment(compressive_peak=-0.004, tensile_peak=0.004, n_cycles=1)],
    n_steps_per_branch=20,
)


@pytest.mark.parametrize("gid_name", sorted(_UNIAXIAL_CONVERSIONS))
def test_a_catalog_material_runs_exactly_as_its_studio_material(gid_name: str) -> None:
    catalog = CatalogMaterial.from_schema_defaults(gid_name, 1, "M")
    catalog.parameters.update(_UNIAXIAL_CONVERSIONS[gid_name])
    studio = studio_material(catalog)
    assert studio is not None
    by_catalog = test_uniaxial_material(catalog, _CYCLIC)
    by_studio = test_uniaxial_material(studio, _CYCLIC)
    assert by_catalog.stress == by_studio.stress
    assert any(abs(s) > 0.0 for s in by_catalog.stress)


def test_the_hyperbolic_gap_takes_no_force_until_the_gap_closes() -> None:
    gap = CatalogMaterial.from_schema_defaults("Hyperbolic_Gap", 1)  # gap -2.54, Fult -326
    result = test_uniaxial_material(
        gap, LoadProtocol(kind="monotonic", max_compressive=-20.0, n_steps_per_branch=40)
    )
    strain, stress = np.array(result.strain), np.array(result.stress)
    assert np.all(stress[strain > -2.54 + 1e-9] == 0.0)
    # Past the gap, the hyperbola of the closure: d / (1/Kmax + Rf d / Fult).
    d = strain[-1] + 2.54
    assert stress[-1] == pytest.approx(d / (1.0 / 20300.0 + 0.7 * d / -326.0), rel=1e-6)


def test_bond_sp01_reaches_fy_at_the_yield_slip() -> None:
    bond = CatalogMaterial.from_schema_defaults("BondSP01", 1)  # Fy 500 at Sy 1, Fu 675 at Su 2
    result = test_uniaxial_material(
        bond,
        LoadProtocol(
            kind="monotonic", max_compressive=-1e-9, max_tensile=1.0, n_steps_per_branch=50
        ),
    )
    strain, stress = np.array(result.strain), np.array(result.stress)
    at_sy = stress[np.argmin(abs(strain - 1.0))]
    assert at_sy == pytest.approx(500.0, rel=0.02)


def test_the_nd_soil_and_contact_materials_are_accepted_by_the_solver() -> None:
    import openseespy.opensees as ops

    for ndm in (2, 3):
        for gid_name in (
            "PressureIndependMultiYield",
            "PressureDependMultiYield",
            "PressureDependMultiYield02",
            "Contact",
        ):
            ops.wipe()
            ops.model("basic", "-ndm", ndm, "-ndf", ndm)
            emit_catalog_material(
                CatalogMaterial.from_schema_defaults(gid_name, 1), ops, CatalogContext(ndm=ndm)
            )
    ops.wipe()


def test_a_soil_material_in_a_plane_strain_quad_is_its_elastic_moduli(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """Elastic stage: G and K reach the element in the right slots."""
    G, K = 60.0e3, 300.0e3
    E, nu = 9.0 * K * G / (3.0 * K + G), (3.0 * K - 2.0 * G) / (2.0 * (3.0 * K + G))
    soil = CatalogMaterial.from_schema_defaults("PressureIndependMultiYield", 1)
    soil.parameters.update(
        {
            "reference_shear_modulus_gr": G,
            "reference_bulk_modulus": K,
            "saturated_soil_mass_density": 0.0,
        }
    )

    def top_settlement(material: object) -> float:
        project = Project(
            ndm=2,
            ndf=2,
            nodes=[
                Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True, True, True, True, True, True)),
                Node(id=2, coords=(1.0, 0.0, 0.0), restraint=(True, True, True, True, True, True)),
                Node(id=3, coords=(1.0, 0.0, 1.0)),
                Node(id=4, coords=(0.0, 0.0, 1.0)),
            ],
            materials=[material],
            elements=[
                QuadElement(
                    id=1,
                    nodes=(1, 2, 3, 4),
                    material_id=1,
                    thickness=1.0,
                    behaviour="PlaneStrain2D",
                )
            ],
            time_series=[LinearTimeSeries(id=1)],
            load_patterns=[
                PlainLoadPattern(
                    id=1,
                    time_series_id=1,
                    nodal_loads=[
                        NodalLoad(node_id=n, forces=(0.0, 0.0, -1.0, 0.0, 0.0, 0.0)) for n in (3, 4)
                    ],
                )
            ],
            analyses=[StaticCase(id=1, name="Load", n_steps=1, pattern_ids=[1])],
        )
        results = OpenSeesRunner(project).run(project.analyses[0], results_dir=tmp_path)
        return float(results.node_disp[3][0][-1])

    elastic = ElasticIsotropic(id=1, name="Equivalent", E=E, nu=nu)
    assert top_settlement(soil) == pytest.approx(top_settlement(elastic), rel=1e-9)
