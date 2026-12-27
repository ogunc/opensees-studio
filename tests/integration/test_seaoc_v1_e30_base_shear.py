"""SEAOC 2012 IBC SSDM Vol. 1, Design Example 30 (seismic base shear): the program against the manual.

The book values are the manual's (page numbers of Vol. 1), asserted with the
manual's rounding as tolerance.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.equivalent_lateral import equivalent_lateral_forces
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


@pytest.fixture(scope="module")
def project():  # type: ignore[no-untyped-def]
    return load_project(EXAMPLES / "seaoc_v1_e30_base_shear.osmodel")


def test_period_cs_and_base_shear(project) -> None:  # type: ignore[no-untyped-def]
    from examples.seaoc_v1_e30_base_shear import elf_parameters

    p = elf_parameters(project)
    assert p.period == pytest.approx(0.74, abs=0.005)  # Eq. 12.8-7, p. 81
    result = equivalent_lateral_forces(project, 0, p)
    assert result.total_weight == pytest.approx(1626.0, abs=0.01)
    assert result.coefficient == pytest.approx(0.047, abs=5e-4)  # Eq. 12.8-3 governs, p. 81
    assert "12.8-3" in result.notes[0]
    assert result.base_shear == pytest.approx(76.4, abs=0.0005 * 1626.0)  # p. 82, Cs rounded


def test_cs_limits(project) -> None:  # type: ignore[no-untyped-def]
    """Eq. 12.8-2 gives 0.0562 and Eq. 12.8-5 0.0198 (p. 81)."""
    from dataclasses import replace

    from examples.seaoc_v1_e30_base_shear import elf_parameters

    p = elf_parameters(project)
    short = equivalent_lateral_forces(project, 0, replace(p, period=0.1))
    assert short.coefficient == pytest.approx(0.0562, abs=1e-4)  # 0.05625
    floor = equivalent_lateral_forces(project, 0, replace(p, period=7.9))
    assert floor.coefficient == pytest.approx(0.0198, abs=5e-5)


def test_the_analysis_carries_the_base_shear(project) -> None:  # type: ignore[no-untyped-def]
    result = OpenSeesRunner(project).run(project.analyses[0])
    base = next(n.id for n in project.nodes if n.name == "Base")
    assert -float(result.node_reaction[base][-1][0]) == pytest.approx(76.4, abs=0.8)
