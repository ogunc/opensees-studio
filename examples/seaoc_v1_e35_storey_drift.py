"""SEAOC 2012 IBC Structural/Seismic Design Manual, Vol. 1, Design Example 35: storey drift.

Run from the repository root:

    python examples/seaoc_v1_e35_storey_drift.py

Produces ``examples/seaoc_v1_e35_storey_drift.osmodel``: a four-storey 2D
stick of the example's special moment frame building whose elastic
displacements under the equivalent lateral forces are the example's δxe, so
Design → Storey Drift (Cd / Ie = 5.5, limit 0.025 h) and the storey checks run
on them. ``docs/validation/seaoc.md`` has the comparison and
``tests/integration/test_seaoc_v1_e35_storey_drift.py`` checks it. Only
numbers and page references of the manual are reproduced here.

**The example** (pp. 100-102). Four storeys of 12 ft, steel SMF, Risk
Category II, SDC D, Ie = 1.0, Cd = 5.5, T = 0.60 s, no torsional irregularity.
Elastic displacements at the centre of mass δxe = 0.30, 0.63, 1.03, 1.51 in
(Levels 1 to 4). It finds δx = 5.5 δxe, Δ3 = 2.20 in and the limit
0.025 h = 3.60 in (four storeys or fewer, Table 12.12-1).

**The model.** A shear-type stick in the X-Z plane (``_seaoc_v1_storeys``):
one storey spring per storey whose stiffness is the storey shear of ``EQ X``
over the example's elastic drift, so the analysis returns δxe exactly. The
example gives no weights or spectrum; ``EQ X`` is the program's ASCE 7
equivalent lateral force with floor weights of 500 kips (assumed), SDS = 1.0,
SD1 = 0.6 (assumed), R = 8 and the example's T = 0.60 s (§12.8.6.2: the
computed period, without the Cu Ta cap). Only the distribution of the forces
matters: any other choice gives other stiffnesses and the same δxe.

Design settings: drift amplification Cd / Ie = 5.5 and allowable drift ratio
0.025; storey checks with ASCE 7-16, Cd = 5.5, SDC D.
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from examples._seaoc_v1_storeys import FT, stick_model

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import NodalLoad, PlainLoadPattern, Project, StaticCase
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.storey_checks_model import StoreyCheckSettings
from opensees_studio.core.equivalent_lateral import (
    ElfParameters,
    equivalent_lateral_forces,
    nodal_forces,
)
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

E = 29_000.0  # ksi
HEIGHTS = (12.0 * FT,) * 4  # Figure 35-2
WEIGHTS = (500.0,) * 4  # kips (assumed)
#: p. 101: elastic displacements at the centre of mass, Levels 1 to 4 (in).
DELTA_XE = (0.30, 0.63, 1.03, 1.51)
SDS, SD1, R, IE, T = 1.0, 0.6, 8.0, 1.0, 0.60
CD = 5.5
DRIFT_LIMIT = 0.025  # Table 12.12-1, four storeys or fewer


def elf_parameters() -> ElfParameters:
    return ElfParameters(code="asce7_16", period=T, sds=SDS, sd1=SD1, r=R, importance=IE, tl=8.0)


def _stick(stiffness: tuple[float, ...]) -> Project:
    return stick_model(
        name="SEAOC 2012 IBC SSDM Vol. 1, Example 35: storey drift",
        description=(
            "Four-storey steel SMF as a shear-type stick whose ELF displacements are "
            "the example's (SEAOC Vol. 1 Design Example 35, pp. 100-102)."
        ),
        heights=HEIGHTS,
        weights=WEIGHTS,
        stiffness=stiffness,
        e=E,
    )


def build_seaoc_v1_e35() -> Project:
    trial = _stick((1.0,) * len(HEIGHTS))
    forces = [lv.force for lv in equivalent_lateral_forces(trial, 0, elf_parameters()).levels]
    drifts = [b - a for a, b in zip((0.0, *DELTA_XE[:-1]), DELTA_XE, strict=True)]
    stiffness = tuple(portable(sum(forces[k:]) / d) for k, d in enumerate(drifts))
    project = _stick(stiffness)
    result = equivalent_lateral_forces(project, 0, elf_parameters())
    loads = nodal_forces(project, result)
    pattern = PlainLoadPattern(
        id=1,
        name="EQ X",
        time_series_id=1,
        nodal_loads=[
            NodalLoad(node_id=n, forces=tuple(portable(v) for v in f))  # type: ignore[arg-type]
            for n, f in sorted(loads.items())
        ],
    )
    return project.model_copy(
        update={
            "load_patterns": [pattern],
            "analyses": [StaticCase(id=1, name="EQ X", pattern_ids=[1])],
            "design": DesignSettings(
                drift_limit=DRIFT_LIMIT,
                drift_amplification=CD / IE,
                storey_checks=StoreyCheckSettings(code="asce7_16", cd=CD, category="D"),
            ),
        }
    )


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v1_e35()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
