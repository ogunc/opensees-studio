"""Build the end-user desktop bundle and prove it can run an analysis.

Usage (from anywhere; paths are resolved from this file)::

    python packaging/build.py              # build + smoke test
    python packaging/build.py --no-smoke   # build only, quicker
    python packaging/build.py --zip        # also write dist/OpenSeesStudio-<os>.zip
                                           # (on macOS it holds OpenSeesStudio.app)
    python packaging/build.py --appimage-tool T --appimage-runtime R
                                           # wrap the bundle in an AppImage (Linux)
    python packaging/build.py --smoke-exe dist/OpenSeesStudio-x86_64.AppImage
                                           # smoke-test an existing executable

With ``OPENSEES_STUDIO_RELEASE_VERSION=v0.0.65`` (set by ``desktop.yml`` on a tag
build) every file name carries the version: ``OpenSeesStudio-0.0.65-linux.zip``,
``OpenSeesStudio-0.0.65-x86_64.AppImage``.

The smoke test is the part that matters. A frozen bundle can start and still
fail at the one thing a structural engineer needs it for: solving. The GUI
runs every analysis by re-running the bundle as the analysis CLI
(``opensees_studio.child_cli``), and a mistake there — a module that only
exists in the source tree, an engine folder the frozen interpreter cannot
load — is invisible until an actual run.

The bundle does not carry OpenSeesPy (ADR-0003), so the smoke test proves both
halves: the frozen CLI **without** a solver refuses with the message that sends
the user to Options > Solver, and the same CLI solves a bundled example once
OpenSeesPy is installed by the application's own installer
(``services.engine_install``, the code behind the in-app download) into a
temporary folder. ``--engine-dir`` reuses a folder already holding it, for a
build without network.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

PACKAGING_DIR = Path(__file__).resolve().parent
ROOT = PACKAGING_DIR.parent
SPEC = PACKAGING_DIR / "opensees-studio.spec"
APP_NAME = "OpenSeesStudio"
DIST = ROOT / "dist"
BUILD = ROOT / "build"

LINUX_DIR = PACKAGING_DIR / "linux"
APPDIR = BUILD / f"{APP_NAME}.AppDir"

#: macOS: the application bundle the spec wraps the folder in, and the icon
#: build.py renders for it before PyInstaller runs.
MAC_APP = DIST / f"{APP_NAME}.app"
MAC_ICNS = BUILD / "macos" / f"{APP_NAME}.icns"

#: Windows: the icon and the version resource build.py writes before
#: PyInstaller runs; the spec embeds both in ``OpenSeesStudio.exe`` when they
#: exist. An executable with no icon, no product name and no version is one of
#: the things antivirus heuristics count against a PyInstaller build, and the
#: product name and version are what SignPath requires of a signed binary.
WIN_DIR = BUILD / "windows"
WIN_ICO = WIN_DIR / f"{APP_NAME}.ico"
WIN_VERSION_INFO = WIN_DIR / "version_info.txt"
PRODUCT_NAME = "OpenSees Studio"
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)

#: Set by ``desktop.yml`` on a tag build to the tag (``v0.0.65``); it puts the
#: version into every published file name.
RELEASE_VERSION_ENV = "OPENSEES_STUDIO_RELEASE_VERSION"

CLI_FLAG = "--run-analysis-cli"  # opensees_studio.child_cli.CLI_FLAG
SMOKE_PROJECT = ROOT / "examples" / "cantilever.osmodel"
SMOKE_CASE = 1  # Static, "Tip-Load"


def platform_suffix() -> str:
    """Which platform this build is for, as it appears in the archive name.

    From ``sys.platform``, not ``os.name``: ``os.name`` is ``"posix"`` on both
    Linux and macOS, so asking it produced a macOS bundle named
    ``OpenSeesStudio-linux.zip`` — which then overwrote the Linux archive on
    the release, because both jobs attach to the same one.
    """
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def release_version() -> str:
    """The release version without the tag's leading ``v``; empty off a tag."""
    return os.environ.get(RELEASE_VERSION_ENV, "").strip().removeprefix("v")


def asset_name(suffix: str) -> str:
    """``OpenSeesStudio-0.0.65-linux`` on a tag build, ``OpenSeesStudio-linux`` otherwise."""
    version = release_version()
    return f"{APP_NAME}-{version}-{suffix}" if version else f"{APP_NAME}-{suffix}"


def appimage_path() -> Path:
    """Where the AppImage is written."""
    return DIST / f"{asset_name('x86_64')}.AppImage"


def executable_path() -> Path:
    """The bundle's executable on this platform.

    On macOS that is the one inside ``OpenSeesStudio.app``, what Finder starts:
    smoke-testing it proves the bundle (and the analysis child it re-runs as)
    works from inside the ``.app`` layout, not only from the plain folder.
    """
    if sys.platform == "darwin":
        return MAC_APP / "Contents" / "MacOS" / APP_NAME
    name = f"{APP_NAME}.exe" if sys.platform.startswith("win") else APP_NAME
    return DIST / APP_NAME / name


def bundle_size_mb(path: Path) -> float:
    # A macOS .app links Contents/Resources and Contents/Frameworks to each
    # other; following those links would count the bundle twice.
    total = sum(f.stat().st_size for f in path.rglob("*") if f.is_file() and not f.is_symlink())
    return total / 1024 / 1024


def check_no_bundled_libstdcxx() -> None:
    """A Linux bundle must use the host's C++ runtime, never a private copy.

    The spec removes it from the PyInstaller TOC; this gate fails the build if
    a future PyInstaller, hook or spec change puts it back. A private copy is
    older than the Mesa/LLVM of a newer distribution and makes GLX abort.
    """
    if not sys.platform.startswith("linux"):
        return
    bundle = DIST / APP_NAME
    offenders = sorted(path for path in bundle.rglob("libstdc++.so*") if path.is_file())
    if offenders:
        names = ", ".join(str(path.relative_to(bundle)) for path in offenders)
        raise SystemExit(
            "[build] the Linux bundle carries its own libstdc++: "
            f"{names}\n"
            "It shadows the host's copy; on Mesa/LLVM needing a newer GLIBCXX the "
            "GUI aborts with 'Could not initialize GLX'. The spec must filter "
            "libstdc++.so* from a.binaries."
        )
    print("[build] ok: no private libstdc++ in the bundle")


def build(clean: bool) -> None:
    """Run PyInstaller with the spec."""
    if clean:
        for target in (BUILD, DIST / APP_NAME, MAC_APP):
            shutil.rmtree(target, ignore_errors=True)
    if sys.platform == "darwin":
        make_icns()
    if sys.platform.startswith("win"):
        make_windows_resources()
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", str(SPEC)]
    print(f"[build] {' '.join(cmd)}")
    subprocess.run(cmd, cwd=ROOT, check=True)


def app_version() -> str:
    """The version the bundle carries: the release tag's, else the package's."""
    version = release_version()
    if version:
        return version
    init = (ROOT / "src" / "opensees_studio" / "__init__.py").read_text(encoding="utf-8")
    for line in init.splitlines():
        if line.startswith("__version__"):
            return line.split("=", 1)[1].strip().strip("\"'")
    return "0.0.0"


def version_tuple(version: str) -> tuple[int, int, int, int]:
    """``"0.0.87"`` → ``(0, 0, 87, 0)``; a suffix such as ``rc1`` is dropped."""
    parts: list[int] = []
    for piece in version.split(".")[:4]:
        digits = ""
        for char in piece:
            if not char.isdigit():
                break
            digits += char
        parts.append(min(int(digits or 0), 65535))
    parts += [0] * (4 - len(parts))
    return (parts[0], parts[1], parts[2], parts[3])


def windows_version_info(version: str) -> str:
    """The ``VSVersionInfo`` text PyInstaller's ``EXE(version=...)`` reads.

    It becomes the executable's Details tab in Explorer: product name,
    description, version, copyright and original file name.
    """
    numbers = version_tuple(version)
    dotted = ".".join(str(n) for n in numbers)
    strings = {
        "CompanyName": PRODUCT_NAME,
        "FileDescription": PRODUCT_NAME,
        "FileVersion": dotted,
        "InternalName": APP_NAME,
        "LegalCopyright": "OpenSees Studio contributors. GNU AGPL-3.0.",
        "OriginalFilename": f"{APP_NAME}.exe",
        "ProductName": PRODUCT_NAME,
        "ProductVersion": version,
    }
    entries = ",\n".join(
        f"          StringStruct({key!r}, {value!r})" for key, value in strings.items()
    )
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={numbers},
    prodvers={numbers},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '040904B0',
        [
{entries}
        ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def ico_bytes(images: dict[int, bytes]) -> bytes:
    """Pack PNG images, keyed by their size in pixels, into one ``.ico`` file.

    Windows Vista and later read PNG entries inside an ICO directly, so the
    file is a 6-byte header, one 16-byte entry per image and the PNGs as they
    are. A size of 256 is written as 0, as the format requires.
    """
    sizes = sorted(images)
    header = (0).to_bytes(2, "little") + (1).to_bytes(2, "little")
    header += len(sizes).to_bytes(2, "little")
    offset = 6 + 16 * len(sizes)
    directory = b""
    payload = b""
    for size in sizes:
        data = images[size]
        side = 0 if size >= 256 else size
        directory += bytes([side, side, 0, 0])
        directory += (1).to_bytes(2, "little") + (32).to_bytes(2, "little")
        directory += len(data).to_bytes(4, "little") + offset.to_bytes(4, "little")
        payload += data
        offset += len(data)
    return header + directory + payload


def make_windows_resources() -> None:
    """Write the version resource and the ``.ico`` the Windows executable embeds.

    The version resource needs nothing but this file. The icon is drawn from
    ``packaging/linux/opensees-studio.svg`` with Qt, as on macOS; without Qt
    the executable keeps PyInstaller's default icon and the build goes on.
    """
    WIN_DIR.mkdir(parents=True, exist_ok=True)
    version = app_version()
    WIN_VERSION_INFO.write_text(windows_version_info(version), encoding="utf-8")
    print(f"[build] Windows version resource: {version} ({WIN_VERSION_INFO})")
    try:
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
        from PySide6.QtGui import QGuiApplication, QImage, QPainter
        from PySide6.QtSvg import QSvgRenderer
    except ImportError as exc:
        print(f"[build] no Qt to render the Windows icon ({exc}); using the default icon")
        return
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QGuiApplication.instance() or QGuiApplication([])
    renderer = QSvgRenderer(str(LINUX_DIR / "opensees-studio.svg"))
    images: dict[int, bytes] = {}
    for size in ICO_SIZES:
        image = QImage(size, size, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        renderer.render(painter)
        painter.end()
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG")
        buffer.close()
        images[size] = bytes(data.data())
    del app
    WIN_ICO.write_bytes(ico_bytes(images))
    print(f"[build] Windows icon: {WIN_ICO}")


def make_icns() -> Path | None:
    """Render ``packaging/linux/opensees-studio.svg`` into the ``.app`` icon.

    Qt (already installed for the GUI) draws the SVG at every size an
    ``.iconset`` needs and ``iconutil`` (part of macOS) packs them. A failure
    only costs the icon, so it is reported and the build goes on.
    """
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication, QImage, QPainter
        from PySide6.QtSvg import QSvgRenderer
    except ImportError as exc:
        print(f"[build] no Qt to render the macOS icon ({exc}); using the default icon")
        return None
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    # QSvgRenderer and QImage need a QGuiApplication; keep it alive below.
    app = QGuiApplication.instance() or QGuiApplication([])
    renderer = QSvgRenderer(str(LINUX_DIR / "opensees-studio.svg"))
    iconset = MAC_ICNS.with_suffix(".iconset")
    shutil.rmtree(iconset, ignore_errors=True)
    iconset.mkdir(parents=True)
    for size in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            px = size * scale
            image = QImage(px, px, QImage.Format.Format_ARGB32)
            image.fill(Qt.GlobalColor.transparent)
            painter = QPainter(image)
            renderer.render(painter)
            painter.end()
            suffix = "@2x" if scale == 2 else ""
            image.save(str(iconset / f"icon_{size}x{size}{suffix}.png"))
    proc = subprocess.run(
        ["iconutil", "-c", "icns", str(iconset), "-o", str(MAC_ICNS)],
        capture_output=True,
        text=True,
    )
    del app
    if proc.returncode != 0:
        print(f"[build] iconutil failed ({proc.stderr.strip()}); using the default icon")
        return None
    print(f"[build] macOS icon: {MAC_ICNS}")
    return MAC_ICNS


def _run_cli(
    exe: Path, engine_dir: Path | None, arguments: list[str]
) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k != "OPENSEES_STUDIO_ENGINE_PATH"}
    if engine_dir is not None:
        env["OPENSEES_STUDIO_ENGINE_PATH"] = str(engine_dir)
    cmd = [str(exe), CLI_FLAG, *arguments]
    print(f"[smoke] {' '.join(cmd)}" + (f"  (engine: {engine_dir})" if engine_dir else ""))
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
        env=env,
    )


def _solve_example(out_dir: Path) -> list[str]:
    return [
        "--project",
        str(SMOKE_PROJECT),
        "--cases",
        str(SMOKE_CASE),
        "--out",
        str(out_dir),
    ]


def _smoke_verification(exe: Path, engine_dir: Path) -> None:
    """Help → Verify Calculations in the bundle: every case of the manual passes."""
    from opensees_studio.services.verification.record import CaseRecord

    proc = _run_cli(exe, engine_dir, ["--verify"])
    if proc.returncode != 0:
        raise SystemExit(f"[smoke] --verify exited with {proc.returncode}\n{_tail(proc)}")
    start, *lines = [json.loads(line) for line in proc.stdout.splitlines()]
    records = [CaseRecord.from_dict(line["record"]) for line in lines]
    failed = [f"{r.key} {r.error or 'out of tolerance'}" for r in records if not r.passed]
    if failed or len(records) != start["total"]:
        raise SystemExit(
            f"[smoke] {len(records)} of {start['total']} verification cases ran; failed: {failed}"
        )
    print(f"[smoke] ok: {len(records)} verification cases pass")


def _tail(proc: subprocess.CompletedProcess[str]) -> str:
    return (
        "--- stdout tail ---\n"
        + "\n".join((proc.stdout or "").splitlines()[-4:])
        + "\n--- stderr tail ---\n"
        + "\n".join((proc.stderr or "").splitlines()[-20:])
    )


def _engine_folder(tmp: Path, engine_dir: Path | None) -> Path:
    """OpenSeesPy installed the way the user installs it (or the folder given)."""
    if engine_dir is not None:
        return engine_dir
    from opensees_studio.services.engine_install import install_opensees

    print("[smoke] installing OpenSeesPy with the application's installer ...")
    settings = install_opensees(tmp / "engines")
    assert settings.package_dir is not None
    return Path(settings.package_dir)


def smoke_test(engine_dir: Path | None = None, exe: Path | None = None) -> None:
    """The frozen CLI refuses without a solver, and solves an example with one."""
    exe = executable_path() if exe is None else exe
    if not exe.exists():
        raise SystemExit(f"[smoke] no executable at {exe}")
    if not SMOKE_PROJECT.exists():
        raise SystemExit(f"[smoke] missing example {SMOKE_PROJECT}")

    with tempfile.TemporaryDirectory(prefix="osstudio-smoke-") as tmp_name:
        tmp = Path(tmp_name)

        refused = _run_cli(exe, None, _solve_example(tmp / "no-solver"))
        if refused.returncode != 2 or "Options" not in (refused.stdout or ""):
            raise SystemExit(
                "[smoke] without a solver the frozen CLI should exit 2 and point to "
                f"Options > Solver; it exited {refused.returncode}\n{_tail(refused)}"
            )
        print("[smoke] ok: without a solver the CLI refuses and points to Options > Solver")

        out_dir = tmp / "out"
        engine = _engine_folder(tmp, engine_dir)
        proc = _run_cli(exe, engine, _solve_example(out_dir))
        if proc.returncode != 0:
            raise SystemExit(f"[smoke] the frozen CLI exited with {proc.returncode}\n{_tail(proc)}")
        manifest = out_dir / "manifest.json"
        if not manifest.is_file():
            raise SystemExit(f"[smoke] no manifest written to {out_dir}\n{_tail(proc)}")
        entry = json.loads(manifest.read_text(encoding="utf-8"))["cases"][0]
        results = list(out_dir.glob("*.h5"))
        if not results:
            raise SystemExit(f"[smoke] no result file in {out_dir}")
        print(
            f"[smoke] ok: case {entry['case_id']} ({entry['case_name']}) -> "
            f"{', '.join(f.name for f in results)}"
        )
        _smoke_verification(exe, engine)


def _stop(proc: subprocess.Popen[str]) -> None:
    """Terminate the GUI and, on POSIX, everything it started.

    An AppImage's runtime stays alive to serve the mount and runs the
    application as its child, so signalling the runtime alone could leave the
    window behind. The process was started in its own session for this.
    """
    if sys.platform == "win32":
        proc.terminate()
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGTERM)


def smoke_test_gui(timeout_s: int = 20, exe: Path | None = None) -> None:
    """Start the frozen GUI and require that it stays up.

    The CLI test above proves the solver works; this one catches a bundle
    that is missing a Qt plugin or a VTK library, where the window never
    appears and the process dies within a second. On Linux it needs a display
    (CI wraps it in ``xvfb-run``) and is skipped without one; a macOS runner
    has a desktop session, and there it starts the executable inside the
    ``.app``.
    """
    if (
        sys.platform.startswith("linux")
        and not os.environ.get("DISPLAY")
        and not os.environ.get("WAYLAND_DISPLAY")
    ):
        print("[smoke] no display available; skipping the GUI start test")
        return
    exe = executable_path() if exe is None else exe
    proc = subprocess.Popen(
        [str(exe)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=os.name != "nt",
    )
    try:
        proc.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        print(f"[smoke] ok: the GUI stayed up for {timeout_s} s")
    else:
        stderr = (proc.stderr.read() or "").splitlines()[-15:]
        raise SystemExit(
            f"[smoke] the GUI exited on its own with {proc.returncode}\n" + "\n".join(stderr)
        )
    finally:
        _stop(proc)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:  # pragma: no cover - stubborn child
            proc.kill()
            proc.wait(timeout=10)


def make_zip() -> Path:
    """Zip the bundle for handing to a user.

    On macOS the archive holds ``OpenSeesStudio.app`` and is written by
    ``ditto``: a PyInstaller ``.app`` links ``Contents/Resources`` and
    ``Contents/Frameworks`` with symlinks, which ``zipfile`` would store as
    copies (and break the code signature), and ``ditto`` is also what keeps
    a stapled notary ticket in place.
    """
    target = DIST / f"{asset_name(platform_suffix())}.zip"
    if sys.platform == "darwin":
        target.unlink(missing_ok=True)
        cmd = ["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(MAC_APP), str(target)]
        print(f"[build] {' '.join(cmd)}")
        subprocess.run(cmd, check=True)
        return target
    folder = DIST / APP_NAME
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(DIST))
    return target


def make_appimage(tool: Path, runtime: Path) -> Path:
    """Wrap the bundle in ``dist/OpenSeesStudio[-<version>]-x86_64.AppImage``.

    The AppDir holds the PyInstaller folder unchanged under
    ``usr/lib/OpenSeesStudio``, plus ``AppRun``, the ``.desktop`` file and the
    icon from ``packaging/linux``. ``tool`` is ``appimagetool`` and ``runtime``
    the type 2 runtime it embeds, both pinned by the caller; passing the
    runtime keeps appimagetool from downloading whatever is newest.
    """
    shutil.rmtree(APPDIR, ignore_errors=True)
    target = APPDIR / "usr" / "lib" / APP_NAME
    shutil.copytree(DIST / APP_NAME, target, symlinks=True)
    app_run = APPDIR / "AppRun"
    shutil.copyfile(LINUX_DIR / "AppRun", app_run)
    app_run.chmod(0o755)
    shutil.copyfile(LINUX_DIR / "opensees-studio.desktop", APPDIR / "opensees-studio.desktop")
    shutil.copyfile(LINUX_DIR / "opensees-studio.svg", APPDIR / "opensees-studio.svg")
    (APPDIR / ".DirIcon").symlink_to("opensees-studio.svg")
    image = appimage_path()
    image.unlink(missing_ok=True)
    # appimagetool is itself an AppImage; extracting it instead of mounting
    # it means the build host needs no FUSE.
    env = {**os.environ, "ARCH": "x86_64", "APPIMAGE_EXTRACT_AND_RUN": "1"}
    cmd = [str(tool), "--runtime-file", str(runtime), str(APPDIR), str(image)]
    print(f"[build] {' '.join(cmd)}")
    subprocess.run(cmd, cwd=ROOT, check=True, env=env)
    image.chmod(0o755)
    return image


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-smoke", action="store_true", help="skip the analysis smoke test")
    parser.add_argument(
        "--gui-smoke",
        action="store_true",
        help="also start the GUI and check that it stays up (needs a display)",
    )
    parser.add_argument("--no-clean", action="store_true", help="reuse the PyInstaller cache")
    parser.add_argument(
        "--engine-dir",
        type=Path,
        help="folder already holding OpenSeesPy for the smoke test (default: download it)",
    )
    parser.add_argument("--zip", action="store_true", help="also write dist/<name>-<os>.zip")
    parser.add_argument(
        "--zip-only",
        action="store_true",
        help="pack the existing bundle and stop: signing has to happen before zipping",
    )
    parser.add_argument(
        "--appimage-tool",
        type=Path,
        help="wrap the existing bundle in an AppImage with this appimagetool and stop",
    )
    parser.add_argument(
        "--appimage-runtime",
        type=Path,
        help="the type 2 runtime appimagetool embeds (required with --appimage-tool)",
    )
    parser.add_argument(
        "--smoke-exe",
        type=Path,
        help="smoke-test this executable (an AppImage, for example) instead of building",
    )
    args = parser.parse_args(argv)

    if args.appimage_tool is not None:
        if args.appimage_runtime is None:
            parser.error("--appimage-tool needs --appimage-runtime")
        image = make_appimage(args.appimage_tool, args.appimage_runtime)
        print(f"[build] AppImage: {image} ({image.stat().st_size / 1024 / 1024:.0f} MB)")
        return 0

    if args.smoke_exe is not None:
        exe = args.smoke_exe.resolve()
        if not args.no_smoke:
            smoke_test(args.engine_dir, exe)
        if args.gui_smoke:
            smoke_test_gui(exe=exe)
        return 0

    if args.zip_only:
        archive = make_zip()
        print(f"[build] archive: {archive} ({archive.stat().st_size / 1024 / 1024:.0f} MB)")
        return 0

    build(clean=not args.no_clean)
    check_no_bundled_libstdcxx()
    if not args.no_smoke:
        smoke_test(args.engine_dir)
    if args.gui_smoke:
        smoke_test_gui()

    bundle = MAC_APP if sys.platform == "darwin" else DIST / APP_NAME
    print(f"[build] bundle: {bundle} ({bundle_size_mb(bundle):.0f} MB)")
    print(f"[build] run it with: {executable_path()}")
    if args.zip:
        archive = make_zip()
        print(f"[build] archive: {archive} ({archive.stat().st_size / 1024 / 1024:.0f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
