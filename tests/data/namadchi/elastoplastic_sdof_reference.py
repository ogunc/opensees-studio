"""Reference results of the elastoplastic SDOF example, from the original script.

The model and analysis are those of "Elastoplastic SDOF system" (March 2020) by
Amir Hossein Namadchi, in the repository AmirHosseinNamadchi/OpenSeesPy-Examples
(https://github.com/AmirHosseinNamadchi/OpenSeesPy-Examples), a system solved in
Clough and Penzien, Dynamics of Structures. The OpenSees calls below are the
notebook's ``do_analysis``, unchanged; only the plotting is left out and every
step's displacement is written to ``elastoplastic_sdof.reference.json`` with
17 significant digits.

Copyright (c) 2020 Amir Hossein Namadchi. Used under the MIT License: see
examples/data/namadchi/LICENSE.

Run from the repository root with OpenSeesPy 3.8.0.0:
    python tests/data/namadchi/elastoplastic_sdof_reference.py
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import openseespy.opensees as ops

inch = 1
kips = 1
sec = 1
lb = kips * (sec**2) / inch

m = 0.1 * lb
k = 5.0 * (kips / inch)
c = 0.2 * (kips * sec / inch)
dy_p = 1.2 * inch
alpha_m = c / m

load_history = np.array(
    [[0, 0], [0.1, 5], [0.2, 8], [0.3, 7], [0.4, 5], [0.5, 3], [0.6, 2], [0.7, 1], [0.8, 0]]
)
dt = 0.01
time = 1.0


def do_analysis(dt, time, material_params):  # type: ignore[no-untyped-def]
    ops.wipe()
    ops.model("basic", "-ndm", 1, "-ndf", 1)
    time_domain = np.arange(0, time, dt)
    ops.node(1, 0.0, 0.0)
    ops.node(2, 0.0, 0.0)
    ops.uniaxialMaterial(*material_params)
    ops.element("zeroLength", 1, *[1, 2], "-mat", 1, "-dir", 1)
    ops.mass(2, m)
    ops.rayleigh(alpha_m, 0.0, 0.0, 0.0)
    ops.fix(1, 1)
    ops.timeSeries("Path", 1, "-values", *load_history[:, 1], "-time", *load_history[:, 0])
    ops.pattern("Plain", 1, 1)
    ops.load(2, 1)
    ops.constraints("Plain")
    ops.numberer("Plain")
    ops.system("ProfileSPD")
    ops.test("NormUnbalance", 0.0000001, 100)
    ops.algorithm("ModifiedNewton")
    ops.integrator("Newmark", 0.5, 0.25)
    ops.analysis("Transient")
    time_lst = [0]
    response = [0]
    for _ in range(len(time_domain)):
        ops.analyze(1, dt)
        time_lst.append(ops.getTime())
        response.append(ops.nodeDisp(2, 1))
    return {"time_list": np.array(time_lst), "d": np.array(response)}


def main() -> None:
    epp = do_analysis(dt, time, ["ElasticPP", 1, k, dy_p])
    els = do_analysis(dt, time, ["Elastic", 1, k])
    out = {
        "source": "Elastoplastic SDOF system.ipynb, AmirHosseinNamadchi/OpenSeesPy-Examples",
        "opensees": "OpenSeesPy " + __import__("importlib.metadata").metadata.version("openseespy"),
        "time": [float(t) for t in epp["time_list"]],
        "epp_disp": [float(v) for v in epp["d"]],
        "elastic_disp": [float(v) for v in els["d"]],
    }
    path = Path(__file__).with_name("elastoplastic_sdof.reference.json")
    path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
