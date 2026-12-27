"""The consistent geometric stiffness of a member, written in global axes."""

from __future__ import annotations

import numpy as np
import pytest

from opensees_studio.services.buckling import _beam_block


def _classical(length: float) -> np.ndarray:
    """N/(30 l) times the textbook matrix of one bending plane (v1, θ1, v2, θ2)."""
    lv = length
    return np.array(
        [
            [36, 3 * lv, -36, 3 * lv],
            [3 * lv, 4 * lv**2, -3 * lv, -(lv**2)],
            [-36, -3 * lv, 36, -3 * lv],
            [3 * lv, -(lv**2), -3 * lv, 4 * lv**2],
        ]
    ) / (30 * lv)


def test_2d_member_along_x_is_the_textbook_matrix() -> None:
    block = _beam_block(1.0, np.array([1.0, 0.0]), 2.5, rotations=True)
    # DOFs: u1, v1, θ1, u2, v2, θ2; the axial ones carry nothing.
    bending = block[np.ix_([1, 2, 4, 5], [1, 2, 4, 5])]
    np.testing.assert_allclose(bending, _classical(2.5), atol=1e-14)
    assert not np.any(block[0]) and not np.any(block[3])


def test_3d_member_along_x_bends_alike_in_both_planes() -> None:
    block = _beam_block(1.0, np.array([1.0, 0.0, 0.0]), 3.0, rotations=True)
    # x-y plane: v (1) with θz (5); x-z plane: w (2) with -θy (4).
    xy = block[np.ix_([1, 5, 7, 11], [1, 5, 7, 11])]
    np.testing.assert_allclose(xy, _classical(3.0), atol=1e-14)
    flip = np.diag([1.0, -1.0, 1.0, -1.0])
    xz = block[np.ix_([2, 4, 8, 10], [2, 4, 8, 10])]
    np.testing.assert_allclose(flip @ xz @ flip, _classical(3.0), atol=1e-14)
    # No twist term, nothing along the axis.
    assert not np.any(block[3]) and not np.any(block[0])


@pytest.mark.parametrize("rotations", [True, False])
def test_the_block_turns_with_the_member(rotations: bool) -> None:
    angle = 0.7
    c, s = np.cos(angle), np.sin(angle)
    r = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]]) @ np.array(
        [[1.0, 0.0, 0.0], [0.0, np.cos(0.3), -np.sin(0.3)], [0.0, np.sin(0.3), np.cos(0.3)]]
    )
    axis = np.array([1.0, 0.0, 0.0])
    local = _beam_block(-2.0, axis, 1.7, rotations)
    turned = _beam_block(-2.0, r @ axis, 1.7, rotations)
    big = np.kron(np.eye(local.shape[0] // 3), r)
    np.testing.assert_allclose(turned, big @ local @ big.T, atol=1e-12)
    np.testing.assert_allclose(turned, turned.T, atol=1e-14)


def test_a_truss_has_the_string_term_only() -> None:
    block = _beam_block(4.0, np.array([0.0, 0.0, 1.0]), 2.0, rotations=False)
    p = np.diag([1.0, 1.0, 0.0])
    np.testing.assert_allclose(block, np.block([[2 * p, -2 * p], [-2 * p, 2 * p]]))
