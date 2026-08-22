"""Battleship rules and the computer's aim, provable without a pad attached."""
import random

import pytest

from centumkey.games.battleship import (
    FLASH,
    FLEET,
    HIT,
    MISS,
    SHIP,
    SUNK,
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
# An earlier scheme carried WHICH BOARD in the saturation of every cell, with
# hue free for state. Played on the pad, that failed: at s=110 four hues are not
# tellable apart, and the computer's misses could not be found in your own
# ocean. Moving the miss hue right across the wheel barely helped, so it was
# saturation crushing hue in general (issue #5).
#
# So identity now rides on ONE hue. Only the water differs between boards --
# saturated blue is yours, washed blue is theirs -- which is the case Life
# measured as legible. Every other state is the same on both, at full
# saturation, where hue survives.

STATES = (WATER, MISS, HIT, SHIP, SUNK)


def test_only_the_water_differs_between_the_two_boards():
    for state in (MISS, HIT, SHIP, SUNK):
        assert colour(state, mine=True) == colour(state, mine=False)
    assert colour(WATER, mine=True) != colour(WATER, mine=False)


def test_the_two_waters_are_one_hue_at_two_saturations():
    """The identity signal, and the whole of it."""
    mine, theirs = colour(WATER, mine=True), colour(WATER, mine=False)
    assert mine[0] == theirs[0]
    assert mine[1] > theirs[1]


def test_damage_is_the_miss_colour_with_the_saturation_taken_out():
    """Pink is red washed out, and that is the point: a shot that found a ship
    is the same event as a shot that did not, one step further on."""
    assert colour(HIT)[0] == colour(MISS)[0]
    assert colour(HIT)[1] < colour(MISS)[1]


@pytest.mark.parametrize("mine", (False, True))
def test_no_two_states_share_a_colour_on_one_board(mine):
    """The guard that matters: a new state must not quietly reuse a colour and
    make two different things on the board look identical."""
    assert len({colour(state, mine=mine) for state in STATES}) == len(STATES)


def test_every_state_is_legibly_saturated_except_the_two_that_are_meant_not_to_be():
    """Washed is a signal, not a default. Only their water and pink damage are
    below full saturation, and neither is as washed out as the s=110 that
    failed."""
    washed = {state for state in STATES if colour(state)[1] < 255}
    assert washed == {WATER, HIT}
    assert all(colour(state)[1] >= 120 for state in STATES)


def test_the_splash_is_not_any_board_colour():
    assert FLASH not in {colour(s, m) for s in STATES for m in (False, True)}


# --- the pad between phases ---------------------------------------------------


def held_pad(monkeypatch, taps, polls_before_quit=80):
    """A stubbed pad that plays `taps` and then HOLDS the last one down.

    Which is what a hand does. You press the stern of your last ship and the
    game moves on to firing while your finger is still on the key.
    """
    from centumkey.games import battleship

    # A leading empty poll for each phase's seed read, which asks the matrix
    # what is ALREADY down before it starts watching for changes. Without them
    # the seed swallows a tap, placement never completes, and this test passes
    # by doing nothing.
    queue = [set()]
    for cell in taps:
        queue += [{cell}, set()]
    queue[-1] = {taps[-1]}                      # never let go of the last one
    keys = [None] * polls_before_quit + ["q"]

    monkeypatch.setattr(battleship, "read_matrix",
                        lambda fd: queue.pop(0) if queue else {taps[-1]})
    monkeypatch.setattr(battleship, "poll_key",
                        lambda: keys.pop(0) if keys else "q")
    monkeypatch.setattr(battleship, "write_colours", lambda fd, colours: None)
    monkeypatch.setattr(battleship, "borrowed_pad",
                        lambda fd: __import__("contextlib").nullcontext())
    for slow in ("POLL_S", "BLINK_S", "SWEEP_S", "SETTLE_S", "SPLASH_S"):
        monkeypatch.setattr(battleship, slow, 0)


def test_a_key_still_held_from_placement_does_not_fire_a_shot(monkeypatch, capsys):
    """The bug: firing began with an empty record of what was already down, so
    the finger resting on the last ship's stern read as a fresh press and the
    game took a shot nobody aimed."""
    from centumkey.games import battleship

    placement = [(0, 0), (0, 4), (1, 0), (1, 3), (2, 0),
                 (2, 2), (3, 0), (3, 2), (4, 0), (4, 1)]
    held_pad(monkeypatch, placement)
    battleship.play(None, seed=1)

    printed = capsys.readouterr().out
    assert "miss" not in printed, "a shot was fired by a key nobody pressed"
    assert "hit" not in printed


# --- flashing a result --------------------------------------------------------


def drawn(monkeypatch):
    """Capture the frames a render pushes, instead of sending them to a pad."""
    from centumkey.games import battleship

    frames = []
    monkeypatch.setattr(battleship, "write_colours",
                        lambda fd, colours: frames.append(list(colours)))
    return frames


def test_their_ocean_flashes_every_cell_it_is_given(monkeypatch):
    """A sinking shot flashes the whole hull, not just the cell you hit."""
    from centumkey.games import battleship

    frames = drawn(monkeypatch)
    ship = ship_cells((3, 3), (3, 5), 3)
    battleship.render_theirs(None, set(ship), set(ship), set(ship), flash=ship)

    board = frames[-1]
    for row, col in ship:
        assert board[row * 10 + col] == FLASH
    assert board[0] == colour(WATER), "cells outside the flash should be untouched"


def test_your_ocean_flashes_every_cell_it_is_given(monkeypatch):
    from centumkey.games import battleship

    frames = drawn(monkeypatch)
    ship = ship_cells((7, 2), (7, 3), 2)
    battleship.render_mine(None, [ship], set(ship), set(ship), set(ship), flash=ship)

    board = frames[-1]
    for row, col in ship:
        assert board[row * 10 + col] == FLASH
    assert board[0] == colour(WATER, mine=True)


def test_a_flash_of_nothing_leaves_the_board_alone(monkeypatch):
    from centumkey.games import battleship

    frames = drawn(monkeypatch)
    battleship.render_theirs(None, set(), set(), set())
    assert set(frames[-1]) == {colour(WATER)}
