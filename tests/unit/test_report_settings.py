"""Report settings: section order, views, units, cover and running texts (no Qt)."""

from __future__ import annotations

import re

from opensees_studio.core import Project
from opensees_studio.core.geometry.elements import ElasticBeamColumn
from opensees_studio.core.geometry.node import Node
from opensees_studio.core.project import ProjectMeta
from opensees_studio.core.units import UnitSystem
from opensees_studio.services.report import (
    build_report,
    report_sections,
    running_text,
    with_report_units,
)
from opensees_studio.services.report_figure import model_svg
from opensees_studio.services.report_layout import (
    ReportOptions,
    compose_report,
    ordered_outline,
    report_outline,
)

BODY = (
    "<h1>Bridge</h1>"
    "<h2>Model</h2><p>m</p>"
    "<h2>Results — Dead</h2>"
    "<h3>Peaks</h3><p>p</p>"
    "<h3>Reactions</h3><p>r</p>"
    "<h2>Design</h2><p>d</p>"
)


def _headings(page: str) -> list[str]:
    return [re.sub(r"<[^>]+>", "", h) for h in re.findall(r"<h[23][^>]*>(.*?)</h[23]>", page)]


def test_chapters_and_subsections_print_in_the_chosen_order() -> None:
    options = ReportOptions(
        cover=False,
        contents=False,
        number_headings=False,
        order=("design", "results-dead", "results-dead/reactions", "results-dead/peaks", "model"),
    )
    page = compose_report(BODY, title="t", style="", options=options)
    assert _headings(page) == ["Design", "Results — Dead", "Reactions", "Peaks", "Model"]


def test_a_chapter_the_order_does_not_know_keeps_its_place_after_its_neighbour() -> None:
    options = ReportOptions(
        cover=False, contents=False, number_headings=False, order=("design", "model")
    )
    page = compose_report(BODY, title="t", style="", options=options)
    # "Results — Dead" came after "Model" in the report, so it follows "Model".
    assert _headings(page) == ["Design", "Model", "Results — Dead", "Peaks", "Reactions"]


def test_the_outline_follows_the_same_order() -> None:
    outline = ordered_outline(report_outline(BODY), ("results-dead", "model"))
    assert [s.key for s in outline][:2] == ["results-dead", "results-dead/peaks"]


def test_numbering_follows_the_new_order() -> None:
    options = ReportOptions(cover=False, contents=False, order=("design", "model"))
    page = compose_report(BODY, title="t", style="", options=options)
    assert _headings(page)[0] == "1&nbsp;&nbsp;Design"


def _frame() -> Project:
    project = Project()
    project.meta = ProjectMeta(name="Shed", company="ACME", author="Ana", date="2026-12-02")
    project.nodes = [
        Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True,) * 6),
        Node(id=2, coords=(0.0, 0.0, 3.0)),
        Node(id=3, coords=(4.0, 2.0, 3.0)),
    ]
    project.elements = [
        ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1),
        ElasticBeamColumn(id=2, nodes=(2, 3), section_id=1),
    ]
    return project


def test_the_views_chapter_draws_the_chosen_views() -> None:
    project = _frame()
    page = build_report(project, options=ReportOptions(views=("plan", "front")))
    assert "Views</a></h2>" in page
    assert "Plan view (X-Y)</a></h3>" in page and "Front elevation (X-Z)</a></h3>" in page
    assert "Isometric view</a></h3>" not in page
    assert "Views</a></h2>" not in build_report(project)


def test_the_views_chapter_is_always_listed_for_choosing() -> None:
    keys = [s.key for s in report_sections(_frame())]
    assert "views" in keys and "views/isometric-view" in keys


def test_a_plan_view_drops_the_vertical_members() -> None:
    svg = model_svg(_frame(), view="plan")
    assert svg is not None and svg.count("<line") == 1
    assert model_svg(_frame(), view="front") is not None


def test_cover_title_and_subtitle_replace_the_defaults() -> None:
    page = build_report(_frame(), options=ReportOptions(title="Nave 1", subtitle="Memoria"))
    assert '<h1 class="cover-title">Nave 1</h1>' in page
    assert '<p class="cover-kind">Memoria</p>' in page


def test_the_report_units_change_the_display_units_only() -> None:
    project = _frame()
    converted = with_report_units(project, UnitSystem.SI_MM_KN.value)
    assert converted.meta.display_units == UnitSystem.SI_MM_KN
    assert converted.meta.units == project.meta.units
    assert project.meta.display_units != UnitSystem.SI_MM_KN or project is converted
    assert with_report_units(project, "") is project
    assert with_report_units(project, "furlongs") is project
    page = build_report(project, options=ReportOptions(units=UnitSystem.SI_MM_KN.value))
    assert f"results in {UnitSystem.SI_MM_KN.value}" in page


def test_running_texts_take_the_templates() -> None:
    options = ReportOptions(
        header_left="{project} / {company}",
        header_right="",
        footer_left="Rev A — {date}",
        page_format="{page} / {pages}",
    )
    running = running_text(_frame(), options=options)
    assert running.header_left == "Shed / ACME"
    assert running.header_right == "ACME · Ana"
    assert running.footer_left == "Rev A — 2026-12-02"
    assert running.page_format == "{page} / {pages}"
    # a mistyped field prints as written instead of failing
    assert running_text(_frame(), options=ReportOptions(header_left="{nope}")).header_left == (
        "{nope}"
    )


def test_the_spanish_report_translates_the_views_and_units_line() -> None:
    page = build_report(
        _frame(),
        options=ReportOptions(language="es", views=("isometric",), units=UnitSystem.SI_MM_KN.value),
    )
    assert "Vistas</a></h2>" in page and "Vista isométrica</a></h3>" in page
    assert "resultados en" in page
