"""Which edition of ACI 318 a project file is designed to."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from opensees_studio.core import Project
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.services.footings import FootingSupport, default_footing
from opensees_studio.services.persistence import load_project, save_project


def _project(concrete: ConcreteDesign | None, *, footing: bool = False) -> Project:
    project = Project(ndm=3, ndf=6)
    footings = [default_footing(FootingSupport(1), project.meta.units)] if footing else []
    project.design = DesignSettings(concrete=concrete, footings=footings)
    return project


def _without_edition(path: Path) -> None:
    """The file as a version before ACI 318-25 became the default wrote it."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    concrete = payload["design"]["concrete"]
    del concrete["code"]
    payload["design"]["concrete"] = concrete or None
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_a_new_project_is_designed_to_318_25() -> None:
    assert DesignSettings().concrete_code == "ACI 318-25"


@pytest.mark.parametrize("footing", [False, True])
@pytest.mark.parametrize("concrete", [ConcreteDesign(), None])
def test_an_older_file_stays_on_318_19(
    tmp_path: Path, concrete: ConcreteDesign | None, footing: bool
) -> None:
    path = tmp_path / "old.osmodel"
    save_project(
        _project(concrete or (None if footing else ConcreteDesign()), footing=footing), path
    )
    _without_edition(path)
    old = load_project(path)
    assert old.design is not None and old.design.concrete_code == "ACI 318-19"
    save_project(old, path)
    again = load_project(path)
    assert again.design is not None and again.design.concrete_code == "ACI 318-19"


@pytest.mark.parametrize("concrete", [ConcreteDesign(), None])
def test_a_new_file_stays_on_318_25(tmp_path: Path, concrete: ConcreteDesign | None) -> None:
    path = tmp_path / "new.osmodel"
    save_project(_project(concrete, footing=True), path)
    project = load_project(path)
    assert project.design is not None and project.design.concrete_code == "ACI 318-25"
