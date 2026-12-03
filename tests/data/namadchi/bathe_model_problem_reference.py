"""Reference results of the Bathe model problem, from the original script.

The model and analysis are those of "Bathe Model Problem" (March 2020) by Amir
Hossein Namadchi, in the repository AmirHosseinNamadchi/OpenSeesPy-Examples
(https://github.com/AmirHosseinNamadchi/OpenSeesPy-Examples): the three-DOF
spring chain of Bathe and Noh (2012) driven by an imposed displacement
sin(1.2 t) at its first node. The OpenSees calls below are the notebook's
``build_model`` and ``do_dynamic_analysis``, unchanged; only the printing and
plotting are left out, and the displacement, velocity and acceleration of nodes
2 and 3 at every step of both integrators (Newmark average acceleration and
TRBDF2) are written to ``bathe_model_problem.reference.json`` with 17 significant
digits.

Copyright (c) 2020 Amir Hossein Namadchi. Used under the MIT License: see
examples/data/namadchi/LICENSE.

Run from the repository root with OpenSeesPy 3.8.0.0:
    python tests/data/namadchi/bathe_model_problem_reference.py
"""

from __future__ import annotations

import json
from importlib.metadata import version
from pathlib import Path

import numpy as np
import openseespy.opensees as ops

m = 1
KN = 1
s = 1
kg = KN * (s**2) / m

m_1, m_2, m_3 = 0 * kg, 1 * kg, 1 * kg
E_1, E_2 = (10.0**7) * (KN / m**2), 1.0 * (KN / m**2)


def d_p(t):  # type: ignore[no-untyped-def]
    return np.sin(1.2 * t) * m


dt = 0.2618
time = 10


def build_model() -> None:
    ops.wipe()
    ops.model("basic", "-ndm", 1, "-ndf", 1)
    [ops.node(n + 1, 0.0) for n in range(3)]
    ops.uniaxialMaterial("Elastic", 1, E_1)
    ops.uniaxialMaterial("Elastic", 2, E_2)
    ops.element("zeroLength", 1, *[1, 2], "-mat", 1, "-dir", 1)
    ops.element("zeroLength", 2, *[2, 3], "-mat", 2, "-dir", 1)
    [ops.mass(n + 1, mass) for n, mass in enumerate([m_1, m_2, m_3])]


def do_dynamic_analysis(time, dt, integrator_params):  # type: ignore[no-untyped-def]
    build_model()
    time_domain = np.arange(0, time, dt)
    ops.timeSeries(
        "Path", 1, "-dt", dt, "-values", *np.vectorize(d_p)(time_domain), "-time", *time_domain
    )
    ops.pattern("Plain", 1, 1)
    ops.sp(1, 1, 1)
    ops.constraints("Transformation")
    ops.numberer("Plain")
    ops.system("ProfileSPD")
    ops.algorithm("Linear")
    ops.integrator(*integrator_params)
    ops.analysis("Transient")
    time_lst = [0]
    res_node_2 = [[0, 0, 0]]
    res_node_3 = [[0, 0, 0]]
    for _ in range(len(time_domain)):
        ops.analyze(1, dt)
        time_lst.append(ops.getTime())
        res_node_2.append([ops.nodeDisp(2, 1), ops.nodeVel(2, 1), ops.nodeAccel(2, 1)])
        res_node_3.append([ops.nodeDisp(3, 1), ops.nodeVel(3, 1), ops.nodeAccel(3, 1)])
    return {
        "time_list": np.array(time_lst),
        "Node 2": np.array(res_node_2),
        "Node 3": np.array(res_node_3),
    }


def _floats(values) -> list[float]:  # type: ignore[no-untyped-def]
    return [float(v) for v in values]


def main() -> None:
    out: dict[str, object] = {
        "source": "Bathe Model Problem.ipynb, AmirHosseinNamadchi/OpenSeesPy-Examples",
        "opensees": "OpenSeesPy " + version("openseespy"),
        "series_times": _floats(np.arange(0, time, dt)),
        "series_values": _floats(np.vectorize(d_p)(np.arange(0, time, dt))),
    }
    for key, params in (("newmark", ["Newmark", 0.5, 0.25]), ("trbdf2", ["TRBDF2"])):
        res = do_dynamic_analysis(time, dt, params)
        out[key] = {
            "time": _floats(res["time_list"]),
            **{
                f"node{n}_{q}": _floats(res[f"Node {n}"][:, i])
                for n in (2, 3)
                for i, q in enumerate(("disp", "vel", "accel"))
            },
        }
    path = Path(__file__).with_name("bathe_model_problem.reference.json")
    path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
