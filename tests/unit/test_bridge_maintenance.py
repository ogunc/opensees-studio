"""The maintenance vehicle of the pedestrian bridge Guide (Art. 3.2) across a deck."""

from __future__ import annotations

import numpy as np
import pytest

from opensees_studio.core.bridges import pedestrian as ped
from opensees_studio.core.bridges.aashto_lrfd import FOOT, KIP, AashtoError
from opensees_studio.core.bridges.maintenance import MaintenanceDeck
from opensees_studio.core.influence import moving_load_envelope

SPAN = 100.0 * FOOT
STOPS = np.linspace(0.0, SPAN, 21)
#: Midspan moment of a simple span for a unit load (m per N).
MIDSPAN = np.where(STOPS <= SPAN / 2, STOPS / 2.0, (SPAN - STOPS) / 2.0)


def test_one_stringer_line_takes_the_whole_truck() -> None:
    # H10 midspan moment, rear axle at midspan: 16 · 25 + 4 · 18 = 472 kip-ft.
    deck = MaintenanceDeck([0.0], -2.0, 2.0, STOPS, ped.vehicle_named("H10"))
    found = deck.envelope(MIDSPAN[None, :])
    assert found.maximum == pytest.approx(472.0 * KIP * FOOT, rel=1e-9)
    assert found.minimum == 0.0


def test_the_wheels_go_to_the_stringers_by_the_lever_rule() -> None:
    # Lines at 0 and 3 m, deck from 0 to 3 m: the wheels at 0 and 6 ft put
    # (1 + (1 - 1.8288 / 3)) / 2 = 0.6952 of the truck on the first line.
    deck = MaintenanceDeck([0.0, 3.0], 0.0, 3.0, STOPS, ped.vehicle_named("H5"))
    assert deck.positions == pytest.approx([0.0, 3.0 - 6.0 * FOOT])
    found = deck.envelope(np.vstack([MIDSPAN, np.zeros_like(MIDSPAN)]))
    share = (1.0 + (1.0 - 6.0 * FOOT / 3.0)) / 2.0
    assert found.maximum == pytest.approx(share * 236.0 * KIP * FOOT, rel=1e-9)
    assert found.wheel_at_maximum == pytest.approx(0.0)


def test_every_axle_counts_with_its_sign() -> None:
    # A line that changes sign: the scalar sweep keeps both axles too.
    line = np.sin(2.0 * np.pi * STOPS / SPAN)
    deck = MaintenanceDeck([0.0], -1.0, 1.0, STOPS, ped.vehicle_named("H10"))
    found = deck.envelope(line[None, :])
    scalar = moving_load_envelope(STOPS, line, ped.vehicle_named("H10").axles)
    assert found.maximum == pytest.approx(scalar.maximum, rel=1e-9)
    assert found.minimum == pytest.approx(scalar.minimum, rel=1e-9)


def test_a_deck_narrower_than_the_wheels_is_refused() -> None:
    with pytest.raises(AashtoError):
        MaintenanceDeck([0.0], 0.0, 1.0, STOPS, ped.vehicle_named("H5"))
