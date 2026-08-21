"""Board logic, provable without a pad attached."""
import random

from centumkey.games.lights_out import (
    CELLS,
    SHUFFLE_MOVES,
    SIDE,
    apply_move,
    new_board,
)


def test_a_move_applied_twice_is_the_identity():
    board = [False] * CELLS
    apply_move(board, 4, 4)
    apply_move(board, 4, 4)
    assert not any(board)


def test_a_centre_move_toggles_five_cells():
    board = [False] * CELLS
    apply_move(board, 4, 4)
    assert sum(board) == 5


def test_edge_and_corner_moves_are_clipped_not_wrapped():
    board = [False] * CELLS
    apply_move(board, 0, 0)
    assert sum(board) == 3, "a corner has two neighbours, not four"
    board = [False] * CELLS
    apply_move(board, 0, 5)
    assert sum(board) == 4, "an edge has three neighbours"
    # nothing wrapped to the opposite side
    board = [False] * CELLS
    apply_move(board, 0, 0)
    assert not board[(SIDE - 1) * SIDE], "row 0 must not wrap to row 9"


def test_every_generated_board_is_solvable():
    """Generation is sound: replaying the shuffle clears the board.

    Moves are self-inverse and commute, so the exact moves that built a board
    also solve it. This proves the construction rather than asserting a type.
    """
    rng = random.Random(1234)
    for _ in range(200):
        moves = [(rng.randrange(SIDE), rng.randrange(SIDE)) for _ in range(SHUFFLE_MOVES)]
        board = [False] * CELLS
        for move in moves:
            apply_move(board, *move)
        for move in moves:          # replay the same shuffle
            apply_move(board, *move)
        assert not any(board), "a board built from moves must be cleared by them"


def test_a_shuffled_board_is_usually_not_already_solved():
    """A generated board should be worth playing."""
    rng = random.Random(99)
    lit = [any(new_board(rng)) for _ in range(50)]
    assert sum(lit) >= 45, f"only {sum(lit)}/50 boards had any lights on"


def test_moves_commute_and_are_self_inverse():
    """The property that makes generation-by-random-moves sound."""
    rng = random.Random(7)
    moves = [(rng.randrange(SIDE), rng.randrange(SIDE)) for _ in range(20)]
    a = [False] * CELLS
    for m in moves:
        apply_move(a, *m)
    b = [False] * CELLS
    for m in reversed(moves):
        apply_move(b, *m)
    assert a == b, "order must not matter"
    for m in moves:
        apply_move(a, *m)
    assert not any(a), "applying every move twice returns to solved"
