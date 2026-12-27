"""A mesh of any outline solves like the plate it stands for.

* A clamped circular plate under a uniform pressure: ``w = q a⁴ / (64 D)`` at
  the centre and ``M = q a² (1 + ν) / 16`` (Timoshenko), on a mesh that mixes
  quadrilaterals and triangles.
* An L-shaped slab with an opening: the reactions are the load on its net area.
"""

from __future__ import annotations

import math

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import (
    ElasticMembranePlateSection,
    LinearTimeSeries,
    PlainLoadPattern,
    Project,
    StaticCase,
)
from opensees_studio.core.loads import SurfaceLoad
from opensees_studio.core.slab_outline import SlabOutline, circle, plan_slab, rectangle
from opensees_studio.services.opensees_runner import OpenSeesRunner

E, NU, H, Q = 25e9, 0.2, 0.2, 10e3
FIXED = (True,) * 6


def _solve(slab: SlabOutline, held, tmp_path):  # type: ignore[no-untyped-def]
    project = Project(ndm=3, ndf=6)
    project.sections.append(ElasticMembranePlateSection(id=1, E=E, nu=NU, h=H))
    plan = plan_slab(project, slab)
    project.nodes += [
        n.model_copy(update={"restraint": FIXED}) if held(*n.coords[:2]) else n
        for n in plan.mesh.new_nodes
    ]
    project.elements += plan.mesh.new_elements
    project.time_series.append(LinearTimeSeries(id=1))
    project.load_patterns.append(
        PlainLoadPattern(
            id=1,
            time_series_id=1,
            surface_loads=[SurfaceLoad(element_id=i, value=-Q) for i in plan.element_ids],
        )
    )
    project.analyses.append(StaticCase(id=1, name="q", pattern_ids=[1]))
    return project, plan, OpenSeesRunner(project).run(project.analyses[0], results_dir=tmp_path)


def test_a_clamped_circular_plate(tmp_path) -> None:  # type: ignore[no-untyped-def]
    radius = 4.0
    ring = tuple(
        (radius * math.cos(2 * math.pi * k / 64), radius * math.sin(2 * math.pi * k / 64))
        for k in range(64)
    )
    slab = SlabOutline(0.0, ring, 1, 0.4, formulation="ShellDKGQ")
    project, plan, results = _solve(slab, lambda x, y: math.hypot(x, y) > 0.999 * radius, tmp_path)
    assert plan.triangles > 0
    centre = min(project.nodes, key=lambda n: math.hypot(*n.coords[:2]))
    r = math.hypot(*centre.coords[:2])
    rigidity = E * H**3 / (12.0 * (1.0 - NU**2))
    expected = -Q * (radius**2 - r**2) ** 2 / (64.0 * rigidity)
    assert results.node_disp[centre.id][-1][2] == pytest.approx(expected, rel=0.015)
    moments = [
        abs(results.element_stresses[e.id][-1][3])
        for e in project.elements
        if max(math.hypot(*project.node(n).coords[:2]) for n in e.nodes) < 0.8
    ]
    assert sum(moments) / len(moments) == pytest.approx(Q * radius**2 * (1 + NU) / 16.0, rel=0.04)


def test_the_reactions_carry_the_net_area(tmp_path) -> None:  # type: ignore[no-untyped-def]
    slab = SlabOutline(
        0.0,
        ((0.0, 0.0), (9.0, 0.0), (9.0, 4.0), (5.0, 4.0), (5.0, 8.0), (0.0, 8.0)),
        1,
        0.5,
        openings=(tuple(rectangle((2.0, 2.0), 1.2, 1.0)), tuple(circle((2.5, 6.0), 1.0, 0.5))),
    )
    _project, _plan, results = _solve(slab, lambda x, y: y < 1e-9 or y > 7.999, tmp_path)
    total = sum(float(row[-1][2]) for row in results.node_reaction.values())
    assert slab.area == pytest.approx(9 * 4 + 5 * 4 - 1.2 - math.pi / 4)
    assert total == pytest.approx(Q * slab.area, rel=1e-6)
