"""Span forces of every case type against the member split in ten.

The reference (``tests/integration/_span_reference.py``) builds the same 3D
frame twice: the loaded beams as one element each, and each split into ten
elements carrying the same loads. What the application reports at the tenths of
the single element must equal the end forces of the pieces, in both bending
planes, both shears and the torsion, within 1e-6 relative (1e-9 absolute).
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("openseespy")

from opensees_studio.services.element_forces import ForceComponent
from tests.integration import _span_reference as ref


def _both(make: Any, case_id: int = 1) -> tuple[ref.Frame, Any, ref.Frame, Any]:
    single, split = make(False), make(True)
    return single, ref.solve(single, case_id), split, ref.solve(split, case_id)


@pytest.mark.parametrize("row", [0, 1, 3])
def test_a_static_case_with_factors_matches_the_split_member(row: int) -> None:
    ref.assert_matches(*_both(ref.static_case), row=row)


@pytest.mark.parametrize("row", [0, 4, 9])
def test_a_load_controlled_push_matches_the_split_member(row: int) -> None:
    """Load control is a static case stepped by the load factor (Analyze, Static, n steps)."""
    ref.assert_matches(*_both(ref.load_control_case), row=row)


def test_tendon_loads_enter_the_span_forces() -> None:
    """The tendon's pressure and friction along beam A, with the case's factor of 1.1.

    Its curve bends beam A about local z: before, the M3 diagram was a straight line
    between the ends (midspan -23.88 against 32.57 of the split member).
    """
    single, r1, split, r10 = _both(ref.tendon_case)
    ref.assert_matches(single, r1, split, r10)
    reported = ref.midspan(single, r1, "A", ForceComponent.M3, -1)
    assert reported == pytest.approx(ref.midspan(split, r10, "A", ForceComponent.M3, -1), rel=1e-6)


@pytest.mark.parametrize("row", [0, 1, 2], ids=["portal-D", "beam-B-built", "beam-A-loaded"])
def test_a_staged_case_uses_the_loads_of_each_stage(row: int) -> None:
    """Beam B is built and loaded in stage 2, beam A loaded in stage 3.

    Before, the stages had no span loads at all: straight lines between the ends,
    midspan M2 of B -11.10 against 9.48 at stage 2, of A -24.04 against 20.96 at stage 3.
    """
    ref.assert_matches(*_both(ref.staged_case), row=row)


@pytest.mark.parametrize("row", [1, 2])
def test_a_stage_s_self_weight_weighs_what_the_stage_builds(row: int) -> None:
    """The self weight applied with beam B weighs B only, not beam A built before it."""
    single, r1, split, r10 = _both(lambda split: ref.staged_case(split, self_weight=True))
    ref.assert_matches(single, r1, split, r10, row=row)
    from opensees_studio.services.element_forces import case_member_loads

    loads = case_member_loads(single.project, r1, row)
    assert ref.BEAMS["A"][0] not in loads or row == 2  # A carries only its own stage-3 load
    assert len(loads[ref.BEAMS["B"][0]][0]) == 2  # B: its trapezoid and its weight
