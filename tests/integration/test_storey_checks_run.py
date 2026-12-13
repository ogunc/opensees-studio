"""Per-storey seismic checks on solved models.

* A three-storey frame with rigid diaphragms whose columns on the line y = 0
  are far stiffer than those on y = 6: the ELF cases with ±e must show the
  torsional irregularity, and Ax must be (δmax / 1.2 δavg)² of the corner
  displacements.
* The NSCM and RNC-07 versions of Ejemplo III: the spectrum scaling of the
  checks gives the factors and the 0.8 a W0 / (Ω Q') the examples state.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    RigidDiaphragm,
    StaticCase,
    Storey,
)
from opensees_studio.core.equivalent_lateral import (
    ElfParameters,
    equivalent_lateral_forces,
    nodal_forces,
)
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.storey_checks import storey_checks

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
FIXED = (True,) * 6
PLAN = ((0.0, 0.0), (5.0, 0.0), (10.0, 0.0), (0.0, 6.0), (5.0, 6.0), (10.0, 6.0))
STIFF = ElasticSection(id=1, E=3e10, A=0.36, Iz=1.08e-2, Iy=1.08e-2, G=1.2e10, J=1e-2)
SOFT = ElasticSection(id=2, E=3e10, A=0.04, Iz=1.33e-4, Iy=1.33e-4, G=1.2e10, J=2e-4)
BEAM = ElasticSection(id=3, E=3e10, A=0.12, Iz=1.6e-3, Iy=1.6e-3, G=1.2e10, J=1e-3)


def _asymmetric() -> Project:
    nodes = [
        Node(id=10 * k + j + 1, coords=(x, y, 3.0 * k), restraint=FIXED if k == 0 else (False,) * 6)
        for k in range(4)
        for j, (x, y) in enumerate(PLAN)
    ]
    elements: list[ElasticBeamColumn] = []

    def add(a: int, b: int, section: int) -> None:
        elements.append(ElasticBeamColumn(id=len(elements) + 1, nodes=(a, b), section_id=section))

    for k in range(1, 4):
        for j, (_x, y) in enumerate(PLAN):
            add(10 * (k - 1) + j + 1, 10 * k + j + 1, 1 if y == 0.0 else 2)
        for a, b in ((1, 2), (2, 3), (4, 5), (5, 6)):
            add(10 * k + a, 10 * k + b, 3)
        for a, b in ((1, 4), (2, 5), (3, 6)):
            add(10 * k + a, 10 * k + b, 3)
    project = Project(
        ndm=3,
        ndf=6,
        nodes=nodes,
        sections=[STIFF, SOFT, BEAM],
        elements=elements,
        storeys=[Storey(id=k, name=f"S{k}", elevation=3.0 * k) for k in (1, 2, 3)],
        time_series=[LinearTimeSeries(id=1)],
    )
    for k in (1, 2, 3):
        retained = 100 + k
        project.nodes.append(
            Node(id=retained, coords=(5.0, 3.0, 3.0 * k), mass=(20.0, 20.0, 0.0, 0.0, 0.0, 227.0))
        )
        project.diaphragms.append(
            RigidDiaphragm(
                id=k,
                perp_dirn=3,
                retained_node=retained,
                constrained_nodes=tuple(10 * k + j + 1 for j in range(6)),
            )
        )
    params = ElfParameters(code="asce7_16", period=0.4, sds=1.0, sd1=0.6, r=8.0)
    elf = equivalent_lateral_forces(project, 0, params)
    for pid, (name, sign) in enumerate((("EQ X", 0), ("EQ X +e", 1), ("EQ X -e", -1)), start=1):
        loads = nodal_forces(project, elf, eccentricity_sign=sign, ratio=0.05)
        project.load_patterns.append(
            PlainLoadPattern(
                id=pid,
                name=name,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=n, forces=f) for n, f in sorted(loads.items())],
            )
        )
        project.analyses.append(StaticCase(id=pid, name=name, pattern_ids=[pid]))
    return project


def _run(project: Project, tmp_path: Path) -> dict[int, object]:
    runner = OpenSeesRunner(project)
    return {
        case.id: runner.run(case, results_dir=tmp_path)
        for case in project.analyses
        if case.type in ("Static", "ResponseSpectrum")
    }


def test_the_torsional_irregularity_of_an_asymmetric_frame_is_found(tmp_path: Path) -> None:
    project = _asymmetric()
    results = _run(project, tmp_path)
    checks = storey_checks(project, results)
    assert checks is not None and checks.settings.code == "asce7_16"
    (x,) = checks.directions
    assert x.elf_case == "EQ X"
    assert all({"H1a", "H1b"} & set(row.irregularities) for row in x.rows)
    # Ax by hand: the corner displacements of the worse ±e case, at each floor.
    for k, row in enumerate(x.rows, start=1):
        worst = 0.0
        for case_id in (2, 3):
            disp = results[case_id].node_disp  # type: ignore[attr-defined]
            ends = [abs(float(disp[10 * k + j][-1][0])) for j in (1, 4)]
            worst = max(worst, max(ends) / (sum(ends) / 2.0))
        assert row.ax == pytest.approx(min(max((worst / 1.2) ** 2, 1.0), 3.0), rel=1e-9)
        assert row.ax > 1.0
    # The base shear and the storey shears are the ELF ones.
    assert x.base_shear == pytest.approx(x.rows[0].shear, rel=1e-9)
    assert x.redundancy == 1.3


@pytest.mark.parametrize(
    ("stem", "factors", "target"),
    [
        # NSCM Ec. 8.2-14: Vb / Vt; the example carries 1.231 and 1.203.
        ("nscm_ejemplo_iii", {"X": 1.231, "Y": 1.203}, 68.1),
        # RNC-07 Art. 33 a: 0.8 a W0 / (Ω Q') = 124.7 t, below Vt: no scaling.
        ("rnc07_ejemplo_iii", {"X": 1.0, "Y": 1.0}, 124.7),
    ],
)
def test_the_examples_carry_the_scale_factor_the_check_asks_for(
    stem: str, factors: dict[str, float], target: float, tmp_path: Path
) -> None:
    project = load_project(EXAMPLES / f"{stem}.osmodel")
    checks = storey_checks(project, _run(project, tmp_path))
    assert checks is not None
    tonf = 9806.65
    for scale in checks.scales:
        assert scale.target / tonf == pytest.approx(target, abs=0.05)
        assert scale.ok
        assert scale.needed == pytest.approx(factors[scale.axis], abs=0.003)
    for direction in checks.directions:
        assert not direction.irregular
        assert max(r.theta for r in direction.rows) < 0.1
        assert np.isfinite([r.stiffness for r in direction.rows]).all()
