"""Battleship rules and the computer's aim, provable without a pad attached."""
import random

import pytest

from centumkey.games.battleship import (
    FLASH,
    FLEET,
    HIT,
    MISS,
    SHIP,
    WATER,
    all_sunk,
    colour,
    is_sunk,
    next_target,
    random_fleet,
    ship_at,
    ship_cells,
)


def test_a_horizontal_ship_is_the_span_between_its_ends():
    assert ship_cells((2, 1), (2, 5), 5) == ((2, 1), (2, 2), (2, 3), (2, 4), (2, 5))


def test_a_vertical_ship_is_the_span_between_its_ends():
    assert ship_cells((4, 7), (6, 7), 3) == ((4, 7), (5, 7), (6, 7))


def test_the_ends_may_be_pressed_in_either_order():
    assert ship_cells((6, 7), (4, 7), 3) == ship_cells((4, 7), (6, 7), 3)


def test_a_diagonal_is_not_a_ship():
    assert ship_cells((2, 1), (6, 5), 5) is None


def test_a_span_of_the_wrong_length_is_not_that_ship():
    assert ship_cells((2, 1), (2, 4), 5) is None


def test_a_ship_may_not_run_off_the_board():
    assert ship_cells((0, 8), (0, 12), 5) is None


def test_ship_at_finds_the_ship_on_a_cell_and_nothing_on_water():
    fleet = [ship_cells((0, 0), (0, 4), 5), ship_cells((9, 9), (9, 8), 2)]
    assert ship_at(fleet, (0, 3)) == fleet[0]
    assert ship_at(fleet, (5, 5)) is None


def test_a_ship_is_sunk_only_when_every_cell_is_hit():
    ship = ship_cells((4, 4), (4, 6), 3)
    assert not is_sunk(ship, {(4, 4), (4, 5)})
    assert is_sunk(ship, {(4, 4), (4, 5), (4, 6)})


def test_the_game_ends_when_all_seventeen_cells_are_hit():
    fleet = random_fleet(random.Random(3))
    every_cell = {cell for ship in fleet for cell in ship}
    assert len(every_cell) == 17
    assert not all_sunk(fleet, every_cell - {next(iter(every_cell))})
    assert all_sunk(fleet, every_cell)


@pytest.mark.parametrize("seed", range(50))
def test_a_random_fleet_is_always_legal(seed):
    fleet = random_fleet(random.Random(seed))
    assert sorted(len(s) for s in fleet) == sorted(length for length, _ in FLEET)
    cells = [cell for ship in fleet for cell in ship]
    assert len(set(cells)) == len(cells)                    # no overlaps
    assert all(0 <= r < 10 and 0 <= c < 10 for r, c in cells)
    for ship in fleet:                                      # straight and unbroken
        assert ship_cells(ship[0], ship[-1], len(ship)) == ship


def test_a_random_fleet_is_reproducible_from_a_seed():
    assert random_fleet(random.Random(11)) == random_fleet(random.Random(11))


def test_the_computer_never_fires_at_the_same_cell_twice():
    rng = random.Random(5)
    shots = set()
    for _ in range(100):
        cell = next_target(shots, set(), rng)
        assert cell not in shots
        shots.add(cell)
    assert len(shots) == 100                                # the whole board, no repeats


def test_after_a_hit_the_computer_works_outward_from_it():
    rng = random.Random(5)
    assert next_target({(4, 4)}, {(4, 4)}, rng) in {(3, 4), (5, 4), (4, 3), (4, 5)}


def test_the_computer_does_not_probe_off_the_edge():
    rng = random.Random(5)
    assert next_target({(0, 0)}, {(0, 0)}, rng) in {(0, 1), (1, 0)}


def test_with_no_live_hits_the_computer_hunts_anywhere():
    """Not adjacency-bound when nothing is wounded -- otherwise it would stall."""
    rng = random.Random(5)
    assert next_target(set(), set(), rng) is not None


# --- the palette -------------------------------------------------------------
#
# Which board you are looking at is carried by SATURATION, and what a cell means
# is carried by HUE. These tests hold that rule to the code, so it cannot decay
# into a list of hand-picked constants that happen to look right today.

STATES = (WATER, MISS, HIT, SHIP)


@pytest.mark.parametrize("state", STATES)
def test_a_state_is_the_same_hue_on_both_boards(state):
    assert colour(state, mine=False)[0] == colour(state, mine=True)[0]


@pytest.mark.parametrize("state", STATES)
def test_the_two_boards_differ_only_in_saturation(state):
    theirs, mine = colour(state, mine=False), colour(state, mine=True)
    assert theirs != mine
    assert (theirs[0], theirs[2]) == (mine[0], mine[2])


@pytest.mark.parametrize("mine", (False, True))
def test_no_two_states_share_a_colour_on_one_board(mine):
    """The guard that matters: adding a fifth state must not silently reuse a
    hue and make two different things on the board look identical."""
    assert len({colour(state, mine=mine) for state in STATES}) == len(STATES)


def test_the_splash_is_not_any_board_colour():
    assert FLASH not in {colour(s, m) for s in STATES for m in (False, True)}
