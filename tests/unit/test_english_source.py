"""The source is English: translations are data files, never string literals.

The interface is English by default on every machine (``tests/gui/test_english_interface.py``
checks what the windows show). This reads the string literals of ``src`` (docstrings and
comments are not shown), the English help pages and the English side of the catalog.
"""

from __future__ import annotations

import ast
import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.english import foreign_words

PACKAGE = Path(__file__).resolve().parents[2] / "src" / "opensees_studio"
DATA = PACKAGE / "data"

#: Words a file reads or names, never shown: (file, the literal).
NOT_SHOWN = {
    # Names an imported IFC material may carry, whatever the language it was written in.
    ("services/ifc_import.py", "béton"),
    ("services/ifc_import.py", "acero"),
    # What a table cell may say for "yes".
    ("core/model_tables.py", "sí"),
    # The class names of the masonry layout (``__all__``) and the keys of its rules.
    ("core/masonry/__init__.py", "Castillo"),
    ("core/masonry/__init__.py", "Dala"),
    ("core/masonry/layout.py", "Castillo"),
    ("core/masonry/layout.py", "Dala"),
    # The names of the meshes of the walls.
    ("views/canvas3d/masonry_layer.py", "castillos"),
    ("views/canvas3d/masonry_layer.py", "dalas"),
    # Names a user gives a group, a section or a load pattern, read to tell what it is.
    ("core/tanks/check.py", "Columnas"),
    ("services/material_quantities.py", "acero"),
    ("services/material_quantities.py", "rígid"),
    ("services/storey_checks.py", "PESO PROPIO"),
    ("services/u_frames.py", "Vigas de piso"),
    # The fields of the drawings' title block and the name of a drawing layer.
    ("core/drawings/general_notes.py", "proyecto"),
    ("services/drawings/template.py", "proyecto"),
    ("services/drawings/template.py", "eje"),
}


def _literals(path: Path) -> Iterator[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = {
        id(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
    }
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
        ):
            yield node.lineno, node.value


def test_string_literals_are_english() -> None:
    found = []
    for path in sorted(PACKAGE.rglob("*.py")):
        name = path.relative_to(PACKAGE).as_posix()
        for line, text in _literals(path):
            if text.isidentifier() and (text.startswith("_") or "_" in text):
                continue  # an attribute or a key
            words = foreign_words(text)
            if words and (name, text) not in NOT_SHOWN:
                found.append(f"{name}:{line}: {words} in {text[:80]!r}")
    assert not found, "\n".join(found)


def test_help_pages_are_english() -> None:
    found = []
    for path in sorted((DATA / "help").glob("*.md")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if words := foreign_words(line):
                found.append(f"{path.name}:{number}: {words}")
    assert not found, "\n".join(found)


def test_the_english_side_of_the_catalog_is_english() -> None:
    catalog = json.loads((DATA / "i18n" / "es.json").read_text(encoding="utf-8"))
    found = [f"{words} in {key[:80]!r}" for key in catalog if (words := foreign_words(key))]
    assert not found, "\n".join(found)


@pytest.mark.parametrize(
    "text", ["Nudos", "Ayuda", "Menús", "Árbol", "RNC-07 Tabla 3", "Perfilando la próxima"]
)
def test_the_guard_sees_what_used_to_be_on_screen(text) -> None:
    assert foreign_words(text)


@pytest.mark.parametrize(
    "text", ["NTC-Mampostería 2023", "TBDY 2018 site class", "Steel02 (Giuffré)", "f'c, Ec, m³"]
)
def test_proper_names_and_units_pass(text) -> None:
    assert foreign_words(text) == []
