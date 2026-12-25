"""SEAOC 2012 IBC Structural/Seismic Design Manual, Vol. 1, Design Example 36: P-delta effects.

Run from the repository root:

    python examples/seaoc_v1_e36_p_delta.py

Produces ``examples/seaoc_v1_e36_p_delta.osmodel``: the fifteen-storey steel
special moment frame of the example as a 2D shear-type stick whose first
storey has the example's base shear, elastic drift and gravity load, so the
program's stability coefficient θ, θmax and a P-delta analysis can be compared
with the example. ``docs/validation/seaoc.md`` has the comparison and
``tests/integration/test_seaoc_v1_e36_p_delta.py`` checks it. Only numbers
and page references of the manual are reproduced here.

**The example** (pp. 103-107). Fifteen storeys, steel SMF, SDC D, R = 8,
Cd = 5.5, I = 1.0. First storey h1 = 20 ft, dead load (the seismic weight)
W = 8643 kips, floor live load 3850 kips, V = 0.042 W = 363.0 kips, β = 0.80,
δ1e = 0.003 h1 = 0.72 in. It finds Δ = 3.96 in, θ1 = 0.103 > 0.10,
θmax = 0.1136, ad = 1 / (1 - θ) = 1.115, the final drift 4.415 in and shear
404.7 kips, and the limit 0.020 h1 = 4.80 in.

**The model.** A shear-type stick in the X-Z plane (``_seaoc_v1_storeys``),
one storey spring per storey. Only the first storey is the example's; the
rest is assumed: storeys above of 13 ft, the dead and live loads shared
equally between the fifteen floors (576.2 and 256.67 kips each), and every
storey's stiffness such that its elastic drift is 0.003 h, as the first
storey's is.

- ``DEAD`` and ``LIVE``: the gravity loads at the floors, so P of θ is the
  vertical force the program cuts at each storey (8643 + 3850 = 12,493 kips at
  the first).
- ``EQ X``: the program's ASCE 7 equivalent lateral force with the dead load
  as seismic weight. The example gives only Cs = 0.042; SDS = 0.9, SD1 = 0.672
  and T = 2.0 s are assumed so that Eq. 12.8-3 gives it (V = 363.0 kips).
- ``EQ X P-Delta``: ``EQ X`` with the P-delta geometric stiffness of the
  gravity load already on the frame (preload case ``Gravity for P-delta``),
  the rational analysis 12.8.7 allows instead of ad.

Design settings: drift amplification Cd / I = 5.5 and allowable drift 0.020 h;
storey checks with ASCE 7-16, Cd = 5.5, β = 0.80, SDC D, P = DEAD + LIVE.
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
from opensees_studio.core.design.storey_checks_model import GravityTerm, StoreyCheckSettings
from opensees_studio.core.equivalent_lateral import (
    ElfParameters,
    equivalent_lateral_forces,
    nodal_forces,
)
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

E = 29_000.0  # ksi
N_STOREYS = 15
HEIGHTS = (20.0 * FT, *(13.0 * FT,) * (N_STOREYS - 1))  # first storey p. 104, others assumed
DEAD_TOTAL, LIVE_TOTAL = 8643.0, 3850.0  # kips, p. 104
DRIFT_RATIO = 0.003  # δ1e / h1, p. 104 (assumed for the storeys above)
SDS, SD1, R, IE, T = 0.9, 0.672, 8.0, 1.0, 2.0  # Cs = SD1 / (T R / Ie) = 0.042
CD, BETA = 5.5, 0.80
DRIFT_LIMIT = 0.020  # Table 12.12-1

DEAD, LIVE, EQ = 1, 2, 3


def elf_parameters() -> ElfParameters:
    return ElfParameters(code="asce7_16", period=T, sds=SDS, sd1=SD1, r=R, importance=IE, tl=8.0)


def _stick(stiffness: tuple[float, ...]) -> Project:
    return stick_model(
        name="SEAOC 2012 IBC SSDM Vol. 1, Example 36: P-delta effects",
        description=(
            "Fifteen-storey steel SMF as a shear-type stick whose first storey is the "
            "example's (SEAOC Vol. 1 Design Example 36, pp. 103-107)."
        ),
        heights=HEIGHTS,
        weights=(portable(DEAD_TOTAL / N_STOREYS),) * N_STOREYS,
        stiffness=stiffness,
        e=E,
    )


def _pattern(pid: int, name: str, loads: dict[int, tuple[float, ...]]) -> PlainLoadPattern:
    return PlainLoadPattern(
        id=pid,
        name=name,
        time_series_id=1,
        nodal_loads=[
            NodalLoad(node_id=n, forces=tuple(portable(v) for v in f))  # type: ignore[arg-type]
            for n, f in sorted(loads.items())
        ],
    )


def build_seaoc_v1_e36() -> Project:
    trial = _stick((1.0,) * N_STOREYS)
    forces = [lv.force for lv in equivalent_lateral_forces(trial, 0, elf_parameters()).levels]
    stiffness = tuple(portable(sum(forces[k:]) / (DRIFT_RATIO * h)) for k, h in enumerate(HEIGHTS))
    project = _stick(stiffness)
    floors = [n.id for n in project.nodes[1:]]
    dead = portable(DEAD_TOTAL / N_STOREYS)
    live = portable(LIVE_TOTAL / N_STOREYS)
    result = equivalent_lateral_forces(project, 0, elf_parameters())
    patterns = [
        _pattern(DEAD, "DEAD", {n: (0.0, 0.0, -dead, 0.0, 0.0, 0.0) for n in floors}),
        _pattern(LIVE, "LIVE", {n: (0.0, 0.0, -live, 0.0, 0.0, 0.0) for n in floors}),
        _pattern(EQ, "EQ X", nodal_forces(project, result)),
    ]
    cases = [
        StaticCase(id=DEAD, name="DEAD", pattern_ids=[DEAD]),
        StaticCase(id=LIVE, name="LIVE", pattern_ids=[LIVE]),
        StaticCase(id=EQ, name="EQ X", pattern_ids=[EQ]),
        StaticCase(id=4, name="Gravity for P-delta", pattern_ids=[DEAD, LIVE]),
        StaticCase(id=5, name="EQ X P-Delta", pattern_ids=[EQ], preload_case_ids=[4], p_delta=True),
    ]
    return project.model_copy(
        update={
            "load_patterns": patterns,
            "analyses": cases,
            "design": DesignSettings(
                drift_limit=DRIFT_LIMIT,
                drift_amplification=CD / IE,
                storey_checks=StoreyCheckSettings(
                    code="asce7_16",
                    cd=CD,
                    beta=BETA,
                    category="D",
                    elf_x="EQ X",
                    gravity=[GravityTerm(case="DEAD"), GravityTerm(case="LIVE")],
                ),
            ),
        }
    )


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v1_e36()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
