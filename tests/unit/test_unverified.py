"""Every design module is verified or carries the mark "not yet verified" (slice I7).

``core.unverified`` is the list. A new design file, a new command of the Design menu or a
window that opens a marked module fails here until the list says what it is.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from opensees_studio.core import Project
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.i18n import resource
from opensees_studio.core.unverified import (
    MODULES,
    NOTICE,
    VERIFIED,
    Module,
    modules_of_chapter,
    modules_of_memory,
    notice,
)
from opensees_studio.services.unverified_marks import mark_chapters

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "opensees_studio"

#: A file that names one of these computes or prints something after a code.
CODE = re.compile(r"\b(AISC|ACI|ASCE|AISI|TMS|AASHTO|AWWA|TIA|SJI|SDI|EN 199|RNC|NSCM|TBDY)\b")
#: Every file of these packages is a design module or one of ``NO_CALCULATION``.
DESIGN_PACKAGES = ("core/design/", "core/masonry/", "core/tanks/", "core/towers/", "core/bridges/")

#: Files that name a code and check nothing: what they do instead.
NO_CALCULATION = {
    "core/__init__": "exports",
    "core/aisc": "the shape table",
    "core/analysis/__init__": "case models",
    "core/cold_formed_sections": "section models of a catalog",
    "core/default_materials": "the material presets",
    "core/design/__init__": "exports",
    "core/design/built_up_model": "model",
    "core/design/calc": "the steps a check records",
    "core/design/chapter_j_model": "model",
    "core/design/column_splice_model": "model",
    "core/design/concrete_outline": "geometry",
    "core/design/expected": "the Ry and Rt of the grades",
    "core/design/footing_solids": "geometry",
    "core/design/gusset_model": "model",
    "core/design/ratio_bands": "colours",
    "core/design/settings": "model",
    "core/design/settings_base": "model",
    "core/design/shear_tab_model": "model",
    "core/design/steel_grades": "the grade table",
    "core/masonry/__init__": "exports",
    "core/masonry/edit": "geometry",
    "core/masonry/geometry": "geometry",
    "core/masonry/layout": "geometry",
    "core/masonry/plan_svg": "drawing",
    "core/masonry/simplified_report": "the page of a check",
    "core/material_catalog": "the material table",
    "core/project": "model",
    "core/sections/cold_formed": "geometry",
    "core/sections/concrete": "geometry",
    "core/units": "units",
    "core/unverified": "the list itself",
    "core/workspaces": "menus",
    "services/auto_select": "runs the steel check",
    "services/calc_memory": "prints the checks",
    "services/design_cache": "keeps the checks",
    "services/design_i18n": "translation",
    "services/ifc_export": "file format",
    "services/ifc_import": "file format",
    "services/member_steel": "which Fy a member takes",
    "services/memory_tables": "prints the checks",
    "services/opensees_runner": "the analysis",
    "services/persistence": "file format",
    "services/report": "prints the checks",
    "services/report_footings": "prints the footing check",
    "services/report_i18n": "translation",
    "services/shell_fields": "result fields",
    "services/special_members": "which check a member belongs to",
    "services/steel_joints_i18n": "translation",
    "services/unverified_marks": "the mark itself",
}

#: Commands of the Design and Masonry menus that open a check of this repository's own.
VERIFIED_COMMANDS = {
    "design.base_plate", "design.bolted", "design.built_up", "design.column_splices",
    "design.concrete_check", "design.connections", "design.design_basis",
    "design.direct_analysis", "design.drift_check", "design.footing_pressures",
    "design.footings", "design.gussets", "design.joint_connections",
    "design.member_classification", "design.notional_loads", "design.steel_ratios",
}  # fmt: skip


def _covered(name: str, listed: tuple[str, ...]) -> bool:
    return any(name == s or (s.endswith("/") and name.startswith(s)) for s in listed)


def _sources() -> list[str]:
    files = [*SRC.glob("core/**/*.py"), *SRC.glob("services/**/*.py")]
    names = (path.relative_to(SRC).as_posix()[:-3] for path in files)
    return sorted(n for n in names if not n.startswith("services/verification/"))


MARKED = tuple(source for module in MODULES for source in module.sources)


def test_every_design_module_is_verified_or_marked() -> None:
    unknown = []
    for name in _sources():
        text = (SRC / f"{name}.py").read_text(encoding="utf-8")
        design = name.startswith(DESIGN_PACKAGES) or "core.design" in text or CODE.search(text)
        if design and not (_covered(name, (*MARKED, *VERIFIED)) or name in NO_CALCULATION):
            unknown.append(name)
    assert not unknown, (
        f"add to MODULES of core/unverified.py (not yet verified), or say in the test why it "
        f"calculates nothing: {unknown}"
    )


def test_no_file_is_in_two_lists_and_every_one_exists() -> None:
    names = _sources()
    for listed in (*MARKED, *VERIFIED, *NO_CALCULATION):
        assert any(_covered(n, (listed,)) for n in names), f"{listed} is not there any more"
    twice = [
        n for n in names if _covered(n, MARKED) + _covered(n, VERIFIED) + (n in NO_CALCULATION) > 1
    ]
    assert not twice
    assert len({m.key for m in MODULES}) == len(MODULES) == len({m.title for m in MODULES})


def test_every_module_shows_its_mark_somewhere() -> None:
    assert not [m.key for m in MODULES if not (m.windows or m.place)]


def _view_modules() -> dict[str, tuple[set[str], set[str]]]:
    """Each file of the views: its classes and the core and services files it imports."""
    out = {}
    for path in SRC.glob("views/**/*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        classes = {n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
        used = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
                "opensees_studio."
            ):
                base = (node.module or "").removeprefix("opensees_studio.").replace(".", "/")
                used |= {base, *(f"{base}/{alias.name}" for alias in node.names)}
        out[path.relative_to(SRC).as_posix()] = (classes, used)
    return out


VIEWS = _view_modules()
#: Views that read a marked module for something else than its results.
READS_ONLY = {
    "views/dialogs/base_plates.py": "nothing marked but its edition, which it does mark",
    "views/dialogs/composite_beams.py": "the vibration bays it edits",
    "views/dialogs/load_combinations.py": "the crane cases, which it combines",
    "views/dialogs/steel_deck.py": "the deck model it writes",
}


@pytest.mark.parametrize("name", sorted(n for n in VIEWS if n.startswith("views/dialogs/")))
def test_a_window_that_opens_a_marked_module_carries_its_mark(name: str) -> None:
    classes, used = VIEWS[name]
    if name in READS_ONLY:
        return
    opened = [m for m in MODULES if any(_covered(u, m.sources) for u in used)]
    marked = [m for m in MODULES if classes.intersection(m.windows)]
    windows = {c for c in classes if c.endswith(("Dialog", "Wizard"))}
    assert not opened or marked or not windows or any(m.place for m in opened), (
        f"{sorted(windows)} opens {[m.key for m in opened]} without a mark"
    )


def test_the_windows_named_are_there() -> None:
    classes = {c for found, _used in VIEWS.values() for c in found}
    assert not {w for m in MODULES for w in m.windows} - classes


def test_every_design_command_is_verified_or_opens_a_marked_window() -> None:
    from opensees_studio.views.actions.design import DESIGN_ACTIONS

    source = (SRC / "views" / "controllers" / "design.py").read_text(encoding="utf-8")
    methods = {
        node.name: ast.unparse(node)
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef)
    }
    windows = {w for m in MODULES for w in m.windows}
    unknown = []
    for spec in DESIGN_ACTIONS:
        body = methods[str(spec.handler).rsplit(".", 1)[-1]]
        opens = set(re.findall(r"\b(\w+(?:Dialog|Wizard))\b", body))
        if not opens & windows and spec.id not in VERIFIED_COMMANDS:
            unknown.append((spec.id, sorted(opens)))
    assert not unknown


def test_every_memory_table_is_verified_or_marked() -> None:
    from opensees_studio.services.memory_tables import MEMORY_SECTIONS

    ours = {
        "aisc358_rbs", "aisc360_chapter_j", "aisc341_joints", "material_quantities",
        "scbf_capacity_design", "scbf_column_splices", "scbf_gussets", "scbf_joints",
        "scbf_protected_zones",
    }  # fmt: skip
    keys = {key for key, _section in MEMORY_SECTIONS}
    marked = {key for m in MODULES for key in m.memory}
    assert marked <= keys and keys <= marked | ours


# ─────────────────────────── the words ───────────────────────────
def test_every_title_has_its_spanish_and_nothing_is_left_over() -> None:
    assert set(resource("es_unverified")) == {NOTICE, *(m.title for m in MODULES)}


def test_every_box_is_one_of_the_roadmap() -> None:
    roadmap = (ROOT / "docs" / "roadmap.md").read_text(encoding="utf-8")
    for module in MODULES:
        assert f"- ⬜ **{module.box}. " in roadmap, f"{module.key}: box {module.box}"


# ─────────────────────────── the options ───────────────────────────
def _project(**design: object) -> Project:
    return Project(design=DesignSettings.model_validate(design))


def _keys(modules: tuple[Module, ...]) -> set[str]:
    return {m.key for m in modules}


def test_an_edition_is_marked_only_where_it_is_used() -> None:
    old = {"code": "AISC 360-16", "concrete": {"code": "ACI 318-19"}}
    for heading, key in (
        ("Steel frame check — AISC 360-22", "aisc_360_22"),
        ("Footings — ACI 318-25 and the soil", "aci_318_25"),
        ("Structural walls — ACI 318-25", "aci_318_25"),
    ):
        assert key in _keys(modules_of_chapter(heading, _project()))
        assert key not in _keys(modules_of_chapter(heading, _project(**old)))
    eurocode = _project(code="EN 1993-1-1:2022")
    assert "eurocode_3" in _keys(modules_of_chapter("Steel frame check — EN", eurocode))
    assert "eurocode_3" in _keys(modules_of_memory(eurocode))
    assert not modules_of_chapter("Footings — ACI 318-19 and the soil", _project(**old))


def test_an_angle_with_unequal_legs_marks_the_steel_check() -> None:
    for shape, marked in (("L6X4X1/2", True), ("L4X4X3/8", False), ("W12X26", False)):
        project = _project(members=[{"element_id": 1, "shape": shape}])
        found = _keys(modules_of_chapter("Steel frame check", project))
        assert ("unequal_angles" in found) is marked, shape


def test_the_report_chapters_get_the_mark_under_their_heading() -> None:
    body = "<h2>Model</h2><p>a</p><h2>Slabs — ACI 318-19</h2><p>b</p><h3>Slab 1</h3>"
    page = mark_chapters(body, _project())
    slabs = next(m for m in MODULES if m.key == "slabs")
    assert page.count(NOTICE) == 1
    assert page.index("Slabs — ACI") < page.index(NOTICE) < page.index("<p>b</p>")
    assert slabs.title in page


def test_the_notice_names_the_modules() -> None:
    slabs = tuple(m for m in MODULES if m.key == "slabs")
    assert notice(slabs) == f"{NOTICE} {slabs[0].title}."
    assert notice(slabs, "es").startswith(resource("es_unverified")[NOTICE])
    assert notice(()) == ""
