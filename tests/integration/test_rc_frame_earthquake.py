"""Integration test: RC Frame Earthquake example (OpenSees Ex 3.3)."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

pytest.importorskip("openseespy")

from opensees_studio.services import load_project, save_project
from opensees_studio.services.opensees_runner import OpenSeesRunner

#: Peak |Ux| of node 3 (in) over the record, about 1.1 % drift on the 144 in column.
#: It is 1.650 in at dt / 2, so the run converges in the time step too.
PEAK_ROOF_UX = 1.644


def _run(proj, results_dir: Path):  # type: ignore[no-untyped-def]
    return OpenSeesRunner(proj).run(proj.analyses[0], results_dir=results_dir)


def _peak_roof_ux(result) -> float:  # type: ignore[no-untyped-def]
    return float(max(abs(v) for v in result.node_disp_history(3)[:, 0]))


@pytest.fixture(scope="module")
def eq_result(tmp_path_factory):  # type: ignore[no-untyped-def]
    """Build, round-trip and run the example once for every test in this module."""
    from examples.rc_frame_earthquake import build_rc_frame_earthquake

    proj = build_rc_frame_earthquake()
    proj.validate_references()

    osmodel = tmp_path_factory.mktemp("eq_model") / "eq.osmodel"
    save_project(proj, osmodel)
    reloaded = load_project(osmodel)
    reloaded.validate_references()

    return _run(reloaded, Path(tempfile.mkdtemp(prefix="eq_")))


def test_rc_frame_earthquake_covers_the_record(eq_result) -> None:  # type: ignore[no-untyped-def]
    """The run covers the whole 4-second record.

    With damping on the current tangent (``rayleigh_beta_k``) instead of the
    committed stiffness the run stalled at t = 0.99 s.
    """
    from examples.rc_frame_earthquake import N_PTS

    result = eq_result
    assert result.n_steps == N_PTS, f"Only {result.n_steps}/{N_PTS} steps"
    assert not result.early_stop
    assert _peak_roof_ux(result) == pytest.approx(PEAK_ROOF_UX, rel=0.01)


@pytest.mark.parametrize("nudge", [1e-9, -1e-9])
def test_a_1e9_nudge_of_the_record_still_covers_it_with_the_same_peak(
    eq_result,  # type: ignore[no-untyped-def]
    nudge: float,
) -> None:
    """The run is not balanced on round-off.

    Before the damping moved to the committed stiffness, rounding the record by
    5e-7 g moved the stop from step 193 to step 99. A relative change of 1e-9 of
    every acceleration must still cover the record, within 1 % of the peak.
    """
    from examples.rc_frame_earthquake import N_PTS, build_rc_frame_earthquake

    proj = build_rc_frame_earthquake()
    record = proj.time_series[1]
    record.values = [v * (1.0 + nudge) for v in record.values]
    nudged = _run(proj, Path(tempfile.mkdtemp(prefix="eq_nudge_")))

    assert nudged.n_steps == N_PTS
    assert not nudged.early_stop
    assert _peak_roof_ux(nudged) == pytest.approx(_peak_roof_ux(eq_result), rel=0.01)


def test_rc_frame_earthquake_runs_and_has_oscillatory_response(eq_result) -> None:  # type: ignore[no-untyped-def]
    """Synthetic ground motion produces bounded, oscillatory response."""
    result = eq_result

    # Node 3 Ux history: bounded, non-trivial, some positive AND some
    # negative (oscillation confirms the base excitation actually
    # propagated through the mass + damping chain, not a one-shot push).
    h3 = result.node_disp_history(3)
    ux = h3[:, 0]
    assert max(ux) > 0.05, f"max Ux {max(ux):.4f} too small — did excitation apply?"
    assert min(ux) < -0.05, f"min Ux {min(ux):.4f} — no negative excursion"
    # About 1.1 % drift (1.64 in on 144 in); the run converges in dt (1.65 in
    # at dt / 2), so 2 % of the column height is a wide but meaningful bound.
    assert max(abs(ux)) < 0.02 * 144.0, f"|Ux|_max = {max(abs(ux)):.2f} exceeds 2% drift"

    # Uy on the top nodes — small compared to Ux (gravity holds, base
    # excitation is horizontal).
    uy = h3[:, 1]
    assert max(abs(uy)) < 1.0, f"max |Uy| = {max(abs(uy)):.4f} in too large"
