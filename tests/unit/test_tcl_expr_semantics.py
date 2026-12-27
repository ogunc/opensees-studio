"""``expr`` in an imported Tcl script means what Tcl means (audit 2026-12-05, M4).

The importer used Python's arithmetic: ``7/2`` gave 3.5 where Tcl gives 3,
``^`` was read as a power where Tcl reads XOR, ``int()`` and ``round()`` were
left unevaluated, and an exponent tower kept the import busy for seconds.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from opensees_studio.services.tcl_expr import arithmetic as _arithmetic
from opensees_studio.services.tcl_import import import_tcl


@pytest.mark.parametrize(
    ("expression", "tcl"),
    [
        ("7/2", "3"),
        ("-7/2", "-4"),  # Tcl rounds integer division towards minus infinity
        ("7.0/2", "3.5"),
        ("7/2.0", "3.5"),
        ("2^3", "1"),  # XOR, not a power
        ("2**3", "8"),
        ("2*3.0", "6.0"),  # a float keeps its point
        ("int(7.9)", "7"),
        ("int(-7.9)", "-7"),
        ("round(2.5)", "3"),
        ("round(-2.5)", "-3"),
        ("ceil(2.1)", "3.0"),
        ("floor(2.9)", "2.0"),
        ("double(3)", "3.0"),
        ("pow(2,3)", "8.0"),
        ("fmod(7,3)", "1.0"),
        ("hypot(3,4)", "5.0"),
        ("wide(7.9)", "7"),
        ("1 < 2", "1"),
    ],
)
def test_expr_follows_tcl(expression: str, tcl: str) -> None:
    assert _arithmetic(expression) == tcl


def test_an_exponent_tower_is_refused_at_once() -> None:
    started = time.perf_counter()
    assert _arithmetic("9**9**9") == "9**9**9"  # left unevaluated, as a division by zero is
    assert time.perf_counter() - started < 1.0


def test_a_whole_float_still_names_a_node_and_a_float_still_divides(tmp_path: Path) -> None:
    path = tmp_path / "model.tcl"
    path.write_text(
        """
model basic -ndm 2 -ndf 3
set L [expr 2*3.0]
set n 4
set half [expr 7/2]
node [expr 2*3.0] 0.0 0.0
node 2 [expr $L/$n] 0.0
node 3 $half 0.0
""",
        encoding="utf-8",
    )
    imported = import_tcl(path)
    coords = {node.id: node.coords[0] for node in imported.project.nodes}
    assert coords == {6: 0.0, 2: 1.5, 3: 3.0}
