"""Reference results of the curved arch snap-through, from the original script.

The model and analysis are those of "Curved arch" (April 2020) by Amir Hossein
Namadchi, in the repository AmirHosseinNamadchi/OpenSeesPy-Examples
(https://github.com/AmirHosseinNamadchi/OpenSeesPy-Examples), after Chandra et
al., "A robust composite time integration scheme for snap-through problems",
Computational Mechanics 55 (2015). The OpenSees calls below are the notebook's,
unchanged; only the timing and plotting are left out. The vertical displacement
of the crown (node 11) every 10th step (with its minimum, its last value and the
step at which it passes -15 mm, over every step), and the horizontal
displacement and rotation of node 6 every 100th step, are written to
``curved_arch.reference.json`` with 17 significant digits.

One run is not the notebook's (``section_form_crown_uy``): the same arch with the
element written in its section form (``section Elastic``, then
``elasticBeamColumn`` with the section tag, OpenSees then holding E = 1,
A = EA, I = EI) and the load as a three-point Path, as this application writes
them, to show where the difference of the example comes from.

Copyright (c) 2020 Amir Hossein Namadchi. Used under the MIT License: see
examples/data/namadchi/LICENSE.

Run from the repository root with OpenSeesPy 3.8.0.0 (about a minute):
    python tests/data/namadchi/curved_arch_reference.py
"""

from __future__ import annotations

import json
from importlib.metadata import version
from pathlib import Path

import numpy as np
import openseespy.opensees as ops

mm = 1.0
N = 1.0
sec = 1.0
EVERY = 100
CROWN_EVERY = 10

node_coords = (
    np.array(
        [
            [-152.4, 0], [-137.337, 2.91714], [-122.218, 5.53039], [-107.049, 7.8387],
            [-91.8371, 9.84114], [-76.5878, 11.5369], [-61.3076, 12.9252], [-46.0024, 14.0057],
            [-30.6787, 14.7777], [-15.3424, 15.2411], [0, 15.3955], [15.3424, 15.2411],
            [30.6787, 14.7777], [46.0024, 14.0057], [61.3076, 12.9252], [76.5878, 11.5369],
            [91.8371, 9.84114], [107.049, 7.8387], [122.218, 5.53039], [137.337, 2.91714],
            [152.4, 0],
        ],
        dtype=np.float64,
    )
    * mm
)  # fmt: skip
connectivity = [[i, i + 1] for i in range(1, 21)]
nn = len(node_coords)
nel = len(connectivity)
B_C = [[1, 1, 1, 1], [nn, 1, 1, 1]]
E = 206843 * (N / mm**2)
rho = (7.83e-9) * (N * (sec**2) / (mm**4))
A, I_1 = (12.7 * 0.6096 * mm * mm, (1 / 12) * (12.7 * (0.6096**3)) * mm**4)


def main() -> None:
    out = run(section_form=False)
    # Not the notebook: the same arch with the element in its section form (section
    # Elastic, then elasticBeamColumn with the section tag), as this application
    # writes it, and the load as the example's three-point ramp.
    variant = run(section_form=True)
    out["section_form_crown_uy"] = variant["crown_uy"]
    path = Path(__file__).with_name("curved_arch.reference.json")
    path.write_text(json.dumps(out) + "\n", encoding="utf-8")


def run(section_form: bool) -> dict[str, object]:
    ops.wipe()
    ops.model("basic", "-ndm", 2, "-ndf", 3)
    [ops.node(n + 1, *node_coords[n]) for n in range(nn)]
    [ops.fix(B_C[n][0], *B_C[n][1:]) for n in range(len(B_C))]
    ops.geomTransf("Corotational", 1)
    if section_form:
        ops.section("Elastic", 1, E, A, I_1)
        for e in range(nel):
            ops.element(
                "elasticBeamColumn", e + 1, *connectivity[e], 1, 1, "-mass", rho * A, "-cMass"
            )
    else:
        [
            ops.element("elasticBeamColumn", e + 1, *connectivity[e], A, E, I_1, 1, "-mass", rho * A, "-cMass", 1)
        for e in range(nel)
    ]  # fmt: skip

    def F(t):  # type: ignore[no-untyped-def]
        return (t if t <= 8 else 8) * N

    dt = 0.0001
    time = 15
    time_domain = np.arange(0, time, dt)
    if section_form:
        last = time_domain[-1]
        ops.timeSeries("Path", 1, "-values", 0.0, 8.0, 8.0, "-time", 0.0, 8.0, last)
    else:
        ops.timeSeries(
            "Path", 1, "-dt", dt, "-values", *np.vectorize(F)(time_domain), "-time", *time_domain
        )
    ops.pattern("Plain", 1, 1)
    ops.load(11, *[0.0, -1.0, 0.0])
    ops.constraints("Transformation")
    ops.numberer("RCM")
    ops.system("ProfileSPD")
    ops.test("NormUnbalance", 0.000001, 100)
    ops.algorithm("Newton")
    ops.integrator("TRBDF2")
    ops.analysis("Transient")
    time_lst = []
    d_list = []
    side = []
    for i in range(len(time_domain)):
        ops.analyze(1, dt)
        time_lst.append(ops.getTime())
        d_list.append(ops.nodeDisp(11, 2))
        if (i + 1) % EVERY == 0:
            side.append([ops.nodeDisp(6, 1), ops.nodeDisp(6, 3)])
    out = {
        "source": "Curved arch.ipynb, AmirHosseinNamadchi/OpenSeesPy-Examples",
        "opensees": "OpenSeesPy " + version("openseespy"),
        "steps": len(time_domain),
        "every": EVERY,
        "final_time": float(time_lst[-1]),
        "crown_every": CROWN_EVERY,
        "crown_uy": [float(v) for v in d_list[CROWN_EVERY - 1 :: CROWN_EVERY]],
        "crown_uy_last": float(d_list[-1]),
        "crown_uy_min": float(min(d_list)),
        "crown_jump_step": int(np.argmax(np.array(d_list) < -15.0)) + 1,
        "node6_ux_rz": [[float(a), float(b)] for a, b in side],
    }
    return out


if __name__ == "__main__":
    main()
