"""The application icon is set, ships with the package and reaches the windows."""

from __future__ import annotations

import subprocess
import sys

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox

from opensees_studio.views import app_icon

pytestmark = pytest.mark.gui


def test_every_size_ships_and_is_not_blank(qapp) -> None:
    for size in app_icon.SIZES:
        image = QImage(str(app_icon.BRANDING / f"icon_{size}.png"))
        assert (image.width(), image.height()) == (size, size)
        assert image.pixelColor(0, 0).alpha() < 200  # cut out along the rounded corners
        assert image.pixelColor(size // 2, size // 20).alpha() == 255
        centre = {image.pixelColor(x, size // 2).name() for x in range(size // 4, 3 * size // 4)}
        assert len(centre) > 3
    icon = app_icon.application_icon()
    assert not icon.isNull()
    assert icon.actualSize(QSize(256, 256)) == QSize(256, 256)


def test_the_files_of_the_bundles_are_there() -> None:
    assert (app_icon.BRANDING / "icon.ico").read_bytes()[:4] == b"\0\0\1\0"
    assert (app_icon.BRANDING / "icon.icns").read_bytes()[:4] == b"icns"


def test_the_application_sets_its_icon_and_its_taskbar_identity() -> None:
    """``app.run`` as it is, up to the window it would build."""
    script = (
        "import sys\n"
        "from PySide6.QtCore import QSettings\n"
        "from PySide6.QtWidgets import QApplication, QWidget\n"
        "import opensees_studio.app as a\n"
        "def build(app, splash, stages):\n"
        "    window = QWidget()\n"
        "    ok = not app.windowIcon().isNull() and not window.windowIcon().isNull()\n"
        "    if sys.platform == 'win32':\n"
        "        import ctypes\n"
        "        text = ctypes.c_wchar_p()\n"
        "        ctypes.windll.shell32.GetCurrentProcessExplicitAppUserModelID("
        "ctypes.byref(text))\n"
        "        from opensees_studio.views.app_icon import APP_USER_MODEL_ID\n"
        "        ok = ok and text.value == APP_USER_MODEL_ID\n"
        "    print('icon', ok)\n"
        "    from PySide6.QtCore import QTimer\n"
        "    QTimer.singleShot(0, app.quit)\n"
        "    return window\n"
        "a._build_window = build\n"
        "a.run(['test'])\n"
    )
    out = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=120, check=False
    )
    assert "icon True" in out.stdout, out.stderr


def test_the_about_box_shows_the_icon(qtbot, monkeypatch) -> None:
    from opensees_studio.views.main_window import MainWindow

    previous = QApplication.windowIcon()
    QApplication.setWindowIcon(app_icon.application_icon())
    window = MainWindow()
    qtbot.addWidget(window)
    shown: list[QMessageBox] = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: shown.append(box) or 0)
    try:
        window._act_about.trigger()
        assert len(shown) == 1
        assert not shown[0].iconPixmap().isNull()
        assert "OpenSees Studio" in shown[0].text()
        assert shown[0].findChildren(QLabel)
    finally:
        QApplication.setWindowIcon(previous)
        window.close()
