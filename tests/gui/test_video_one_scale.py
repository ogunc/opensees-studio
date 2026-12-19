"""An exported video has one deformation scale: pixels are proportional to the response."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import h5py
import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
pytest.importorskip("imageio")

from PySide6.QtWidgets import QFileDialog

from opensees_studio.core import ElasticBeamColumn, ElasticSection, Node, Project
from opensees_studio.services.results import ModalResults, TransientResults
from opensees_studio.services.transient_shapes import TransientShapes
from opensees_studio.views.controllers import display as display_module
from opensees_studio.views.dialogs.export_animation import (
    AnimationOptions,
    ExportAnimationDialog,
)

pytestmark = pytest.mark.gui

HEIGHT = 4.0
DT = 0.05
#: Two cycles of a 1 Hz sine whose second cycle is half the first.
TIME = np.arange(41) * DT
RESPONSE = np.where(TIME <= 1.0, 0.02, 0.01) * np.sin(2.0 * np.pi * TIME)
MAGENTA = "#ff00ff"


def _project() -> Project:
    """A 4 m mast, drawn thin, with its joints in magenta."""
    return Project(
        ndm=3,
        ndf=6,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True,) * 6),
            Node(id=2, coords=(0.0, 0.0, HEIGHT)),
        ],
        sections=[ElasticSection(id=1, E=200e9, A=1e-2, Iz=1e-5, Iy=1e-5, G=8e10, J=1e-5)],
        elements=[ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1)],
    )


def _results(tmp_path: Path) -> TransientResults:
    path = tmp_path / "harmonic.h5"
    top = np.zeros((len(TIME), 6))
    top[:, 0] = RESPONSE
    with h5py.File(path, "w") as f:
        f.create_dataset("time", data=TIME)
        f.create_dataset("nodes/1/disp", data=np.zeros((len(TIME), 6)))
        f.create_dataset("nodes/2/disp", data=top)
    return TransientResults(
        case_id=1,
        case_name="SINE",
        h5_path=path,
        n_steps=len(TIME),
        dt=DT,
        n_steps_requested=len(TIME),
    )


@pytest.fixture
def window(qtbot, no_old_windows, tmp_path, monkeypatch):  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    mw.resize(1100, 900)
    mw.show()
    qtbot.wait(50)
    mw._vm.adopt(_project())
    canvas = mw._canvas
    canvas.set_view_settings(
        canvas.view_settings.with_changes(
            node_color=MAGENTA, show_grids=False, show_supports=False, show_frames=False
        )
    )
    canvas.view_xz()
    canvas.enable_parallel_projection()
    canvas.reset_camera()
    canvas.camera.Zoom(0.8)
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(tmp_path / "v.gif"), ""))
    )
    yield mw


def _capture(monkeypatch: pytest.MonkeyPatch) -> list[np.ndarray]:
    """The frames handed to the video writer."""
    import imageio.v3 as iio

    frames: list[np.ndarray] = []
    monkeypatch.setattr(iio, "imwrite", lambda _path, images, **_k: frames.extend(images))
    return frames


def _tip_x(frame: np.ndarray) -> float:
    """Column of the centre of the upper joint's marker."""
    rgb = frame.astype(int)
    mask = (rgb[:, :, 0] > 120) & (rgb[:, :, 2] > 120) & (rgb[:, :, 1] < 90)
    rows, columns = np.nonzero(mask)
    assert rows.size, "the joints are not drawn"
    upper = rows < (rows.min() + rows.max()) / 2.0
    return float(columns[upper].mean())


def _export(
    window: Any, monkeypatch: pytest.MonkeyPatch, results: TransientResults, scale: float | None
) -> tuple[list[np.ndarray], float]:
    """Export every step; returns the frames and the scale used."""
    frames = _capture(monkeypatch)
    used: list[float] = []

    def ask(shapes: TransientShapes, _parent: object) -> AnimationOptions:
        dialog = ExportAnimationDialog(shapes)
        dialog.set_every(1)
        if scale is not None:
            dialog.set_scale(scale)
        options = dialog.options()
        dialog.deleteLater()
        used.append(options.scale)
        return options

    monkeypatch.setattr(display_module, "ask_animation_options", ask)
    window.results.latest = results
    window.display.export_th_animation()
    assert len(frames) == len(TIME)
    return frames, used[0]


def test_peak_pixels_are_proportional_to_the_response(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    frames, scale = _export(window, monkeypatch, _results(tmp_path), None)
    assert scale == pytest.approx(0.1 * HEIGHT / 0.02)  # the largest response of the range
    assert len({frame.shape for frame in frames}) == 1

    pixels = np.array([_tip_x(frame) for frame in frames])
    moved = pixels - pixels[0]
    # Pixels per metre of response, from all the frames; every frame fits it.
    factor = float(moved @ RESPONSE / (RESPONSE @ RESPONSE))
    assert abs(factor) * 0.02 > 15.0  # visible
    np.testing.assert_allclose(moved, factor * RESPONSE, atol=1.5)
    first, second = np.abs(moved[:21]).max(), np.abs(moved[21:]).max()
    assert second / first == pytest.approx(0.5, abs=0.06)  # half the amplitude, half the pixels


def test_a_typed_scale_overrides_the_automatic_one(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    results = _results(tmp_path)
    auto, scale = _export(window, monkeypatch, results, None)
    half, typed = _export(window, monkeypatch, results, scale / 2.0)
    assert typed == pytest.approx(scale / 2.0)
    peak = int(np.argmax(np.abs(RESPONSE)))
    moved_auto = _tip_x(auto[peak]) - _tip_x(auto[0])
    moved_half = _tip_x(half[peak]) - _tip_x(half[0])
    assert moved_half / moved_auto == pytest.approx(0.5, abs=0.06)


def test_the_frames_carry_scale_and_time_and_the_view_comes_back(
    window, tmp_path, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    canvas = window._canvas
    notes: list[str] = []
    original = canvas.set_frame_note
    monkeypatch.setattr(
        canvas, "set_frame_note", lambda text: (notes.append(text or ""), original(text))[1]
    )
    camera = canvas.camera_position
    _frames, scale = _export(window, monkeypatch, _results(tmp_path), None)

    assert notes[0] == f"Scale {scale:.4g} · t = 0.00 s"
    assert notes[10] == f"Scale {scale:.4g} · t = 0.50 s"
    assert len({note.split(" · ")[0] for note in notes[:-1]}) == 1  # one scale
    assert notes[-1] == "" and not canvas._frame_note.visible
    assert canvas._renderer.mode.value == "model"
    for before, after in zip(camera, canvas.camera_position, strict=True):
        np.testing.assert_allclose(before, after)


def test_the_automatic_scale_belongs_to_the_range(qtbot, tmp_path) -> None:  # type: ignore[no-untyped-def]
    shapes = TransientShapes(_project(), _results(tmp_path))
    dialog = ExportAnimationDialog(shapes)
    qtbot.addWidget(dialog)
    whole = dialog.options()
    assert (whole.first, whole.last) == (0, 40)
    dialog.set_range(1.05, 2.0)
    part = dialog.options()
    assert (part.first, part.last) == (21, 40)
    assert part.scale == pytest.approx(2.0 * whole.scale)  # half the peak
    dialog.set_every(5)
    assert dialog.options().steps == [21, 26, 31, 36]
    dialog.set_scale(7.0)
    dialog.set_range(0.0, 2.0)
    assert dialog.options().scale == pytest.approx(7.0)


def test_a_mode_shape_video_is_a_sine_too(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Every frame used to be normalised by itself: the mode jumped between two shapes."""
    frames = _capture(monkeypatch)
    window.results.latest = ModalResults(
        case_id=2,
        case_name="MODES",
        eigenvalues=np.array([(2.0 * np.pi) ** 2]),
        mode_shapes={1: {1: np.zeros(6), 2: np.array([1.0, 0, 0, 0, 0, 0])}},
    )
    window.display.show_mode_shape()
    animator = window.display.dock.widget()
    animator._scale.setValue(3.0)
    window.display._export_mode_shape(
        animator,
        lambda mode, scale, phase: window._canvas._renderer.set_mode(
            display_module.RendererMode.MODAL,
            display_module.modal_to_deformation(
                window._vm.project, window.results.latest, mode=mode, scale=scale, phase=phase
            ),
        ),
    )
    assert len(frames) == 60
    pixels = np.array([_tip_x(frame) for frame in frames])
    phase = np.sin(2.0 * np.pi * np.arange(60) / 60)
    moved = pixels - pixels[0]
    factor = float(moved @ phase / (phase @ phase))
    assert abs(factor) > 15.0
    np.testing.assert_allclose(moved, factor * phase, atol=1.5)
    assert not window._canvas._frame_note.visible
