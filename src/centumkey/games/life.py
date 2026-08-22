"""Conway's Game of Life on the pad's 10x10 grid -- draw it, then watch it run.

The board is the keypad: press cells to compose a pattern, then start the
clock and the pattern lives or dies on its own.

THE BOARD WRAPS. Column 9 neighbours column 0 and row 9 neighbours row 0, so
the 100 cells are a torus rather than a cropped plane. On a board this small
dead borders would dissolve nearly everything within a few dozen generations;
on a torus a glider crosses the pad forever, returning to its starting cells
every 40 generations.
"""
import random
import time

from .pad import (
    CELLS,
    POLL_S,
    SIDE,
    borrowed_pad,
    poll_key,
    read_matrix,
    write_colours,
)

DENSITY = 0.35               # live fraction of a random fill


def neighbours(index):
    """The eight cells around `index`, wrapping at every edge."""
    row, col = divmod(index, SIDE)
    for d_row in (-1, 0, 1):
        for d_col in (-1, 0, 1):
            if d_row or d_col:
                yield ((row + d_row) % SIDE) * SIDE + (col + d_col) % SIDE


def step(board):
    """One generation, B3/S23. Returns a new board; never edits the one given.

    Computing in place would feed already-updated cells into the neighbour
    counts of cells not yet visited, which is a different automaton.
    """
    generation = []
    for i, alive in enumerate(board):
        count = sum(board[j] for j in neighbours(i))
        generation.append(count == 3 or (alive and count == 2))
    return generation


def random_board(rng=None, density=DENSITY):
    """A random fill. Takes an rng so a board can be reproduced from a seed."""
    rng = rng or random.Random()
    return [rng.random() < density for _ in range(CELLS)]


# Live cells are the amber of Lights Out. The two DEAD colours are the same
# blue at different SATURATIONS, and that is the whole mode indicator: the
# board itself says whether the clock is running, so the player never has to
# look away at the terminal to find out.
#
# Saturation is the one channel available for this. The firmware discards the
# per-key VALUE -- every per-key mode overwrites it with the global brightness
# (see the note in lights_out.py) -- so a cell cannot be dimmed. It CAN be
# washed out towards white: s=110 against s=255 is obvious at a glance across a
# desk, and never mistakable for the amber. Measured by playing it, not derived
# -- the pair was chosen before anyone had seen it on the hardware.
LIVE = (35, 255, 255)        # amber
DEAD_RUNNING = (170, 255, 255)   # blue
DEAD_DRAWING = (170, 110, 255)   # the same blue, washed out

GENERATION_S = 0.5


def render(fd, board, running):
    dead = DEAD_RUNNING if running else DEAD_DRAWING
    write_colours(fd, [LIVE if alive else dead for alive in board])


def play(fd, interval=GENERATION_S, density=DENSITY):
    """Run the game on an already-open pad handle.

    The caller owns the handle and closes it; `borrowed_pad` restores what the
    game borrowed but does not close, so there is exactly one owner.
    """
    if interval <= 0:
        raise SystemExit(f"interval must be positive, got {interval}")
    if not 0 <= density <= 1:
        raise SystemExit(f"density must be 0-1, got {density}")

    with borrowed_pad(fd):
        try:
            board = [False] * CELLS
            running = False
            generation = 0
            recent = []          # the last two generations, for settling
            # seeded from the live matrix, not from nothing: a key already
            # down would otherwise read as a fresh press (see battleship.py,
            # where the same empty seed fired a shot between phases)
            was_pressed = read_matrix(fd)
            next_tick = 0.0

            print("Game of Life -- press keys to draw a pattern, then run it.")
            print("  space  run / pause        s  one generation")
            print("  r      random fill        c  clear")
            print("  q      quit")
            render(fd, board, running)

            while True:
                dirty = False

                pressed = read_matrix(fd)
                for row, col in pressed - was_pressed:   # newly pressed only
                    board[row * SIDE + col] = not board[row * SIDE + col]
                    # touching the board is also how you pause: an edit mid-run
                    # would otherwise be overwritten by the next generation
                    # before it could be seen
                    running = False
                    generation, recent, dirty = 0, [], True
                was_pressed = pressed

                key = poll_key()
                if key == "q":
                    print("quitting")
                    break
                elif key == " ":
                    running = not running
                    recent = []
                    next_tick = time.monotonic() + interval
                    print("running" if running else f"paused at generation {generation}")
                    dirty = True
                elif key == "s":
                    running = False
                    board = step(board)
                    generation, recent, dirty = generation + 1, [], True
                    print(f"generation {generation}")
                elif key == "r":
                    board = random_board(density=density)
                    running = False
                    generation, recent, dirty = 0, [], True
                    print(f"random fill at density {density}")
                elif key == "c":
                    board = [False] * CELLS
                    running = False
                    generation, recent, dirty = 0, [], True
                    print("cleared")

                now = time.monotonic()
                if running and now >= next_tick:
                    # Never let the clock accumulate a debt it would then pay
                    # back as a burst: an interval shorter than the loop simply
                    # runs every iteration.
                    next_tick = max(next_tick + interval, now)
                    generation += 1
                    previous, board = board, step(board)
                    recent = [previous, *recent][:2]     # generations n-1, n-2
                    dirty = True

                    # Stop when there is nothing left to watch. Comparing
                    # against the last TWO generations catches both the still
                    # lifes and the period-2 oscillators (blinkers, toads) that
                    # a 10x10 torus settles into within a few dozen turns.
                    if not any(board):
                        running = False
                        print(f"extinct at generation {generation}")
                    elif board in recent:
                        running = False
                        print(f"settled at generation {generation}")

                if dirty:
                    render(fd, board, running)
                time.sleep(POLL_S)

        except KeyboardInterrupt:
            print("\nquitting")
    return 0
