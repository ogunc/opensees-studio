"""Bridge Members (AASHTO LRFD 6.8, 6.9) on the footbridge example solved by OpenSees."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.units import UnitSystem, force_scale
from opensees_studio.services import load_project
from opensees_studio.services.bridge_check import PONY_NOTE, bridge_check, bridge_classes
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "footbridge_72ft.osmodel"


def test_the_footbridge_members() -> None:
    project = load_project(EXAMPLE)
    results = {
        case.id: OpenSeesRunner(project).run(case)
        for case in project.analyses
        if case.type == "Static"
    }
    report = bridge_check(project, results)
    classes = bridge_classes(project)
    assert {c.member_class for c in report.checks} == {"primary", "secondary"}
    assert len(report.checks) == len(classes)
    assert report.notes == [PONY_NOTE]
    assert all(c.compression_resistance > 0 and c.tension_resistance > 0 for c in report.checks)
    # The Guide Specification example's top chord U05-U06: 134.57 kip in Strength I
    # (its verticals pinned; here they are rigid U-frames and take ~5 % of the shear).
    kip = force_scale(UnitSystem.US_IN_KIP, project.meta.units)
    chord = max(
        (c for c in report.checks if c.section and c.length > 0),
        key=lambda c: c.demand.compression,
    )
    assert chord.demand.compression / kip == pytest.approx(134.57, rel=0.08)
    assert report.governing is not None and report.governing.ratio > 0.0
