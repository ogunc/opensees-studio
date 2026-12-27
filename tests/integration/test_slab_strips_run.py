"""Strip moments integrated from a shell model, against statics.

A plate spanning one way (pinned on x = 0 and x = L, free on the long sides)
under a uniform pressure carries ``q b L² / 8`` at midspan whatever Poisson's
ratio does across it: the full-width strip must give it. Half the mesh is
numbered the other way round (local axes rotated, normal down), which the
integration must not notice.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import (
    LinearTimeSeries,
    Node,
    PlainLoadPattern,
    Project,
    StaticCase,
)
from opensees_studio.core.geometry.elements import ShellMITC4Element
from opensees_studio.core.loads import SurfaceLoad
from opensees_studio.core.sections import ElasticMembranePlateSection
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.slab_strips import Strip, strip_moments

L, B, Q = 6.0, 2.0, -5.0e3  # m, m, N/m² (downwards)
NX, NY = 12, 4


def _plate() -> Project:
    nodes = []
    for j in range(NY + 1):
        for i in range(NX + 1):
            restraint = (True, True, True, False, False, False) if i in (0, NX) else (False,) * 6
            if i == 0 and j == 0:
                restraint = (True, True, True, True, False, True)
            nodes.append(
                Node(
                    id=j * (NX + 1) + i + 1,
                    coords=(L * i / NX, B * j / NY, 3.0),
                    restraint=restraint,
                )
            )
    elements = []
    for j in range(NY):
        for i in range(NX):
            n1 = j * (NX + 1) + i + 1
            quad = (n1, n1 + 1, n1 + NX + 2, n1 + NX + 1)
            if i >= NX // 2:
                quad = (quad[1], quad[0], quad[3], quad[2])  # mirrored: normal down
            elements.append(ShellMITC4Element(id=j * NX + i + 1, nodes=quad, section_id=1))
    return Project(
        ndm=3,
        ndf=6,
        nodes=nodes,
        elements=elements,
        sections=[ElasticMembranePlateSection(id=1, E=30e9, nu=0.2, h=0.2)],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                surface_loads=[SurfaceLoad(element_id=e.id, value=Q) for e in elements],
            )
        ],
        analyses=[StaticCase(id=1, name="Q", pattern_ids=[1])],
    )


def test_the_full_width_strip_carries_the_beam_moment(tmp_path: Path) -> None:
    project = _plate()
    results = OpenSeesRunner(project).run(project.analyses[0], results_dir=tmp_path)
    strip = Strip("S1", (0.0, B / 2.0), (L, B / 2.0), B / 2.0, B / 2.0, 3.0)
    moments = dict(strip_moments(project, results, strip, stations=NX + 1))
    expected = -Q * B * L**2 / 8.0
    # Element means: the cut at midspan lies on the mesh line between two columns
    # of elements whose centres are at L/2 ± L/24, where the moment is 1.2 % less.
    beam = lambda x: -Q * B * x * (L - x) / 2.0  # noqa: E731
    assert moments[L / 2.0] == pytest.approx(beam(L / 2.0 - L / (2 * NX)), rel=0.02)
    assert moments[L / 2.0] == pytest.approx(expected, rel=0.03)
    assert moments[L / 2.0] > 0.0  # sagging
    # A strip along the span on half the width takes half.
    half = Strip("S2", (0.0, B / 2.0), (L, B / 2.0), B / 2.0, 0.0, 3.0)
    assert dict(strip_moments(project, results, half, stations=NX + 1))[L / 2.0] == pytest.approx(
        moments[L / 2.0] / 2.0, rel=0.02
    )
