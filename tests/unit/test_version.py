"""Every place the version lives says the same number.

``src/opensees_studio/__init__.py`` is the one source: hatch reads it for the
package metadata, the About box and the window title show it, and the macOS
bundle takes it from there when no release tag is set. The changelog's newest
release heading must name it, or the publish job finds no notes for the tag.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from tools.release_notes import release_notes

import opensees_studio

ROOT = Path(__file__).resolve().parents[2]


def test_the_package_metadata_reads_the_version_from_the_package() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "version" in pyproject["project"]["dynamic"]
    assert "version" not in pyproject["project"]
    assert pyproject["tool"]["hatch"]["version"]["path"] == "src/opensees_studio/__init__.py"


def test_the_newest_changelog_release_is_the_package_version() -> None:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    versions = re.findall(r"^## \[(\d+\.\d+\.\d+)\] - \d{4}-\d{2}-\d{2}$", text, re.MULTILINE)
    assert versions[0] == opensees_studio.__version__
    assert release_notes(f"v{opensees_studio.__version__}")


def test_the_macos_bundle_takes_the_package_version() -> None:
    spec = (ROOT / "packaging" / "opensees-studio.spec").read_text(encoding="utf-8")
    assert "from opensees_studio import __version__ as _version" in spec
    assert '"CFBundleShortVersionString": _version' in spec
    assert not re.search(r"\b\d+\.\d+\.\d+\b", spec.split("bundle_identifier")[1][:400])
