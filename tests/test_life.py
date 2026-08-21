"""Conway's rules on a 10x10 torus, provable without a pad attached."""
import random

from centumkey.games.life import CELLS, SIDE, random_board, step


def board_of(*cells):
    """A board with exactly these (row, col) cells alive."""
    board = [False] * CELLS
    for row, col in cells:
        board[row * SIDE + col] = True
    return board


def live(board):
    """The live cells, as {(row, col)} -- what the assertions compare."""
    return {(i // SIDE, i % SIDE) for i, on in enumerate(board) if on}


def test_an_empty_board_stays_empty():
    assert live(step([False] * CELLS)) == set()


def test_a_lone_cell_dies_of_underpopulation():
    assert live(step(board_of((4, 4)))) == set()


def test_a_block_is_a_still_life():
    block = {(4, 4), (4, 5), (5, 4), (5, 5)}
    assert live(step(board_of(*block))) == block


def test_a_blinker_oscillates_with_period_two():
    horizontal = board_of((4, 3), (4, 4), (4, 5))
    vertical = step(horizontal)
    assert live(vertical) == {(3, 4), (4, 4), (5, 4)}
    assert live(step(vertical)) == live(horizontal)


def test_a_glider_crosses_an_edge_intact():
    """The wrap, seen once: a glider straddling column 9 keeps its shape.

    On a board with dead borders this generation would lose the cells that
    fell off the right-hand side.
    """
    glider = board_of((0, 0), (1, 1), (1, 2), (2, 0), (2, 1))
    assert len(live(step(glider))) == 5


def test_a_glider_returns_to_its_start_after_forty_generations():
    """The strongest evidence that both axes wrap.

    A glider travels one cell diagonally every four generations, so on a
    10x10 torus it needs 40 to come home. Getting there requires the board to
    wrap in BOTH directions -- clip either one and the pattern dies against
    the edge long before.
    """
    start = board_of((0, 1), (1, 2), (2, 0), (2, 1), (2, 2))
    board = start
    for _ in range(40):
        board = step(board)
    assert live(board) == live(start)


def test_a_glider_is_somewhere_else_after_four_generations():
    """Guards the test above: 40 gens of a STILL pattern would also pass."""
    start = board_of((0, 1), (1, 2), (2, 0), (2, 1), (2, 2))
    board = start
    for _ in range(4):
        board = step(board)
    assert live(board) != live(start)
    assert len(live(board)) == 5


def test_step_leaves_the_board_it_was_given_alone():
    """Generations must not be computed in place: cells already updated would
    then feed the neighbour counts of cells not yet visited."""
    blinker = board_of((4, 3), (4, 4), (4, 5))
    before = list(blinker)
    step(blinker)
    assert blinker == before


def test_random_board_is_reproducible_from_a_seed():
    first = random_board(random.Random(7))
    second = random_board(random.Random(7))
    assert first == second


def test_random_board_density_zero_is_empty():
    assert live(random_board(random.Random(1), density=0.0)) == set()


def test_random_board_density_one_fills_the_grid():
    assert len(live(random_board(random.Random(1), density=1.0))) == CELLS
