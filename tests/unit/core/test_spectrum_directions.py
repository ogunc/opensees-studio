"""Directions and accidental eccentricity of a response spectrum case: model and rules."""

from __future__ import annotations

import numpy as np
import pytest
from pydantic import ValidationError

from opensees_studio.core import ResponseSpectrumCase, SpectrumDirection
from opensees_studio.core.combinations import ALL_DIRECTIONS, lateral_variants
from opensees_studio.core.modal_combination import combine_directions


def _case(**fields) -> ResponseSpectrumCase:  # type: ignore[no-untyped-def]
    return ResponseSpectrumCase(
        id=1, name="RS", modal_case_id=1, spectrum_id=1, direction=1, **fields
    )


def test_a_plain_case_saves_as_before() -> None:
    assert set(_case().model_dump()) == {
        "id",
        "name",
        "type",
        "modal_case_id",
        "spectrum_id",
        "direction",
        "combination",
        "damping_ratio",
        "closely_spaced_ratio",
    }


def test_the_new_options_survive_a_dump() -> None:
    case = _case(
        accidental_eccentricity=0.05,
        other_directions=[SpectrumDirection(direction=2, spectrum_id=3, scale_factor=0.5)],
        directional_combination="ABS",
        orthogonal_factor=0.4,
    )
    assert ResponseSpectrumCase.model_validate(case.model_dump(mode="json")) == case


def test_a_direction_enters_once() -> None:
    with pytest.raises(ValidationError, match="once in each direction"):
        _case(other_directions=[SpectrumDirection(direction=1, spectrum_id=1)])


def test_scale_factors_are_set_per_direction() -> None:
    case = _case(other_directions=[SpectrumDirection(direction=2, spectrum_id=1)])
    scaled = case.with_scale_factors({2: 1.5})
    assert [d.scale_factor for d in scaled.all_directions()] == [1.0, 1.5]
    assert [d.scale_factor for d in case.all_directions()] == [1.0, 1.0]


def test_the_directional_rules() -> None:
    peaks = [np.array([3.0, 1.0]), np.array([4.0, 10.0])]
    np.testing.assert_allclose(combine_directions(peaks, "SRSS"), [5.0, np.sqrt(101.0)])
    np.testing.assert_allclose(combine_directions(peaks, "ABS", 0.3), [4.9, 10.3])
    np.testing.assert_allclose(combine_directions(peaks, "ABS", 1.0), [7.0, 11.0])
    with pytest.raises(ValueError, match="Unsupported"):
        combine_directions(peaks, "CQC3")


def test_a_case_with_both_directions_is_not_paired_again() -> None:
    """X, Y and a case that holds both: 100 % + 30 % is for the first two only."""
    variants = lateral_variants(
        [1, 2, 3], [1, 2, 3], orthogonal=True, directions={3: ALL_DIRECTIONS}
    )
    assert variants == [((1.0, 1), (0.3, 2)), ((0.3, 1), (1.0, 2)), ((1.0, 3),)] or variants == [
        ((1.0, 1), (0.3, 2)),
        ((1.0, 2), (0.3, 1)),
        ((1.0, 3),),
    ]
