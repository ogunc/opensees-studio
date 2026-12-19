"""Reference results of the two-storey steel moment frame, from the original script.

The model and analyses are those of "Two Story Steel MRF (FGU)" (December 2021)
by Amir Hossein Namadchi, in the repository AmirHosseinNamadchi/OpenSeesPy-Examples
(https://github.com/AmirHosseinNamadchi/OpenSeesPy-Examples), a Python version of
the Tcl model Fernando Gutierrez Urzua presents on his YouTube channel. The
notebook's ``build_model``, ``run_gravity``, ``run_modal``, ``run_pushover``,
``run_time_history`` and ``reset_analysis`` are below unchanged, and they are
called in the order of its cells. Two things are added, and neither changes the
analysis: recorders that write every quantity compared with 17 significant
digits (``-precision 17``) beside the notebook's own, and the count of time
steps the time history takes. The results go to
``steel_mrf_2storey.reference.json``.

The pushover's lateral load is ``m_1`` times the first mode shape as the
notebook reads it back from its recorder file (6 significant digits), and the
time history's Rayleigh coefficients come from the periods it wrote with
``{:2.6e}``; both are written to the reference so the example can type them in.

One run is not the notebook's: the time history again with the 2-norm in its
convergence test instead of the max-norm the notebook asks for
(``history_disp_norm2``), to show where the difference of the example comes from.

The ground motion is the notebook's ``FGU_2SSMRF_files/acc_1.txt``, kept as
``examples/data/namadchi/fgu_acc_1.txt``.

Copyright (c) 2020 Amir Hossein Namadchi. Used under the MIT License: see
examples/data/namadchi/LICENSE.

Run from the repository root with OpenSeesPy 3.8.0.0 (about a minute):
    python tests/data/namadchi/steel_mrf_2storey_reference.py
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from importlib.metadata import version
from pathlib import Path

import numpy as np
import openseespy.opensees as ops

HERE = Path(__file__).resolve().parent
RECORD = HERE.parents[2] / "examples" / "data" / "namadchi" / "fgu_acc_1.txt"
P = ["-precision", 17]
PUSHOVER_EVERY = 50
HISTORY_EVERY = 10
COUNT = {"time_history_steps": 0}


def W_section(section, sec_tag, mat_tag, nf_dw, nf_tw, nf_bf, nf_tf):  # type: ignore[no-untyped-def]
    d, bf = section["d"], section["bf"]
    tf, tw = section["tf"], section["tw"]
    dw = d - 2 * tf
    y1, y2, y3, y4 = -d / 2, -dw / 2, dw / 2, d / 2
    z1, z2, z3, z4 = -bf / 2, -tw / 2, tw / 2, bf / 2
    ops.section("Fiber", sec_tag)
    ops.patch("quad", mat_tag, nf_bf, nf_tf, *[y1, z4], *[y1, z1], *[y2, z1], *[y2, z4])
    ops.patch("quad", mat_tag, nf_tw, nf_dw, *[y2, z3], *[y2, z2], *[y3, z2], *[y3, z3])
    ops.patch("quad", mat_tag, nf_bf, nf_tf, *[y3, z4], *[y3, z1], *[y4, z1], *[y4, z4])


def build_model():  # type: ignore[no-untyped-def]
    m = 1.0
    KN = 1.0
    sec = 1.0
    mm = 0.001 * m
    cm = 0.01 * m
    ton = KN * (sec**2) / m
    ops.wipe()
    ops.model("basic", "-ndm", 2, "-ndf", 3)
    L_x = 6.0 * m
    L_y = 3.5 * m
    node_coords = np.array(
        [
            [0, 0], [L_x, 0], [0, L_y], [L_x, L_y], [0, 2 * L_y], [L_x, 2 * L_y],
            [0, L_y], [L_x, L_y], [0, 2 * L_y], [L_x, 2 * L_y],
        ]
    )  # fmt: skip
    connectivity = [
        [1, 3],
        [2, 4],
        [3, 5],
        [4, 6],
        [7, 8],
        [9, 10],
        [7, 3],
        [8, 4],
        [9, 5],
        [10, 6],
    ]
    all_the_beams = [5, 6]
    all_the_cols = [1, 2, 3, 4]
    all_the_hinges = [7, 8, 9, 10]
    mat_S355 = {
        "ID": "Steel01",
        "matTag": 1,
        "Fy": (3.55e5) * (KN / m**2),
        "E0": (2.1e8) * (KN / m**2),
        "b": 0.01,
    }
    mat_lignos = {
        "ID": "Bilin", "matTag": 2, "K0": (64033.2) * (KN / m),
        "as_Plus": 0.00203545752454409, "as_Neg": 0.00203545752454409,
        "My_Plus": 101.175 * (KN * m), "My_Neg": -101.175 * (KN * m),
        "Lamda_S": 1.50476106091578, "Lamda_C": 1.50476106091578,
        "Lamda_A": 1.50476106091578, "Lamda_K": 1.50476106091578,
        "c_S": 1, "c_C": 1, "c_A": 1, "c_K": 1,
        "theta_p_Plus": 0.0853883552651735, "theta_p_Neg": 0.0853883552651735,
        "theta_pc_Plus": 0.234610805942179, "theta_pc_Neg": 0.234610805942179,
        "Res_Pos": 0.4, "Res_Neg": 0.4, "theta_u_Plus": 0.4, "theta_u_Neg": 0.4,
        "D_Plus": 1, "D_Neg": 1,
    }  # fmt: skip
    sections = {
        "IPE220": {"d": 220.0 * mm, "tw": 5.9 * mm, "bf": 110.0 * mm, "tf": 9.2 * mm,
                   "A": 33.4 * (cm**2), "I1": 2772.0 * (cm**4), "I2": 205.0 * (cm**4)},
        "HE180B": {"d": 180.0 * mm, "tw": 8.5 * mm, "bf": 180.0 * mm, "tf": 14.0 * mm,
                   "A": 65.3 * (cm**2), "I1": 3830.0 * (cm**4), "I2": 1360.0 * (cm**4)},
    }  # fmt: skip
    [ops.node(n + 1, *node_coords[n]) for n in range(len(node_coords))]
    [ops.fix(n, 1, 1, 1) for n in [1, 2]]
    ops.equalDOF(3, 7, *[1, 2])
    ops.equalDOF(4, 8, *[1, 2])
    ops.equalDOF(5, 9, *[1, 2])
    ops.equalDOF(6, 10, *[1, 2])
    ops.uniaxialMaterial(*mat_S355.values())
    ops.uniaxialMaterial(*mat_lignos.values())
    W_section(sections["HE180B"], 1, mat_S355["matTag"], *[4, 2, 4, 2])
    ops.geomTransf("PDelta", 1)
    [
        ops.element("elasticBeamColumn", e, *connectivity[e - 1], sections["IPE220"]["A"],
                    mat_S355["E0"], sections["IPE220"]["I1"], 1)
        for e in all_the_beams
    ]  # fmt: skip
    [ops.element("nonlinearBeamColumn", e, *connectivity[e - 1], 4, 1, 1) for e in all_the_cols]
    [
        ops.element("zeroLength", e, *connectivity[e - 1], "-mat", mat_lignos["matTag"], "-dir", 6)
        for e in all_the_hinges
    ]
    global m_1
    D_L = 20.0 * (KN / m)
    C_L = 50.0 * (KN)
    m_1 = 75.0 * ton
    loaded_nodes = [3, 4, 5, 6]
    loaded_elems = [5, 6]
    ops.timeSeries("Linear", 1, "-factor", 1.0)
    ops.pattern("Plain", 1, 1)
    [ops.load(n, *[0, -C_L, 0]) for n in loaded_nodes]
    ops.eleLoad("-ele", *loaded_elems, "-type", "-beamUniform", -D_L)
    [ops.mass(n, *[m_1 * 0.5, 0, 0]) for n in loaded_nodes]


def run_gravity(steps=10):  # type: ignore[no-untyped-def]
    ops.initialize()
    ops.recorder(
        "Node",
        "-file",
        "FGU_2SSMRF_files/Gravity_Reactions.out",
        "-time",
        "-node",
        *[1, 2],
        "-dof",
        *[1, 2, 3],
        "reaction",
    )
    # Added: full precision.
    ops.recorder(
        "Node",
        "-file",
        "full/gravity_reactions.out",
        *P,
        "-time",
        "-node",
        1,
        2,
        "-dof",
        1,
        2,
        3,
        "reaction",
    )
    ops.recorder(
        "Node",
        "-file",
        "full/gravity_disp.out",
        *P,
        "-time",
        "-node",
        3,
        4,
        5,
        6,
        "-dof",
        1,
        2,
        3,
        "disp",
    )
    ops.recorder(
        "Element", "-file", "full/gravity_forces.out", *P, "-time", "-eleRange", 1, 10, "localForce"
    )
    ops.constraints("Plain")
    ops.numberer("RCM")
    ops.system("ProfileSPD")
    ops.test("NormDispIncr", 1.0e-6, 100, 0, 2)
    ops.algorithm("Newton")
    ops.integrator("LoadControl", 0.1)
    ops.analysis("Static")
    ops.record()
    ops.analyze(steps)


def run_modal(n_evs=2):  # type: ignore[no-untyped-def]
    ops.initialize()
    ops.recorder(
        "Node",
        "-file",
        "FGU_2SSMRF_files/ModalAnalysis_Node_EigenVectors_EigenVec1.out",
        "-node",
        *[1, 3, 5],
        "-dof",
        1,
        "eigen 1",
    )
    ops.recorder(
        "Node",
        "-file",
        "FGU_2SSMRF_files/ModalAnalysis_Node_EigenVectors_EigenVec2.out",
        "-node",
        *[1, 3, 5],
        "-dof",
        1,
        "eigen 2",
    )
    ops.constraints("Transformation")
    ops.numberer("Plain")
    ops.system("BandGen")
    ops.test("NormDispIncr", 1.0e-12, 25, 0, 2)
    ops.algorithm("Newton")
    ops.integrator("Newmark", 0.5, 0.25)
    ops.analysis("Transient")
    lamda = np.array(ops.eigen(n_evs))
    COUNT["eigenvalues"] = [float(v) for v in lamda]
    with open("FGU_2SSMRF_files/ModalAnalysis_Node_EigenVectors_EigenVal.out", "w") as eig_file:
        eig_file.write("lambda omega period frequency\n")
        for l in lamda:  # noqa: E741
            line_to_write = [l, l**0.5, 2 * np.pi / (l**0.5), (l**0.5) / (2 * np.pi)]
            eig_file.write("{:2.6e} {:2.6e} {:2.6e} {:2.6e}".format(*line_to_write))
            eig_file.write("\n")
    ops.record()


def run_pushover(steps=5000):  # type: ignore[no-untyped-def]
    ops.recorder(
        "Node",
        "-file",
        "FGU_2SSMRF_files/Pushover_Horizontal_Reactions.out",
        "-time",
        "-node",
        *[1, 2],
        "-dof",
        1,
        "reaction",
    )
    ops.recorder(
        "Node",
        "-file",
        "FGU_2SSMRF_files/Pushover_Story_Displacement.out",
        "-time",
        "-node",
        *[3, 5],
        "-dof",
        1,
        "disp",
    )
    # Added: full precision.
    ops.recorder(
        "Node",
        "-file",
        "full/pushover_reactions.out",
        *P,
        "-time",
        "-node",
        1,
        2,
        "-dof",
        1,
        2,
        3,
        "reaction",
    )
    ops.recorder(
        "Node", "-file", "full/pushover_disp.out", *P, "-time", "-node", 3, 5, "-dof", 1, "disp"
    )
    ops.recorder(
        "Element",
        "-file",
        "full/pushover_forces.out",
        *P,
        "-time",
        "-eleRange",
        1,
        10,
        "localForce",
    )
    tic = time.time()
    phi = np.abs(np.loadtxt("FGU_2SSMRF_files/ModalAnalysis_Node_EigenVectors_EigenVec1.out"))
    COUNT["phi"] = [float(v) for v in phi]
    ops.pattern("Plain", 2, 1)
    [ops.load(n, *[m_1 * phi[1], 0, 0]) for n in [3, 4]]
    [ops.load(n, *[m_1 * phi[2], 0, 0]) for n in [5, 6]]
    step = +1.0e-04
    number_of_steps = steps
    ops.constraints("Transformation")
    ops.numberer("RCM")
    ops.system("BandGen")
    ops.test("NormDispIncr", 0.000001, 100)
    ops.algorithm("NewtonLineSearch", True, 0.8, 1000, 0.1, 10.0)
    ops.integrator("DisplacementControl", 5, 1, step)
    ops.analysis("Static")
    ops.record()
    COUNT["pushover_ok"] = ops.analyze(number_of_steps)
    COUNT["pushover_seconds"] = time.time() - tic


def run_time_history(
    g_motion_id=1, scaling_id=1, lamda=1, acc_dir="FGU_2SSMRF_files/acc_1.txt", norm=0
):  # type: ignore[no-untyped-def]
    ops.recorder(
        "Node",
        "-file",
        "FGU_2SSMRF_files/TimeHistory_Story_Displacement."
        + str(g_motion_id)
        + "."
        + str(scaling_id)
        + ".out",
        "-time",
        "-node",
        *[3, 5],
        "-dof",
        1,
        "disp",
    )
    # Added: full precision.
    ops.recorder(
        "Node", "-file", "full/history_disp.out", *P, "-time", "-node", 3, 5, "-dof", 1, "disp"
    )
    ops.recorder(
        "Node",
        "-file",
        "full/history_reactions.out",
        *P,
        "-time",
        "-node",
        1,
        2,
        "-dof",
        1,
        "reaction",
    )
    ops.recorder(
        "Element", "-file", "full/history_hinges.out", *P, "-time", "-eleRange", 7, 10, "localForce"
    )
    omega = np.loadtxt("FGU_2SSMRF_files/ModalAnalysis_Node_EigenVectors_EigenVal.out", skiprows=1)[
        :, 1
    ]
    xis = np.array([0.03, 0.03])
    a_R, b_R = (
        2
        * ((omega[0] * omega[1]) / (omega[1] ** 2 - omega[0] ** 2))
        * (np.array([[omega[1], -omega[0]], [-1 / omega[1], 1 / omega[0]]]) @ xis)
    )
    COUNT["rayleigh"] = [float(a_R), float(b_R)]
    accelerogram = np.loadtxt(acc_dir)
    dt = 0.02
    n_steps = len(accelerogram)
    tol = 1.0e-6
    max_iter = 5000
    ops.test("NormDispIncr", tol, max_iter, 0, norm)
    ops.numberer("RCM")
    ops.system("BandGen")
    ops.timeSeries("Path", 2, "-dt", dt, "-values", *accelerogram, "-factor", lamda)
    ops.pattern("UniformExcitation", 3, 1, "-accel", 2)
    ops.constraints("Transformation")
    ops.integrator("Newmark", 0.5, 0.25)
    ops.rayleigh(a_R, b_R, 0.0, 0.0)
    ops.algorithm("NewtonLineSearch", True, False, False, False, 0.8, 100, 0.1, 10.0)
    ops.analysis("Transient")
    t = 0
    ok = 0
    final_time = ops.getTime() + n_steps * dt
    dt_analysis = 0.1 * dt
    while ok == 0 and t <= final_time:
        ok = ops.analyze(1, dt_analysis)
        t = ops.getTime()
        COUNT["time_history_steps"] += 1
    COUNT["time_history_ok"] = ok
    COUNT["time_history_dt"] = dt_analysis
    ops.wipe()


def reset_analysis():  # type: ignore[no-untyped-def]
    ops.setTime(0.0)
    ops.loadConst()
    ops.remove("recorders")
    ops.wipeAnalysis()


def _table(path: str, every: int = 1, first: int | None = None) -> list[list[float]]:
    """Rows ``first``, ``first + every``... of a recorder file (``first`` = ``every - 1``)."""
    rows = np.atleast_2d(np.loadtxt(path))
    start = every - 1 if first is None else first
    return [[float(v) for v in row] for row in rows[start::every]]


def main() -> None:
    work = Path(tempfile.mkdtemp())
    (work / "FGU_2SSMRF_files").mkdir()
    (work / "full").mkdir()
    shutil.copy(RECORD, work / "FGU_2SSMRF_files" / "acc_1.txt")
    os.chdir(work)
    # The cells of the notebook, in order.
    build_model()
    run_gravity()
    reset_analysis()
    ops.wipe()
    gravity = {k: _table(f"full/gravity_{k}.out") for k in ("reactions", "disp", "forces")}
    build_model()
    run_modal()
    reset_analysis()
    ops.wipe()
    build_model()
    run_gravity()
    reset_analysis()
    run_pushover()
    ops.wipe()
    # Every step of the curve (row 0 is the state after the gravity); the member
    # forces at that state and every 50th step.
    pushover = {k: _table(f"full/pushover_{k}.out") for k in ("reactions", "disp")}
    pushover["forces"] = _table("full/pushover_forces.out", PUSHOVER_EVERY, first=0)
    build_model()
    run_gravity()
    reset_analysis()
    run_time_history()
    ops.wipe()
    # Every 10th step (the 0.02 s of the record), and the peaks over every step.
    history = {
        k: _table(f"full/history_{k}.out", HISTORY_EVERY) for k in ("disp", "reactions", "hinges")
    }
    history["peaks"] = {
        k: [float(v) for v in np.abs(np.loadtxt(f"full/history_{k}.out")[:, 1:]).max(axis=0)]
        for k in ("disp", "reactions", "hinges")
    }
    # Not the notebook: the same time history with the 2-norm in the convergence test
    # (the notebook asks for the max-norm, 0), the only norm this application offers.
    steps = COUNT["time_history_steps"]
    build_model()
    run_gravity()
    reset_analysis()
    run_time_history(norm=2)
    ops.wipe()
    history_norm2 = _table("full/history_disp.out", HISTORY_EVERY)
    out = {
        "source": "Two Story Steel MRF (FGU).ipynb, AmirHosseinNamadchi/OpenSeesPy-Examples",
        "opensees": "OpenSeesPy " + version("openseespy"),
        "eigenvalues": COUNT["eigenvalues"],
        "phi": COUNT["phi"],
        "rayleigh": COUNT["rayleigh"],
        "pushover_ok": COUNT["pushover_ok"],
        "time_history_ok": COUNT["time_history_ok"],
        "time_history_steps": steps,
        "time_history_dt": COUNT["time_history_dt"],
        "pushover_every": PUSHOVER_EVERY,
        "history_every": HISTORY_EVERY,
        "gravity": gravity,
        "pushover": pushover,
        "history": history,
        "history_disp_norm2": history_norm2,
    }
    path = HERE / "steel_mrf_2storey.reference.json"
    path.write_text(json.dumps(out) + "\n", encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    print(f"pushover {COUNT['pushover_seconds']:.1f} s, history {steps} steps")


if __name__ == "__main__":
    main()
