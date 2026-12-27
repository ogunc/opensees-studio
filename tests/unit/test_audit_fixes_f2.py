"""Medium findings of the 2026-12-05 audit (phase F2): M2, M3 and M5."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from opensees_studio.core import Node, Project
from opensees_studio.core.combinations import (
    FINGERPRINT_EXCLUDED_FIELDS,
    LEGACY_FINGERPRINT_FIELDS,
    _fingerprint,
    fingerprint_matches,
    model_fingerprint,
)
from opensees_studio.core.geometry import CoordinateGridSystem, GridSystem, make_grid_lines
from opensees_studio.core.groups import Group
from opensees_studio.core.units import UnitSystem, unit_system_label
from opensees_studio.services import load_project, save_project


# ─────────────── M2: the ft-kip system names its real mass unit ───────────────
def test_ft_kip_shows_kip_s2_per_ft_not_slug() -> None:
    label = unit_system_label(UnitSystem.US_FT_KIP)
    assert "kip·s²/ft" in label
    assert "slug" not in label
    # The stored text is what every .osmodel holds: it must not change.
    assert UnitSystem.US_FT_KIP.value == "US (ft, kip, slug, s, ksf)"


@pytest.mark.parametrize("units", [u for u in UnitSystem if u is not UnitSystem.US_FT_KIP])
def test_every_other_system_shows_its_stored_text(units: UnitSystem) -> None:
    assert unit_system_label(units) == units.value


# M1 (one scale for every frame of an animation) is services.transient_shapes,
# tested by tests/gui/test_video_one_scale.py.


# ─────────────── M3: groups and grids do not touch the results ───────────────
def _model() -> Project:
    return Project(nodes=[Node(id=1, coords=(0, 0, 0)), Node(id=2, coords=(0, 0, 3.0))])


def test_groups_and_grid_lines_leave_the_fingerprint_alone() -> None:
    project = _model()
    before = model_fingerprint(project)
    project.groups = [Group(id=1, name="Roof", element_ids=[])]
    project.coord_systems = [
        CoordinateGridSystem(
            name="Global",
            grid=GridSystem(
                x_grid_lines=make_grid_lines("X", [0.0, 6.0]),
                y_grid_lines=make_grid_lines("Y", [0.0]),
                z_grid_lines=make_grid_lines("Z", [0.0, 3.0]),
            ),
        )
    ]
    assert model_fingerprint(project) == before
    project.nodes[1].coords = (0.0, 0.0, 3.5)
    assert model_fingerprint(project) != before


def test_a_fingerprint_stored_before_the_change_still_matches() -> None:
    project = _model()
    project.groups = [Group(id=1, name="Roof", element_ids=[])]
    legacy = _fingerprint(project, FINGERPRINT_EXCLUDED_FIELDS - LEGACY_FINGERPRINT_FIELDS)
    assert legacy != model_fingerprint(project)
    assert fingerprint_matches(project, legacy)
    assert fingerprint_matches(project, model_fingerprint(project))
    assert not fingerprint_matches(project, "")
    assert not fingerprint_matches(project, "0" * 64)


# ─────────────── M5: a broken reference is said when the file opens ───────────────
def test_a_file_with_a_missing_node_opens_with_a_notice(tmp_path: Path) -> None:
    target = save_project(_model(), tmp_path / "broken.osmodel")
    payload = json.loads(target.read_text(encoding="utf-8"))
    payload["nodes"] = payload["nodes"][:1]  # drop node 2 ...
    payload["load_patterns"] = [
        {
            "type": "Plain",
            "id": 1,
            "time_series_id": 1,
            "nodal_loads": [{"node_id": 2, "forces": [1, 0, 0, 0, 0, 0]}],
        }
    ]  # ... that a load still names
    target.write_text(json.dumps(payload), encoding="utf-8")
    notices: list[str] = []
    project = load_project(target, on_notice=notices.append)
    assert len(project.nodes) == 1
    assert any("does not hold" in n and "node 2" in n for n in notices)


def test_a_sound_file_opens_without_a_reference_notice(tmp_path: Path) -> None:
    target = save_project(_model(), tmp_path / "sound.osmodel")
    notices: list[str] = []
    load_project(target, on_notice=notices.append)
    assert not any("does not hold" in n for n in notices)
