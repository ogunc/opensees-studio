"""The source is English: translations are data files, never string literals.

The interface is English by default on every machine (``tests/gui/test_english_interface.py``
checks what the windows show). This reads the string literals of ``src`` (docstrings and
comments are not shown), the English help pages and the English side of the catalog.
"""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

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


#: Spanish words of the source that nobody is shown, by file: names read from a project or
#: a file, keys, and names of functions. ``*``: in any file (``media`` is a folder of a .docx, ``Español`` the
#: name of the language in a list of languages).
NOT_SHOWN_WORDS = {
    "*": {"media", "español"},
    # The names of the wizards' groups, read in either language to tell what a member is.
    "core/bridges/check.py": {
        "cuerdas", "superiores", "inferiores", "postes", "extremos", "montantes", "arriostre",
        "inferior", "superior", "diagonales", "puntales",
    },
    "core/towers/check.py": {"poste", "cruceta", "patas", "diagonales", "horizontales"},
    "core/tanks/check.py": {"puntales"},
    "core/towers/guyed.py": {"vientos"},
    "services/bridge_check.py": {"cuerdas", "superiores", "arriostre", "superior"},
    "services/u_frames.py": {"cuerdas", "superiores", "montantes", "postes", "extremos"},
    "services/material_quantities.py": {"bloque"},
    # The keys of the title block and the names of the template's functions.
    "core/drawings/general_notes.py": {"empresa", "cliente", "revisiones", "fecha"},
    "services/drawings/template.py": {
        "capas", "formatos", "tipos", "texto", "revisiones", "cliente", "empresa",
        "fecha",
    },
    # A function of Tcl.
    "services/tcl_expr.py": {"atan"},
    # English, in the Spanish texts only as the name of a rule.
    "services/report_storey_checks.py": {"exemption"},
}  # fmt: skip
_WORD = re.compile(r"\b[a-zA-ZáéíóúüñÁÉÍÓÚÜÑ]{4,}\b")  # shorter ones are mostly symbols


def _words(text: str) -> set[str]:
    return {word.lower() for word in _WORD.findall(text)}


def _strings(data: Any) -> Iterator[str]:
    if isinstance(data, str):
        yield data
    elif isinstance(data, dict | list):
        for value in data.values() if isinstance(data, dict) else data:
            yield from _strings(value)


def _spanish_vocabulary() -> set[str]:
    """The words of the Spanish texts and help that no English text of the package has."""
    spanish: set[str] = set()
    english: set[str] = set()
    for path in (DATA / "i18n").glob("*.json"):
        texts = json.loads(path.read_text(encoding="utf-8"))
        side = english if path.name.startswith("en_") else spanish
        for text in _strings(texts):
            side |= _words(text)
        if path.name == "es.json":
            english |= _words(" ".join(texts))
    for path in (DATA / "help").rglob("*.md"):
        side = english if path.parent.name == "help" else spanish
        side |= _words(path.read_text(encoding="utf-8"))
    for path in PACKAGE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
                english |= _words(str(node.value.value))
    return spanish - english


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


def test_no_literal_has_a_word_of_the_spanish_texts() -> None:
    """The list of stop words is short; the Spanish texts themselves are the long one."""
    vocabulary = _spanish_vocabulary()
    assert len(vocabulary) > 2000
    assert {"planilla", "traslapes", "lámina"} <= vocabulary
    found = []
    for path in sorted(PACKAGE.rglob("*.py")):
        name = path.relative_to(PACKAGE).as_posix()
        known = NOT_SHOWN_WORDS["*"] | NOT_SHOWN_WORDS.get(name, set())
        for line, text in _literals(path):
            if (name, text) in NOT_SHOWN or (text.isidentifier() and "_" in text):
                continue
            if words := (_words(text) & vocabulary) - known:
                found.append(f"{name}:{line}: {sorted(words)} in {text[:80]!r}")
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
