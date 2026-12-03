"""The curved arch snap-through example against the original script it was solved from.

Example by Amir Hossein Namadchi (AmirHosseinNamadchi/OpenSeesPy-Examples, MIT
License), after Chandra et al. (2015). The case runs through the analysis CLI
(150 000 steps of TRBDF2 with Newton iterations, about a minute) and is
compared with the notebook's own calls in OpenSeesPy: the crown's vertical
displacement every 10th step, its minimum, its last value and the step at which
it snaps through, and the sway and rotation of joint 6 every 100th step.

The difference grows from 1e-15 before the jump to 4.5e-9 at the crown and 1.3e-8
in the sway of joint 6 at the end, and only
through round-off of the load: the notebook samples its ramp at every step
(150 000 values), the example gives it as three points, and the two
interpolations differ in the last digit of some steps' load, which the
snap-through amplifies. The reference also holds the notebook run with the
three-point load (``three_point_load_crown_uy``): the application gives it
exactly. (Until the elastic members were written with their properties inline
the difference was 1.3e-8: the section form rounds the last digit differently.)
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy")

from examples import curved_arch as example

from tests.integration._namadchi import reference, relative_difference, run_cli

SAME_BUILD = sys.platform.startswith("linux")
"""The reference comes from the Linux build: only there can the example match it bit for bit."""
TOLERANCE = 2e-8 if SAME_BUILD else 5e-7
"""Linux, where the reference was written: 4.5e-9 at the crown, 1.3e-8 in the sway of
joint 6 (the crown 1.3e-8 while the element was written in its section form). Windows and macOS: their OpenSeesPy builds round differently and the
snap-through amplifies it: 3.7e-8 (Windows) and 8.5e-8 (macOS) at the crown on the CI
runners, the sway of joint 6 about three times that (1.1e-7 on Windows with the section form)."""


@pytest.fixture(scope="module")
def solved(tmp_path_factory: pytest.TempPathFactory) -> object:
    out: Path = tmp_path_factory.mktemp("curved_arch")
    return run_cli("curved_arch", [example.SNAP], out)[example.SNAP]


@pytest.mark.slow
def test_the_snap_through_matches_the_original_script(solved: object) -> None:
    ref = reference("curved_arch")
    assert solved.n_steps == ref["steps"] == example.STEPS  # type: ignore[attr-defined]
    crown = solved.node_disp_history(example.CROWN)[:, 1]  # type: ignore[attr-defined]
    every = ref["crown_every"]
    assert relative_difference(crown[every - 1 :: every], ref["crown_uy"]) < TOLERANCE
    assert crown.min() == pytest.approx(ref["crown_uy_min"], rel=TOLERANCE)
    assert crown[-1] == pytest.approx(ref["crown_uy_last"], rel=TOLERANCE)
    # It jumps through at the same step, about 6.4 s.
    assert int(np.argmax(crown < -15.0)) + 1 == ref["crown_jump_step"]
    side = solved.node_disp_history(6)[ref["every"] - 1 :: ref["every"]]  # type: ignore[attr-defined]
    expected = np.array(ref["node6_ux_rz"])
    assert relative_difference(side[:, 0], expected[:, 0]) < TOLERANCE
    # A 2D rotation of the results is -1 times OpenSees' (core.plane).
    assert relative_difference(-side[:, 2], expected[:, 1]) < TOLERANCE


@pytest.mark.slow
def test_the_difference_is_the_three_point_load(solved: object) -> None:
    """The notebook with the example's three-point load is the example, to the last digit."""
    ref = reference("curved_arch")
    crown = solved.node_disp_history(example.CROWN)[:, 1]  # type: ignore[attr-defined]
    every = ref["crown_every"]
    difference = relative_difference(crown[every - 1 :: every], ref["three_point_load_crown_uy"])
    assert difference == 0.0 if SAME_BUILD else difference < TOLERANCE
