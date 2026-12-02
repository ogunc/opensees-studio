"""The curved arch snap-through example against the original script it was solved from.

Example by Amir Hossein Namadchi (AmirHosseinNamadchi/OpenSeesPy-Examples, MIT
License), after Chandra et al. (2015). The case runs through the analysis CLI
(150 000 steps of TRBDF2 with Newton iterations, about a minute) and is
compared with the notebook's own calls in OpenSeesPy: the crown's vertical
displacement every 10th step, its minimum, its last value and the step at which
it snaps through, and the sway and rotation of joint 6 every 100th step.

The difference grows from 1e-15 before the jump to about 1e-8 at the end,
and only through round-off: the application writes the element in its section
form (``section Elastic``, then ``elasticBeamColumn`` with the section tag, so
OpenSees holds E = 1, A = EA, I = EI), the notebook with E, A and I, and the
corotational formulation rounds the two differently in the last digit. The
snap-through amplifies that. The reference also holds the notebook run with
the section form and the example's three-point load
(``section_form_crown_uy``): the application gives it exactly.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy")

from examples import curved_arch as example

from tests.integration._namadchi import reference, relative_difference, run_cli

TOLERANCE = 1e-6
"""1.3e-8 on Linux, where the reference was written; 1.1e-7 on the Windows CI runner,
whose OpenSeesPy build rounds differently and the snap-through amplifies it."""
SAME_BUILD = sys.platform.startswith("linux")
"""The reference comes from the Linux build: only there can the section form match it bit for bit."""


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
def test_the_difference_is_the_section_form_of_the_element(solved: object) -> None:
    ref = reference("curved_arch")
    crown = solved.node_disp_history(example.CROWN)[:, 1]  # type: ignore[attr-defined]
    every = ref["crown_every"]
    difference = relative_difference(crown[every - 1 :: every], ref["section_form_crown_uy"])
    assert difference == 0.0 if SAME_BUILD else difference < TOLERANCE
