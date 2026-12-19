"""SEAOC 2012 IBC Structural/Seismic Design Manual, Vol. 5, Design Example 1: friction pendulum isolation.

Run from the repository root:

    python examples/seaoc_v5_e1_fp.py

Produces ``examples/seaoc_v5_e1_fp.osmodel``: the isolation system of the
seismically isolated building of Volume 5, Design Example 1, with Triple
Friction Pendulum (TFP) bearings, so the properties the example publishes can
be compared with what the program computes. The building, the plan and the
rigid floor are those of ``seaoc_v5_e1_lrb`` (see its docstring);
``docs/validation/seaoc.md`` has the comparison and
``tests/integration/test_seaoc_v5_e1_isolation.py`` checks it. Only numbers and
page references of the manual are reproduced here. Pages are those printed in
Vol. 5.

**Bearings** (pp. 16-24 and 33-38). 32 identical TFP bearings with effective
radii 167 in (outer) and 11 in (inner) and friction 0.08 (outer) and 0.02
(inner), each carrying the average load 370 kips (11,770 kips / 32 plus half
the 5-kip isolator, p. 37). The manual models a TFP as a bilinear
"equal-area" loop (Figure 1-7, pp. 19-21 and 37-38), and so does this model:
a ``singleFPBearing`` with the radius 167 in and Coulomb friction μ, the
friction coefficient at zero displacement, and an elastic stiffness that
yields at u*EQ:

- u* = (μouter - μinner) Rinner, the outer surface starts to slide;
- μ = μouter - u* / Router;
- u*EQ = (μinner - μ) u* / (u* / Router - μouter);
- Kinit = μ W / u*EQ (OpenSees adds the pendulum stiffness W / R in parallel,
  so the loop turns at u*EQ with the force (μ + u*EQ / Router) W of the manual).

``build_seaoc_v5_e1_fp(mu_outer=..., r_inner=...)`` gives the other bearings of
the example: the test loops of Figures 1-12 and 1-13 (μouter = 1.05 and 0.95
times 0.08, pp. 46-47) and the Bispec sample of Table 1-5 (μouter = 0.05,
Rinner = 46 in, p. 20).

**Cases.** ``WEIGHT`` puts 370 kips on each bearing; ``CYCLE 8`` and ``CYCLE
15`` then drive the floor along X through 0 → +D → -D → +D at the trial
displacements DD = 8 in and DM = 15 in of the code-minimum calculation
(p. 46).
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import (
    CoulombFriction,
    ElasticUniaxial,
    LinearTimeSeries,
    NodalLoad,
    PlainLoadPattern,
    Project,
    SingleFPBearingElement,
    StaticCase,
)
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

if __package__:
    from .seaoc_v5_e1_lrb import COLUMNS, cycle_cases, grid_name, isolation_frame
else:
    from seaoc_v5_e1_lrb import COLUMNS, cycle_cases, grid_name, isolation_frame

P_AVG = 370.0  # kips per bearing (p. 37)
WEIGHT_FP = P_AVG * len(COLUMNS)  # 11,840 kips, the W of pp. 47-48
MU_INNER, MU_OUTER = 0.02, 0.08
R_INNER, R_OUTER = 11.0, 167.0  # in
K_VERTICAL = 19_000.0  # k/in (p. 39)
K_ROTATION = 1.0e8  # kip-in/rad: the floor does not tilt on the bearings
K_TORSION = 1.0  # kip-in/rad: a bearing has next to no torsional stiffness


def equal_area_bilinear(
    mu_outer: float, mu_inner: float = MU_INNER, r_inner: float = R_INNER, r_outer: float = R_OUTER
) -> tuple[float, float]:
    """(μ at zero displacement, u*EQ) of the manual's equal-area bilinear TFP loop."""
    u_star = (mu_outer - mu_inner) * r_inner
    mu = mu_outer - u_star / r_outer
    u_eq = (mu_inner - mu) * u_star / (u_star / r_outer - mu_outer)
    return mu, u_eq


def build_seaoc_v5_e1_fp(mu_outer: float = MU_OUTER, r_inner: float = R_INNER) -> Project:
    mu, u_eq = equal_area_bilinear(mu_outer, r_inner=r_inner)
    nodes, project = isolation_frame(
        "SEAOC 2012 IBC SSDM Vol. 5, Example 1: friction pendulum isolation system",
        "32 Triple Friction Pendulum bearings (equal-area bilinear model) under a rigid "
        "floor (SEAOC Vol. 5 Design Example 1).",
        WEIGHT_FP,
    )
    by_name = {n.name: n.id for n in nodes}
    elements = [
        SingleFPBearingElement(
            id=i,
            name=f"TFP {grid_name(x, y)}",
            nodes=(by_name[f"{grid_name(x, y)}-base"], by_name[grid_name(x, y)]),
            friction_model_id=1,
            k_init=portable(mu * P_AVG / u_eq),
            r_eff=R_OUTER,
            p_material_id=1,
            mz_material_id=2,
            t_material_id=3,
            my_material_id=2,
        )
        for i, (x, y) in enumerate(COLUMNS, start=1)
    ]
    weight = PlainLoadPattern(
        id=1,
        name="WEIGHT",
        time_series_id=1,
        nodal_loads=[
            NodalLoad(node_id=by_name[grid_name(x, y)], forces=(0.0, 0.0, -P_AVG, 0.0, 0.0, 0.0))
            for x, y in COLUMNS
        ],
    )
    project = project.model_copy(
        update={
            "materials": [
                ElasticUniaxial(id=1, name="TFP vertical", E=K_VERTICAL),
                ElasticUniaxial(id=2, name="Rotation", E=K_ROTATION),
                ElasticUniaxial(id=3, name="Torsion", E=K_TORSION),
            ],
            "friction_models": [CoulombFriction(id=1, name=f"μ = {mu:.4f}", mu=portable(mu))],
            "elements": elements,
            "time_series": [LinearTimeSeries(id=1, name="Ramp")],
            "load_patterns": [weight],
            "analyses": [StaticCase(id=1, name="WEIGHT", pattern_ids=[1])],
        }
    )
    return cycle_cases(project, (8.0, 15.0), first_id=2)


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v5_e1_fp()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
