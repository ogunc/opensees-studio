"""Reference results of the steel moment frame with a leaning column, from the original script.

The model and analyses are those of "Nonlinear seismic response of a MRF"
(``NLSMRF.ipynb``, March 2020) by Amir Hossein Namadchi, in the repository
AmirHosseinNamadchi/OpenSeesPy-Examples
(https://github.com/AmirHosseinNamadchi/OpenSeesPy-Examples), after the frame of
C. Kolay and J.M. Ricles, International Journal for Numerical Methods in
Engineering 107 (2016). The OpenSees calls are the notebook's, unchanged and in
its order; only the drawing and plotting are left out. Added, without changing
the analysis: the eigenvalues and Rayleigh coefficients at full precision, the
gravity reactions, and every time step's roof and first-floor sway, leaning
column sway and base shear, written to ``steel_mrf_leaning_column.reference.json``
with 17 significant digits.

The record is the notebook's ``RSN960_NORTHR_LOS270.AT2`` (PEER NGA-West2), kept
as ``examples/data/namadchi/RSN960_NORTHR_LOS270.AT2``.

Copyright (c) 2020 Amir Hossein Namadchi. Used under the MIT License: see
examples/data/namadchi/LICENSE.

Run from the repository root with OpenSeesPy 3.8.0.0:
    python tests/data/namadchi/steel_mrf_leaning_column_reference.py
"""

from __future__ import annotations

import json
from importlib.metadata import version
from pathlib import Path

import numpy as np
import openseespy.opensees as ops

HERE = Path(__file__).resolve().parent
RECORD = HERE.parents[2] / "examples" / "data" / "namadchi" / "RSN960_NORTHR_LOS270.AT2"

m = 1.0
KN = 1.0
sec = 1.0
inch = 0.0254 * m
kg = KN * (sec**2) / m
g = 9.81 * (m / sec**2)


def main() -> None:
    dt = 0.01 * sec
    northridge = np.loadtxt(RECORD, skiprows=4).flatten()
    northridge = np.column_stack((np.arange(0, len(northridge) * dt, dt), northridge * 3 * g))

    ops.wipe()
    ops.model("basic", "-ndm", 2, "-ndf", 3)
    node_coords = (
        np.array(
            [
                [0, 0], [6, 0], [0, 1], [6, 1], [0, 2], [6, 2], [0, 2.5], [6, 2.5],
                [0, 3], [0.5, 3], [1, 3], [3, 3], [5, 3], [5.5, 3], [6, 3],
                [0, 3.5], [6, 3.5], [0, 4], [6, 4], [0, 5], [6, 5], [0, 5.5], [6, 5.5],
                [0, 6], [0.5, 6], [1, 6], [3, 6], [5, 6], [5.5, 6], [6, 6],
            ],
            dtype=np.float64,
        )
        * m
    )  # fmt: skip
    connectivity = [
        [1, 3], [3, 5], [5, 7], [7, 9], [9, 10], [10, 11], [11, 12], [12, 13], [13, 14],
        [14, 15], [15, 8], [8, 6], [6, 4], [4, 2], [9, 16], [16, 18], [18, 20], [20, 22],
        [22, 24], [24, 25], [25, 26], [26, 27], [27, 28], [28, 29], [29, 30], [30, 23],
        [23, 21], [21, 19], [19, 17], [17, 15],
    ]  # fmt: skip
    nel = len(connectivity)
    all_the_beams = list(range(5, 10 + 1)) + list(range(20, 25 + 1))
    all_the_cols = list(np.setdiff1d(np.arange(1, nel + 1), all_the_beams))
    sections = {
        "W24x55": {"d": 23.57 * inch, "tw": 0.395 * inch, "bf": 7.005 * inch, "tf": 0.505 * inch,
                   "A": 16.2 * (inch**2), "I1": 1350 * (inch**4), "I2": 29.1 * (inch**4)},
        "W14x120": {"d": 14.48 * inch, "tw": 0.590 * inch, "bf": 14.670 * inch, "tf": 0.940 * inch,
                    "A": 35.3 * (inch**2), "I1": 1380 * (inch**4), "I2": 495 * (inch**4)},
    }  # fmt: skip
    leaning_col = {"A": (9.76e-2) * m**2, "I1": (7.125e-4) * m**4}
    F_y = 345000 * (KN / m**2)
    E_0 = 2e8 * (KN / m**2)
    eta = 0.01
    rho = 7850 * (kg / m**3)
    lumped_mass = 50.97 * kg
    P_1 = 500 * KN

    [ops.node(n + 1, *node_coords[n]) for n in range(len(node_coords))]
    ops.node(100, *[7.0, 0.0])
    ops.node(101, *[7.0, 3.0], "-mass", *[lumped_mass, 0.00001, 0.00001])
    ops.node(102, *[7.0, 6.0], "-mass", *[lumped_mass, 0.00001, 0.00001])
    ops.uniaxialMaterial("Steel01", 1, F_y, E_0, eta)
    w = sections["W24x55"]
    ops.section("WFSection2d", 1, 1, w["d"], w["tw"], w["bf"], w["tf"], 10, 3)
    w = sections["W14x120"]
    ops.section("WFSection2d", 2, 1, w["d"], w["tw"], w["bf"], w["tf"], 10, 3)
    [ops.fix(n, 1, 1, 0) for n in [1, 2, 100]]
    ops.equalDOF(12, 101, 1)
    ops.equalDOF(27, 102, 1)
    ops.geomTransf("Linear", 1)
    ops.geomTransf("PDelta", 2)
    ops.beamIntegration("Lobatto", 1, 1, 5)
    ops.beamIntegration("Lobatto", 2, 2, 5)
    [
        ops.element("dispBeamColumn", e, *connectivity[e - 1], 1, 1, "-cMass", rho * sections["W24x55"]["A"])
        for e in all_the_beams
    ]  # fmt: skip
    [
        ops.element("dispBeamColumn", e, *connectivity[e - 1], 1, 2, "-cMass", rho * sections["W14x120"]["A"])
        for e in list(map(int, all_the_cols))
    ]  # fmt: skip
    ops.element(
        "elasticBeamColumn", nel + 1, *[100, 101], leaning_col["A"], E_0, leaning_col["I1"], 2
    )
    ops.element(
        "elasticBeamColumn", nel + 2, *[101, 102], leaning_col["A"], E_0, leaning_col["I1"], 2
    )

    omega = np.sqrt(ops.eigen("-fullGenLapack", 2))
    a_m, b_k = (
        2
        * ((omega[0] * omega[1]) / (omega[1] ** 2 - omega[0] ** 2))
        * (
            np.array([[omega[1], -omega[0]], [-1 / omega[1], 1 / omega[0]]])
            @ np.array([0.02, 0.02])
        )
    )
    ops.rayleigh(a_m, 0, b_k, 0)

    ops.timeSeries("Linear", 1)
    ops.pattern("Plain", 1, 1)
    ops.load(101, *[0.0, -P_1, 0.0])
    ops.load(102, *[0.0, -P_1, 0.0])
    ops.constraints("Transformation")
    ops.numberer("RCM")
    ops.system("ProfileSPD")
    ops.test("NormUnbalance", 0.000001, 100)
    ops.algorithm("Newton")
    ops.integrator("LoadControl", 0.1)
    ops.analysis("Static")
    gravity_ok = ops.analyze(10)
    ops.reactions()
    gravity = {
        "reactions": [[float(v) for v in ops.nodeReaction(n)] for n in (1, 2, 100)],
        "disp": [[float(v) for v in ops.nodeDisp(n)] for n in (12, 27, 101, 102)],
    }

    ops.loadConst("-time", 0.0)
    ops.wipeAnalysis()
    ops.timeSeries("Path", 2, "-dt", dt, "-values", *northridge[:, 1], "-time", *northridge[:, 0])
    ops.pattern("UniformExcitation", 2, 1, "-accel", 2)
    ops.constraints("Plain")
    ops.numberer("RCM")
    ops.system("ProfileSPD")
    ops.test("NormUnbalance", 0.0000001, 100)
    ops.algorithm("Newton")
    ops.integrator("Newmark", 0.5, 0.25)
    ops.analysis("Transient")
    time_lst = []
    d_lst = []
    rows = []
    status = 0
    for _ in range(len(northridge)):
        status |= ops.analyze(1, dt)
        time_lst.append(ops.getTime())
        d_lst.append(ops.nodeDisp(27, 1))
        ops.reactions()
        shear = sum(ops.nodeReaction(n, 1) for n in (1, 2, 100))
        rows.append([ops.nodeDisp(12, 1), ops.nodeDisp(101, 1), shear])
    out = {
        "source": "NLSMRF.ipynb, AmirHosseinNamadchi/OpenSeesPy-Examples",
        "opensees": "OpenSeesPy " + version("openseespy"),
        "eigenvalues": [float(v) for v in omega**2],
        "rayleigh": [float(a_m), float(b_k)],
        "record_points": len(northridge),
        "gravity_ok": gravity_ok,
        "history_ok": status,
        "gravity": gravity,
        "time": [float(v) for v in time_lst],
        "roof_ux": [float(v) for v in d_lst],
        "floor_ux_lean_ux_base_shear": [[float(v) for v in r] for r in rows],
    }
    path = HERE / "steel_mrf_leaning_column.reference.json"
    path.write_text(json.dumps(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
