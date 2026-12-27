"""SEAOC 2012 IBC Structural/Seismic Design Manual, Vol. 1, Design Example 44: storey drift limit with ρ.

Run from the repository root:

    python examples/seaoc_v1_e44_drift_limit.py

Produces ``examples/seaoc_v1_e44_drift_limit.osmodel``: a four-storey 2D
stick of the example's steel special moment frame whose elastic displacements
under the equivalent lateral forces are the example's δxe, so Design → Storey
Drift (Cd / Ie = 5.5) compares the design drifts with the limit Δa / ρ.
``docs/validation/seaoc.md`` has the comparison and
``tests/integration/test_seaoc_v1_e44_drift_limit.py`` checks it. Only numbers
and page references of the manual are reproduced here.

**The example** (pp. 134-136). Four storeys, 16 ft then three of 12 ft, steel
SMF, Risk Category II, SDC D, Ie = 1.0, Cd = 5.5, ρ = 1.3. Elastic
displacements δxe = 0.65, 1.13, 1.62, 2.08 in (Levels 1 to 4). Limit
0.025 h (four storeys or fewer, Table 12.12-1) divided by ρ for a moment frame
in SDC D to F (12.12.1.1): 0.0192 h, 3.69 in in the first storey and 2.76 in
above (Table 44-1).

The program's drift check takes the allowable drift ratio as typed in the
design settings; it does not divide it by ρ itself. The model stores
0.025 / 1.3 = 0.01923, which is what the engineer types.

**The model.** A shear-type stick in the X-Z plane (``_seaoc_v1_storeys``):
one storey spring per storey whose stiffness is the storey shear of ``EQ X``
over the example's elastic drift, so the analysis returns δxe exactly. The
example gives no weights, spectrum or period; ``EQ X`` is the program's
ASCE 7 equivalent lateral force with floor weights of 500 kips, SDS = 1.0,
SD1 = 0.6, R = 8 and T = 0.60 s (all assumed). Only the distribution of the
forces matters: any other choice gives other stiffnesses and the same δxe.

Design settings: drift amplification Cd / Ie = 5.5 and allowable drift ratio
0.025 / ρ; storey checks with ASCE 7-16, Cd = 5.5, SDC D, ρ = 1.3 as the
example gives it.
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
HEIGHTS = (16.0 * FT, 12.0 * FT, 12.0 * FT, 12.0 * FT)  # Figure 44-1
WEIGHTS = (500.0,) * 4  # kips (assumed)
#: Figure 44-1: elastic displacements, Levels 1 to 4 (in).
DELTA_XE = (0.65, 1.13, 1.62, 2.08)
SDS, SD1, R, IE, T = 1.0, 0.6, 8.0, 1.0, 0.60
CD = 5.5
RHO = 1.3
#: Table 12.12-1 (four storeys or fewer) over ρ (12.12.1.1).
DRIFT_LIMIT = portable(0.025 / RHO)


def elf_parameters() -> ElfParameters:
    return ElfParameters(code="asce7_16", period=T, sds=SDS, sd1=SD1, r=R, importance=IE, tl=8.0)


def _stick(stiffness: tuple[float, ...]) -> Project:
    return stick_model(
        name="SEAOC 2012 IBC SSDM Vol. 1, Example 44: storey drift limit",
        description=(
            "Four-storey steel SMF as a shear-type stick whose ELF displacements are "
            "the example's (SEAOC Vol. 1 Design Example 44, pp. 134-136)."
        ),
        heights=HEIGHTS,
        weights=WEIGHTS,
        stiffness=stiffness,
        e=E,
    )


def build_seaoc_v1_e44() -> Project:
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
                storey_checks=StoreyCheckSettings(
                    code="asce7_16", cd=CD, category="D", redundancy="1.3"
                ),
            ),
        }
    )


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v1_e44()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
