"""Reference results of the double-layer shallow dome, from the original script.

The model and analyses are those of "Double-Layer Shallow Dome" (March 2020) by
Amir Hossein Namadchi, in the repository AmirHosseinNamadchi/OpenSeesPy-Examples
(https://github.com/AmirHosseinNamadchi/OpenSeesPy-Examples), after Namadchi,
Fattahi and Alamatian, "Semiexplicit Unconditionally Stable Time Integration for
Dynamic Analysis Based on Composite Scheme", Journal of Engineering Mechanics 143
(10), 2017. The notebook's OpenSees calls are below unchanged, in the order of its
cells (the drawing and the plot are left out); its data files ``DLSDome/*.txt``
are kept as ``examples/data/namadchi/dlsdome_*.txt``.

What is added changes nothing in the analysis: recorders that write, with 17
significant digits, the vertical displacement of every joint and the vertical
reactions every ``EVERY``-th step (OpenSees' static ``reaction`` and, as the
application stores a time history's, ``reactionIncInertia``), and the six eigenvalues as ``ops.eigen``
returns them. The apex history the notebook plots (node 362) is kept at every
step. The notebook's harmonic load samples (``250 sin(250 t)`` at its
``np.arange`` times) are written to ``examples/data/namadchi/dlsdome_load.txt``
with 17 significant digits, so the example types in the very numbers the
notebook gave OpenSees, whatever the platform's sine.

Copyright (c) 2020 Amir Hossein Namadchi. Used under the MIT License: see
examples/data/namadchi/LICENSE.

Run from the repository root with OpenSeesPy 3.8.0.0 (about 40 s):
    python tests/data/namadchi/double_layer_dome_reference.py
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from importlib.metadata import version
from pathlib import Path

import numpy as np
import openseespy.opensees as ops

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[2] / "examples" / "data" / "namadchi"
P = ["-precision", 17]
EVERY = 20

m = 1
KN = 1
s = 1


def main() -> None:
    work = Path(tempfile.mkdtemp())
    (work / "DLSDome").mkdir()
    for name in ("nodes", "connectivity", "loaded_nodes"):
        shutil.copy(DATA / f"dlsdome_{name}.txt", work / "DLSDome" / f"{name}.txt")
    os.chdir(work)

    # ── the notebook ──
    node_coords = np.loadtxt("DLSDome/nodes.txt", dtype=np.float64) * m
    connectivity = np.loadtxt("DLSDome/connectivity.txt", dtype=np.int64).tolist()
    loaded_nodes = np.loadtxt("DLSDome/loaded_nodes.txt", dtype=np.int64).tolist()
    nn = len(node_coords)
    nel = len(connectivity)
    area_list = np.ones(nel) * (0.001) * (m**2)
    E_list = np.ones(nel) * (2.0 * 10**8) * (KN / m**2)
    rho = 7.850 * ((KN * s**2) / (m**4))
    B_C = np.column_stack((np.arange(1, 31), np.ones((30, 3), dtype=np.int64))).tolist()

    ops.wipe()
    ops.model("basic", "-ndm", 3, "-ndf", 3)
    [ops.node(n + 1, *node_coords[n]) for n in range(nn)]
    [ops.fix(B_C[n][0], *B_C[n][1:]) for n in range(len(B_C))]
    ops.uniaxialMaterial("Elastic", 1, E_list[0])
    [
        ops.element(
            "corotTruss", e + 1, *connectivity[e], area_list[e], 1,
            "-rho", rho * area_list[e], "-cMass", 1,
        )
        for e in range(nel)
    ]  # fmt: skip

    eigenvalues = ops.eigen(6)
    T_list = 2 * np.pi / np.sqrt(eigenvalues)

    ops.wipeAnalysis()
    P_t = lambda t: 250 * np.sin(250 * t)  # noqa: E731 - the notebook's own lambda
    dt = 0.00025
    time = 0.2
    time_domain = np.arange(0, time, dt)
    values = np.vectorize(P_t)(time_domain)
    ops.timeSeries("Path", 1, "-dt", dt, "-values", *values, "-time", *time_domain)
    ops.pattern("Plain", 1, 1)
    [ops.load(n, *[0, 0, -1]) for n in loaded_nodes]
    ops.constraints("Plain")
    ops.numberer("Plain")
    ops.system("ProfileSPD")
    ops.test("NormUnbalance", 0.0000001, 100)
    ops.algorithm("ModifiedNewton")
    ops.integrator("Newmark", 0.5, 0.25)
    ops.analysis("Transient")

    # ── added: recorders, not part of the notebook ──
    free = list(range(31, nn + 1))
    ops.recorder("Node", "-file", "disp.out", *P, "-time", "-node", *free, "-dof", 3, "disp")
    ops.recorder(
        "Node", "-file", "reactions.out", *P, "-time", "-nodeRange", 1, 30, "-dof", 3, "reaction"
    )
    # What the application stores for a time history: the reaction with the inertia
    # of the members' consistent mass at the supports.
    ops.recorder(
        "Node",
        "-file",
        "reactions_inertia.out",
        *P,
        "-time",
        "-nodeRange",
        1,
        30,
        "-dof",
        3,
        "reactionIncInertia",
    )

    time_lst = []
    d_apex_list = []
    for i in range(len(time_domain)):  # noqa: B007 - the notebook's loop
        is_done = ops.analyze(1, dt)
        if is_done != 0:
            print("Failed to Converge!")
            break
        time_lst.append(ops.getTime())
        d_apex_list.append(ops.nodeDisp(362, 3))
    ops.wipe()

    # ── added: the reference file ──
    disp = np.loadtxt("disp.out")
    reactions = np.loadtxt("reactions.out")
    reactions_inertia = np.loadtxt("reactions_inertia.out")
    with open(DATA / "dlsdome_load.txt", "w", encoding="utf-8", newline="\n") as load_file:
        load_file.write("# time  P(t) = 250 sin(250 t), as the notebook samples it\n")
        for t, v in zip(time_domain, values, strict=True):
            load_file.write(f"{float(t)!r} {float(v)!r}\n")
    out = {
        "source": "Double-Layer Shallow Dome.ipynb, AmirHosseinNamadchi/OpenSeesPy-Examples",
        "opensees": "OpenSeesPy " + version("openseespy"),
        "eigenvalues": [float(v) for v in eigenvalues],
        "periods": [float(v) for v in T_list],
        "steps": len(time_lst),
        "every": EVERY,
        "time": [float(v) for v in time_lst],
        "apex_uz": [float(v) for v in d_apex_list],
        "free_nodes": free,
        "uz": [[float(v) for v in row] for row in disp[EVERY - 1 :: EVERY]],
        "reactions_z": [[float(v) for v in row] for row in reactions[EVERY - 1 :: EVERY]],
        "reactions_inc_inertia_z": [
            [float(v) for v in row] for row in reactions_inertia[EVERY - 1 :: EVERY]
        ],
    }
    path = HERE / "double_layer_dome.reference.json"
    path.write_text(json.dumps(out) + "\n", encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    print(f"periods {T_list}, apex peak {min(d_apex_list):.6g} m")


if __name__ == "__main__":
    main()
