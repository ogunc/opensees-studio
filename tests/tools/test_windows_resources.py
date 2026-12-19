"""The version resource build.py embeds in the Windows executable."""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _build_module():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location(
        "oss_packaging_build_win", ROOT / "packaging" / "build.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_version_tuple_has_four_numbers_and_drops_a_suffix() -> None:
    module = _build_module()
    assert module.version_tuple("0.0.87") == (0, 0, 87, 0)
    assert module.version_tuple("1.2.3rc1") == (1, 2, 3, 0)
    assert module.version_tuple("1.2.3.4.5") == (1, 2, 3, 4)


def test_the_version_follows_the_release_tag_then_the_package(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    module = _build_module()
    monkeypatch.setenv(module.RELEASE_VERSION_ENV, "v1.2.3")
    assert module.app_version() == "1.2.3"
    monkeypatch.delenv(module.RELEASE_VERSION_ENV)
    from opensees_studio import __version__

    assert module.app_version() == __version__


def test_the_version_resource_names_the_product_and_the_version() -> None:
    module = _build_module()
    text = module.windows_version_info("0.0.87")
    tree = ast.parse(text, mode="eval")  # PyInstaller evaluates it
    assert isinstance(tree.body, ast.Call)
    assert tree.body.func.id == "VSVersionInfo"  # type: ignore[attr-defined]
    assert "filevers=(0, 0, 87, 0)" in text
    assert "StringStruct('ProductName', 'OpenSees Studio')" in text
    assert "StringStruct('ProductVersion', '0.0.87')" in text
    assert "StringStruct('OriginalFilename', 'OpenSeesStudio.exe')" in text
