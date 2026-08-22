"""Lights Out on the pad's 10x10 grid -- the board IS the keypad.

Press a key: it and its orthogonal neighbours toggle. Clear every light to win.

The pad plumbing this stands on -- borrowing the display, reading the switch
matrix, keeping the pad's keystrokes out of the terminal -- lives in `pad.py`.
What is here is Lights Out and nothing else.
"""
import random
import time

from .pad import CELLS, POLL_S, SIDE, borrowed_pad, read_matrix, write_colours

# THE PER-KEY VALUE IS IGNORED BY THE FIRMWARE. In every per-key mode,
# Keychron's effect overwrites it with the GLOBAL brightness:
#
#     hsv   = per_key_led[i];
#     hsv.v = rgb_matrix_config.hsv.v;      <- per-key v discarded
#
# (per_key_rgb.c; two modes even carry a commented-out `hsv.v =
# per_key_led[i].v;`, so it was considered and deliberately disabled.)
#
# So a cell CANNOT be turned off individually, and these differ by HUE and
# SATURATION only -- the third number is along for the ride. An earlier
# version used (0, 0, 0) for unlit and got WHITE: h=0 s=0 at global
# brightness is unsaturated, not dark.
#
# Amber and blue are chosen for separation rather than taste: near-opposite
# hues, both fully saturated, and the standard pair that survives the common
# forms of colour-vision deficiency.
LIT = (35, 255, 255)         # amber
DARK = (170, 255, 255)       # blue
WIN = (85, 255, 255)         # green

SHUFFLE_MOVES = 12


def apply_move(board, row, col):
    """Toggle a cell and its orthogonal neighbours, clipped at the edge."""
    for d_row, d_col in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)):
        r, c = row + d_row, col + d_col
        if 0 <= r < SIDE and 0 <= c < SIDE:
            board[r * SIDE + c] = not board[r * SIDE + c]


def new_board(rng=None):
    """A board reachable from solved, so a solution always exists."""
    rng = rng or random.Random()
    board = [False] * CELLS
    for _ in range(SHUFFLE_MOVES):
        apply_move(board, rng.randrange(SIDE), rng.randrange(SIDE))
    return board


def render(fd, board):
    write_colours(fd, [LIT if on else DARK for on in board])


def celebrate(fd):
    """The board fills green from the top, then clears."""
    for row in range(SIDE):
        write_colours(fd, [WIN if i // SIDE <= row else DARK for i in range(CELLS)])
        time.sleep(0.05)
    time.sleep(0.4)


def play(fd):
    """Run the game on an already-open pad handle.

    The caller owns the handle and closes it; `borrowed_pad` restores what the
    game borrowed but does not close, so there is exactly one owner.
    """
    with borrowed_pad(fd):
        try:
            board = new_board()
            render(fd, board)
            # seeded from the live matrix, not from nothing: a key already
            # down would otherwise read as a fresh press (see battleship.py,
            # where the same empty seed fired a shot between phases)
            was_pressed = read_matrix(fd)
            print("Lights Out -- press a key to toggle it and its neighbours.")
            print("Clear the board to win. Ctrl-C to quit.")

            while True:
                pressed = read_matrix(fd)
                for cell in pressed - was_pressed:      # newly pressed only
                    apply_move(board, *cell)
                    render(fd, board)
                    if not any(board):
                        print("solved -- new board")
                        celebrate(fd)
                        board = new_board()
                        render(fd, board)
                was_pressed = pressed
                time.sleep(POLL_S)

        except KeyboardInterrupt:
            print("\nquitting")
    return 0
