"""Poisson's ratio below 0.5: a file stored with exactly 0.5 opens, nudged below it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from opensees_studio.core import Project
from opensees_studio.core._base import NU_MAX
from opensees_studio.core.materials import ElasticIsotropic
from opensees_studio.core.sections import ElasticMembranePlateSection
from opensees_studio.services.persistence import load_project, save_project


def test_nu_of_one_half_becomes_the_largest_value_below_it_with_a_warning() -> None:
    with pytest.warns(UserWarning, match="bulk modulus infinite"):
        material = ElasticIsotropic(id=1, name="Rubber", E=1e6, nu=0.5)
    assert material.nu == NU_MAX < 0.5
    with pytest.warns(UserWarning, match="Section Slab"):
        section = ElasticMembranePlateSection(id=1, name="Slab", E=3e10, nu=0.5, h=0.2)
    assert section.nu == NU_MAX


@pytest.mark.parametrize("nu", [0.50001, 0.6, -1.5])
def test_a_ratio_outside_the_range_is_still_refused(nu: float) -> None:
    with pytest.raises(ValidationError):
        ElasticIsotropic(id=1, name="M", E=1e6, nu=nu)


def test_an_old_file_with_nu_one_half_opens_and_says_so(tmp_path: Path) -> None:
    project = Project(materials=[ElasticIsotropic(id=1, name="Rubber", E=1e6, nu=0.3)])
    path = save_project(project, tmp_path / "old")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["materials"][0]["nu"] = 0.5  # as a build before this check wrote it
    path.write_text(json.dumps(payload), encoding="utf-8")

    notices: list[str] = []
    loaded = load_project(path, on_notice=notices.append)
    assert loaded.materials[0].nu == NU_MAX
    assert any("Rubber" in n and str(NU_MAX) in n for n in notices)
    # Saved again, it stays below 0.5 and reopens without a word.
    again = load_project(save_project(loaded, path), on_notice=notices.append)
    assert again.materials[0].nu == NU_MAX
    assert len(notices) == 1


def test_a_valid_ratio_is_untouched() -> None:
    assert ElasticIsotropic(id=1, name="Steel", E=2e11, nu=0.3).nu == 0.3
