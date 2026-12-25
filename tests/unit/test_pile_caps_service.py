"""Design → Pile Caps over hand-made reactions (services.pile_caps), no solver."""

from __future__ import annotations

import html
import json

import pytest

from opensees_studio.core.design.footing_solids import footing_solids
from opensees_studio.core.design.settings import DesignLoadSet, DesignSettings
from opensees_studio.services.base_plates import check_bases
from opensees_studio.services.footings import check_footings
from opensees_studio.services.pile_caps import (
    cap_supports,
    check_pile_caps,
    default_pile_cap,
    pile_rows,
    size_cap_design,
)
from opensees_studio.services.report_i18n import translate_html
from opensees_studio.services.report_pile_caps import pile_caps_section
from tests.unit.test_footings_service import _setup, _with_footings


def _with_cap(rows=None):  # type: ignore[no-untyped-def]
    """The portal with a footing under both supports and a cap under the first."""
    project, results = _setup(rows or {101: (3.0, 200.0, 300.0)})
    settings = _with_footings(project, [DesignLoadSet(source="case", ref_id=101)])
    cap = default_pile_cap(cap_supports(project, settings)[0], project.meta.units, settings)
    return project, results, settings.model_copy(update={"pile_caps": [cap]})


def test_the_default_cap_is_four_piles_in_the_projects_units() -> None:
    project, _results, settings = _with_cap()
    design = settings.pile_caps[0]
    assert len(design.piles) == 4
    assert design.spacing == pytest.approx(1200.0 / 25.4)
    assert design.allowable_compression == pytest.approx(500.0 / 4.4482216152605)
    assert design.fc == pytest.approx(28.0 / 6.894757293168361)
    assert [s.node_id for s in cap_supports(project, settings)] == [1, 2]


def test_the_piles_carry_the_reaction_and_the_weight_in_project_units() -> None:
    project, results, settings = _with_cap({101: (0.0, 200.0, 0.0)})
    (report,) = check_pile_caps(project, results, settings)
    design = settings.pile_caps[0]
    x0, x1 = (min(p[0] for p in design.polygon()), max(p[0] for p in design.polygon()))
    weight = (x1 - x0) ** 2 * design.thickness * design.concrete_weight
    assert [p.service_max for p in report.piles] == pytest.approx([(200.0 + weight) / 4.0] * 4)
    assert report.status in ("OK", "NG") and report.governing
    assert len(pile_rows(report)) == 4
    assert pile_rows(report)[0][0] == "1"


def test_a_support_on_piles_has_no_footing_and_keeps_its_plates_a2() -> None:
    project, results, settings = _with_cap()
    assert [r.node_id for r in check_footings(project, results, settings)] == [2]
    bare = DesignSettings(load_sets=settings.load_sets)
    plain = check_bases(project, results, bare)[0]
    capped = check_bases(
        project, results, settings.model_copy(update={"footings": []})
    )[0]  # fmt: skip
    assert capped.checks["Concrete bearing"] < plain.checks["Concrete bearing"]


def test_sizing_passes_and_can_keep_the_piles() -> None:
    project, results, settings = _with_cap()
    design = settings.pile_caps[0]
    sized = size_cap_design(project, results, settings, design)
    assert sized is not None
    (report,) = check_pile_caps(project, results, settings, designs=[sized])
    assert report.status == "OK"
    kept = size_cap_design(project, results, settings, design, keep_piles=True)
    assert kept is not None and kept.piles == design.piles
    assert size_cap_design(project, {}, settings, design) is None


def test_the_solids_are_the_cap_and_a_stub_per_pile() -> None:
    project, _results, settings = _with_cap()
    kinds = [s.kind for s in footing_solids(project, settings)]
    # The cap of support 1, its piles, and the footing of support 2.
    assert kinds.count("footing") == 2
    assert kinds.count("pile") == 4
    cap = next(s for s in footing_solids(project, settings) if s.outline)
    assert cap.z == pytest.approx((-settings.pile_caps[0].thickness, 0.0))


def test_the_report_section_is_in_both_languages() -> None:
    project, results, settings = _with_cap()

    def table(headers, rows):  # type: ignore[no-untyped-def]
        cells = "".join(f"<td>{html.escape(str(v))}</td>" for r in [headers, *rows] for v in r)
        return f"<table><tr>{cells}</tr></table>"

    assert pile_caps_section(project, results, DesignSettings(), table) == ""
    page = pile_caps_section(project, results, settings, table)
    assert "Pile caps — ACI 318" in page and "Two-way shear at the column" in page
    spanish = translate_html(page, "es")
    assert "Cabezales de pilotes — ACI 318" in spanish
    for word in ("Two-way", "Strut", "Pile ", "Development", "Minimum", "Bar spacing", "Bearing"):
        assert word not in spanish, word


def test_settings_without_caps_save_as_before() -> None:
    assert "pile_caps" not in json.loads(DesignSettings().model_dump_json())
    _project, _results, settings = _with_cap()
    assert DesignSettings.model_validate_json(settings.model_dump_json()) == settings
