"""Pick, snap and Zoom Window are exact at 100, 125 and 150 percent display scale.

Qt hands the canvas logical pixels; VTK works in device pixels. On a scaled
display the two differ, and an odd logical size is a fractional number of
device pixels (361 at 1.25 is 451.25) while the render window has whole rows.
Each scale runs in its own process (`canvas_pointer_probe.py`), because the
device pixel ratio is fixed for a process: ``QT_ENABLE_HIGHDPI_SCALING=0``
leaves the real display out and ``QT_SCALE_FACTOR`` sets the ratio.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

PROBE = Path(__file__).with_name("canvas_pointer_probe.py")


@pytest.mark.gui
@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5], ids=["100", "125", "150"])
def test_pick_snap_and_zoom_land_under_the_pointer(scale) -> None:  # type: ignore[no-untyped-def]
    env = dict(os.environ)
    for name in ("QT_SCREEN_SCALE_FACTORS", "QT_DEVICE_PIXEL_RATIO"):
        env.pop(name, None)
    env.update(QT_ENABLE_HIGHDPI_SCALING="0", QT_SCALE_FACTOR=str(scale), QT_FONT_DPI="96")
    run = subprocess.run(
        [sys.executable, str(PROBE)],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
        check=False,
    )
    lines = [line for line in run.stdout.splitlines() if line.startswith("{")]
    assert len(lines) == 1, run.stdout + run.stderr
    probe = json.loads(lines[0])
    assert probe["scale"] == pytest.approx(scale)
    assert probe["logical"] == [601, 361], "the screen cut the window: the sizes are not fractional"

    # A click on the joint picks the joint; 3 px beside the member picks the member.
    assert probe["pick_joint"] == [2]
    assert probe["pick_member"] == [7]

    snap = probe["snap"]
    # Near a joint the marker sits on the joint, near a midpoint on the midpoint ...
    assert snap["joint"]["kind"] == "node"
    assert snap["joint"]["point"] == pytest.approx([10.0, 0.0, 0.0], abs=1e-9)
    assert snap["midpoint"]["kind"] == "midpoint"
    assert snap["midpoint"]["point"] == pytest.approx([10.0, 3.0, 0.0], abs=1e-9)
    # ... and on empty ground exactly under the pointer.
    assert snap["plane"]["kind"] == "plane"
    assert snap["plane"]["marker_to_pointer_px"] < 1e-3

    # The click lands where the marker was.
    assert probe["click_midpoint"] == pytest.approx([10.0, 3.0, 0.0], abs=1e-9)
    # The centre of the viewport is the focal point on the working plane.
    assert probe["plane_centre"] == pytest.approx([6.0, 2.0, 0.0], abs=1e-6)
    # Zoom Window centres the point under the rectangle's centre.
    assert probe["zoom_window_centre_px"] < 1e-3
