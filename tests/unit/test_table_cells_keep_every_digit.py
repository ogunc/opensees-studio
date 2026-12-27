"""No table of the interface copies a rounded number (the owner's ruling).

A cell shows a number short and copies every digit when its text is a ``Shown``
(``rounded``, ``shown_number``, ``with_copy_text``) and ``table_item`` builds it
(``views/table_copy.py``). This reads the source of the views, so it also covers the
tables that need the results of an analysis, which the GUI probes leave empty:

- a ``QTableWidgetItem`` is built directly only from a text with nothing to lose: a
  literal, a name, ``str``, ``repr`` or ``format_float`` of a value;
- a cell of a row (an element of a list or a tuple, or what is appended to one) is not
  plain ``format_number``, under any name; in a function that fills a table it is not an
  f-string with a number format either.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

VIEWS = Path(__file__).resolve().parents[2] / "src" / "opensees_studio" / "views"

#: The one module that may wrap a rounded text: it is what gives it its Copy text.
HELPER = "table_copy.py"
FILLS = {"QTableWidgetItem", "table_item"}
FORMATTERS = frozenset({"format_number"})


def _name(node: ast.AST) -> str:
    if isinstance(node, ast.Call):
        return _name(node.func)
    return node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")


def _rounds(node: ast.AST, names: frozenset[str] = FORMATTERS, *, texts: bool = True) -> bool:
    """Whether the text ``node`` writes may have lost digits: ``names`` are what
    ``format_number`` is called there, ``texts`` whether f-strings count."""

    def deeper(inner: ast.AST) -> bool:
        return _rounds(inner, names, texts=texts)

    if isinstance(node, ast.IfExp):
        return deeper(node.body) or deeper(node.orelse)
    if isinstance(node, ast.BinOp):
        return deeper(node.left) or deeper(node.right)
    if isinstance(node, ast.Call):
        if _name(node) in names:
            return True
        if _name(node) == "map" and node.args:
            return _name(node.args[0]) in names
        return _name(node) in {"tr", "str"} and any(deeper(a) for a in node.args)
    if isinstance(node, ast.JoinedStr) and texts:
        return any(
            isinstance(part, ast.FormattedValue)
            and (part.format_spec is not None or deeper(part.value))
            for part in node.values
        )
    return False


def _aliases(tree: ast.AST) -> frozenset[str]:
    """``format_number`` and the names it is given (``f = format_number``)."""
    given = {
        target.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign) and _name(node.value) == "format_number"
        for target in node.targets
        if isinstance(target, ast.Name) and isinstance(node.value, ast.Name)
    }
    return FORMATTERS | given


def _cells(function: ast.AST) -> Iterator[tuple[ast.expr, bool]]:
    """Each cell of a row in ``function``, and whether an f-string counts there: one that
    is appended or built in a comprehension is mostly a line of a message."""
    for node in ast.walk(function):
        if isinstance(node, ast.List | ast.Tuple):
            for item in node.elts:
                inner = item.value if isinstance(item, ast.Starred) else item
                comprehension = isinstance(inner, ast.GeneratorExp | ast.ListComp)
                yield inner.elt if comprehension else inner, True
        elif isinstance(node, ast.Call) and _name(node) == "append" and len(node.args) == 1:
            yield node.args[0], False
        elif isinstance(node, ast.ListComp):
            yield node.elt, False


def rounded_cells(source: str) -> list[tuple[int, str]]:
    """``(line, code)`` of every cell of ``source`` that copies a rounded number."""
    tree = ast.parse(source)
    found: set[tuple[int, str]] = set()
    for function in ast.walk(tree):
        if not isinstance(function, ast.FunctionDef):
            continue
        names = _aliases(function)
        calls = [n for n in ast.walk(function) if isinstance(n, ast.Call) and _name(n) in FILLS]
        for node in calls:
            if _name(node) == "QTableWidgetItem" and node.args:
                text = node.args[0]
                if _rounds(text, names) or (
                    isinstance(text, ast.Name) and text.id in {"text", "value"}
                ):
                    found.add((node.lineno, ast.unparse(node)))
        found.update(
            (cell.lineno, ast.unparse(cell))
            for cell, texts in _cells(function)
            if _rounds(cell, names, texts=texts and bool(calls))
        )
    return sorted(found)


@pytest.mark.parametrize(
    "path", sorted(VIEWS.rglob("*.py")), ids=lambda p: p.relative_to(VIEWS).as_posix()
)
def test_no_table_copies_a_rounded_number(path: Path) -> None:
    if path.name == HELPER:
        return
    found = rounded_cells(path.read_text(encoding="utf-8"))
    assert not found, "\n".join(f"{path.name}:{line}: {code}" for line, code in found)


def test_what_the_reading_catches() -> None:
    bad = """
def fill(self):
    cells = [name, format_number(x), f"{y:.2f}" if y else "", *(format_number(v) for v in w)]
    for text in cells:
        self.table.setItem(0, 0, QTableWidgetItem(text))
"""
    good = """
def fill(self):
    cells = [name, shown_number(x), rounded("{:.2f}", y) if y else ""]
    for text in cells:
        self.table.setItem(0, 0, table_item(text))
    self.table.setItem(0, 1, QTableWidgetItem(format_float(x)))
    self.message.setText(tr("Largest ratio {r}").format(r=format_number(z)))
"""
    assert len(rounded_cells(bad)) == 4
    assert not rounded_cells(good)
