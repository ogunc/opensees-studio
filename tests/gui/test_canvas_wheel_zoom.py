"""The mouse wheel zooms towards the point under the pointer, at 100, 125 and 150 percent.

SAP2000 and ETABS keep the point under the pointer where it is when the wheel
turns; VTK's trackball style zooms towards the centre of the view. Each scale
runs in its own process (``canvas_wheel_probe.py``), as in
``test_canvas_pointer_scale.py``: the device pixel ratio is fixed for a process.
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

PROBE = Path(__file__).with_name("canvas_wheel_probe.py")


@pytest.mark.gui
@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5], ids=["100", "125", "150"])
def test_the_wheel_keeps_the_point_under_the_pointer(scale) -> None:  # type: ignore[no-untyped-def]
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
    assert probe["logical"] == [601, 361], "the screen cut the window"

    for key, case in probe["pointer"].items():
        # A step in and a step out each leave the target within a device pixel.
        assert case["moved_px"]["in"] <= 1.0, (key, case)
        assert case["moved_px"]["out"] <= 1.0, (key, case)
    for key, case in probe["vtk"].items():
        # VTK's own wheel moved every one of these targets by several pixels:
        # the probe would catch a return to it.
        assert case["moved_px"]["in"] > 5.0, (key, case)
    # The speed is VTK's: 1.21 per notch.
    assert probe["step_factor"] == pytest.approx(1.21, rel=1e-9)
