"""Solids and soil (#450): a soil column under its own weight.

The verification problem: a column of soil on a fixed base, its sides on
rollers (no lateral strain), loaded by its own weight. The settlement at depth
z below the top of a layer of height H is ``γ (H² - (H - d)²) / (2 M)``, d the
height above the base, ``M = E (1 - ν) / ((1 + ν)(1 - 2ν))`` the constrained
modulus; at the top ``γ H² / (2 M)``. Linear elements with a consistent body
force give it exactly at the joints.
"""

from __future__ import annotations

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import (
    CatalogMaterial,
    ElasticIsotropic,
    LinearTimeSeries,
    PlainLoadPattern,
    Project,
    StaticCase,
)
from opensees_studio.core.soil_block import SoilBlockSpec, plan_soil_block
from opensees_studio.core.units import UnitSystem, gravity
from opensees_studio.services import OpenSeesRunner


def _run(spec: SoilBlockSpec, material: object | None, tmp_path, ndm: int = 3):  # type: ignore[no-untyped-def]
    plan = plan_soil_block(spec, UnitSystem.SI_M_N, material=material)  # type: ignore[arg-type]
    soil = plan.material or material
    project = Project(
        ndm=ndm,
        ndf=ndm,
        nodes=plan.nodes,
        materials=[soil],
        elements=plan.elements,
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[PlainLoadPattern(id=1, time_series_id=1)],
        analyses=[StaticCase(id=1, name="Self weight", n_steps=1, pattern_ids=[1])],
    )
    results = OpenSeesRunner(project).run(project.analyses[0], results_dir=tmp_path)
    return plan, results


def _closed_form(e: float, nu: float, rho: float, depth: float, height: float) -> float:
    M = e * (1 - nu) / ((1 + nu) * (1 - 2 * nu))
    gamma = rho * gravity(UnitSystem.SI_M_N)
    return gamma * (depth**2 - (depth - height) ** 2) / (2 * M)


@pytest.mark.parametrize("variant", ["stdBrick", "bbarBrick", "SSPbrick"])
def test_soil_column_settles_as_the_closed_form(variant: str, tmp_path) -> None:  # type: ignore[no-untyped-def]
    spec = SoilBlockSpec(length_x=1.0, length_y=1.0, depth=10.0, nx=1, ny=1, nz=10, variant=variant)
    plan, results = _run(spec, None, tmp_path)
    soil = plan.material
    assert soil is not None
    for node in plan.nodes:
        height = node.coords[2] + spec.depth
        uz = float(results.node_disp[node.id][-1][2])
        expected = -_closed_form(soil.E, soil.nu, soil.rho, spec.depth, height)
        assert uz == pytest.approx(expected, rel=1e-6, abs=1e-12)
        assert abs(float(results.node_disp[node.id][-1][0])) < 1e-12


def test_a_multi_yield_soil_in_its_elastic_stage_is_its_moduli(tmp_path) -> None:  # type: ignore[no-untyped-def]
    G, K = 2.0e7, 5.0e7
    E, nu = 9 * K * G / (3 * K + G), (3 * K - 2 * G) / (2 * (3 * K + G))
    soil = CatalogMaterial.from_schema_defaults("PressureIndependMultiYield", 1)
    soil.parameters.update(
        {
            "reference_shear_modulus_gr": G,
            "reference_bulk_modulus": K,
            "saturated_soil_mass_density": 1.8,  # project mass per volume: t/m³ in kN, m
        }
    )
    spec = SoilBlockSpec(length_x=1.0, length_y=1.0, depth=6.0, nx=1, ny=1, nz=6, gravity=False)
    # The catalog material has no ``rho`` attribute the planner reads: body force by hand.
    plan = plan_soil_block(spec, UnitSystem.SI_M_N, material=ElasticIsotropic(id=1, E=E, nu=nu))
    for el in plan.elements:
        el.b3 = -18.0e3
    elastic = ElasticIsotropic(id=1, E=E, nu=nu)

    def settle(material: object, sub: str) -> float:
        project = Project(
            ndm=3,
            ndf=3,
            nodes=plan.nodes,
            materials=[material],
            elements=plan.elements,
            time_series=[LinearTimeSeries(id=1)],
            load_patterns=[PlainLoadPattern(id=1, time_series_id=1)],
            analyses=[StaticCase(id=1, name="Weight", n_steps=1, pattern_ids=[1])],
        )
        out = tmp_path / sub
        out.mkdir()
        results = OpenSeesRunner(project).run(project.analyses[0], results_dir=out)
        return float(results.node_disp[plan.nodes[-1].id][-1][2])

    top = settle(soil, "pimy")
    assert top == pytest.approx(settle(elastic, "elastic"), rel=1e-9)
    M = K + 4 * G / 3
    assert top == pytest.approx(-18.0e3 * 6.0**2 / (2 * M), rel=1e-6)


def test_plane_strain_soil_column_in_2d(tmp_path) -> None:  # type: ignore[no-untyped-def]
    spec = SoilBlockSpec(length_x=1.0, depth=8.0, nx=1, ny=0, nz=8)
    plan, results = _run(spec, None, tmp_path, ndm=2)
    soil = plan.material
    assert soil is not None
    top = max(plan.nodes, key=lambda n: n.coords[2])
    uz = float(results.node_disp[top.id][-1][1])  # OpenSees order (Ux, Uz) in 2D
    expected = -_closed_form(soil.E, soil.nu, soil.rho, spec.depth, spec.depth)
    assert uz == pytest.approx(expected, rel=1e-6)


def test_tri31_column_matches_the_quads(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core import Tri31Element

    spec = SoilBlockSpec(length_x=1.0, depth=4.0, nx=1, ny=0, nz=4)
    plan, quad_results = _run(spec, None, tmp_path, ndm=2)
    soil = plan.material
    assert soil is not None
    triangles = []
    for el in plan.elements:
        a, b, c, d = el.nodes
        triangles.append(
            Tri31Element(
                id=2 * el.id - 1, nodes=(a, b, c), thickness=1.0, material_id=soil.id, b2=el.b2
            )
        )
        triangles.append(
            Tri31Element(
                id=2 * el.id, nodes=(a, c, d), thickness=1.0, material_id=soil.id, b2=el.b2
            )
        )
    project = Project(
        ndm=2,
        ndf=2,
        nodes=plan.nodes,
        materials=[soil],
        elements=triangles,
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[PlainLoadPattern(id=1, time_series_id=1)],
        analyses=[StaticCase(id=1, name="Self weight", n_steps=1, pattern_ids=[1])],
    )
    out = tmp_path / "t"
    out.mkdir()
    results = OpenSeesRunner(project).run(project.analyses[0], results_dir=out)
    top = max(plan.nodes, key=lambda n: n.coords[2])
    expected = -_closed_form(soil.E, soil.nu, soil.rho, spec.depth, spec.depth)
    # Constant-strain triangles cut on the diagonal do not reduce to a bar as
    # the quads do: the top settles within 2 % of the closed form on 4 layers.
    assert float(results.node_disp[top.id][-1][1]) == pytest.approx(expected, rel=0.02)
    assert float(quad_results.node_disp[top.id][-1][1]) == pytest.approx(expected, rel=1e-6)


def test_the_analysis_cli_runs_a_soil_block(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import json
    import subprocess
    import sys

    from opensees_studio.services import save_project

    spec = SoilBlockSpec(
        length_x=4.0, length_y=4.0, depth=4.0, nx=2, ny=2, nz=2, variant="SSPbrick"
    )
    plan = plan_soil_block(spec, UnitSystem.SI_M_N)
    project = Project(
        ndm=3,
        ndf=3,
        nodes=plan.nodes,
        materials=[plan.material],
        elements=plan.elements,
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[PlainLoadPattern(id=1, time_series_id=1)],
        analyses=[StaticCase(id=1, name="Self weight", n_steps=1, pattern_ids=[1])],
    )
    path = save_project(project, tmp_path / "soil.osmodel")
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "opensees_studio.run",
            "--project",
            str(path),
            "--cases",
            "1",
            "--out",
            str(tmp_path / "out"),
        ],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    kinds = [json.loads(line)["type"] for line in proc.stdout.splitlines() if line.strip()]
    assert "case_finished" in kinds
