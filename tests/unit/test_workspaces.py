"""Workspaces: the contextual ribbon tab a project shows (``core.workspaces``)."""

from __future__ import annotations

import json

from opensees_studio.core import Project
from opensees_studio.core.combinations import model_fingerprint
from opensees_studio.core.generated import GeneratedModel
from opensees_studio.core.workspaces import DEFAULT_WORKSPACE, WORKSPACES, workspace_of


def test_the_general_workspace_is_the_default_and_listed_first() -> None:
    assert next(iter(WORKSPACES)) == DEFAULT_WORKSPACE
    assert Project().meta.workspace == DEFAULT_WORKSPACE


def test_an_unknown_or_missing_key_is_the_general_workspace() -> None:
    assert workspace_of(None).key == DEFAULT_WORKSPACE
    assert workspace_of("from-a-newer-build").key == DEFAULT_WORKSPACE
    assert workspace_of("warehouse").label == "Warehouse"


def test_a_project_without_a_workspace_saves_as_before() -> None:
    data = json.loads(Project().model_dump_json())
    assert "workspace" not in data["meta"]


def test_the_workspace_is_saved_and_read_back() -> None:
    project = Project()
    project.meta.workspace = "building"
    again = Project.model_validate_json(project.model_dump_json())
    assert again.meta.workspace == "building"


def test_changing_the_workspace_leaves_the_results_current() -> None:
    project = Project()
    before = model_fingerprint(project)
    project.meta.workspace = "warehouse"
    assert model_fingerprint(project) == before


def test_a_generated_model_sets_the_workspace_only_when_it_names_one() -> None:
    project = Project()
    GeneratedModel().apply(project)
    assert project.meta.workspace == DEFAULT_WORKSPACE
    GeneratedModel(workspace="warehouse").apply(project)
    assert project.meta.workspace == "warehouse"
