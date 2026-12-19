"""The RC members of the RNC-07 Example III building pass ACI 318 under both codes' combinations."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.design.settings import DesignLoadSet
from opensees_studio.services import load_project
from opensees_studio.services.concrete_design import concrete_frame_check
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


@pytest.mark.parametrize(
    ("stem", "worst"), [("rnc07_ejemplo_iii", (0.8, 1.0)), ("nscm_ejemplo_iii", (0.4, 0.8))]
)
def test_every_member_passes_the_concrete_frame_check(
    stem: str, worst: tuple[float, float]
) -> None:
    project = load_project(EXAMPLES / f"{stem}.osmodel")
    results = {c.id: OpenSeesRunner(project).run(c) for c in project.analyses if c.type == "Static"}
    # Every combination once (the envelope repeats them).
    load_sets = [
        DesignLoadSet(source="combination", ref_id=c.id)
        for c in project.combinations
        if c.combination_type != "Envelope"
    ]
    assert project.design is not None and project.design.concrete is not None
    # The section's bars to the ordinary rules: the NSCM example is saved as a
    # special moment frame, whose Chapter 18 design is in test_concrete_reinforcement_run.
    ordinary = project.design.concrete.model_copy(update={"frame_system": "ordinary"})
    settings = project.design.model_copy(update={"load_sets": load_sets, "concrete": ordinary})
    report = concrete_frame_check(project, results, settings)
    assert len(report.load_sets) == len(load_sets) > 60
    assert any("s = 0.1," in note for note in report.notes)  # the example's stirrups, not 150 mm
    assert len(report.members) == len(project.elements) == 84
    assert all(m.status != "NG" for m in report.members)
    governing = max(m.ratio for m in report.members)
    assert worst[0] < governing < worst[1]


def test_the_linear_screen_keeps_every_ratio_of_the_exact_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The check reads the interaction curves linearly first and again exactly where a
    station comes near a member's largest ratio: every ratio is the exact check's."""
    from opensees_studio.services import concrete_design

    project = load_project(EXAMPLES / "rnc07_ejemplo_iii.osmodel")
    results = {c.id: OpenSeesRunner(project).run(c) for c in project.analyses if c.type == "Static"}
    load_sets = [
        DesignLoadSet(source="combination", ref_id=c.id)
        for c in project.combinations
        if c.combination_type != "Envelope"
    ][:12]
    assert project.design is not None
    settings = project.design.model_copy(update={"load_sets": load_sets})
    screened = concrete_frame_check(project, results, settings)
    monkeypatch.setattr(concrete_design, "SCREEN_MARGIN", 1.0)  # every station exact
    exact = concrete_frame_check(project, results, settings)
    for one, other in zip(screened.members, exact.members, strict=True):
        assert one.ratios == other.ratios
        assert (one.ratio, one.check, one.load_set) == (other.ratio, other.check, other.load_set)
