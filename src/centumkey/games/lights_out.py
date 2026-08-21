"""Lights Out on the pad's 10x10 grid -- the board IS the keypad.

Press a key: it and its orthogonal neighbours toggle. Clear every light to win.

WHAT THIS BORROWS AND GIVES BACK. The game overwrites all 100 per-key colours
and changes the active RGB matrix effect. Both are read at startup and restored
in a `finally`, so Ctrl-C and a crash both put the pad back as it was found.

WHAT IT NEVER DOES. It writes no EEPROM and does not touch the keymap. Key
positions are READ from the switch matrix, so it does not matter that every key
ships sending KC_1. The forbidden commands are stated once, in protocol.py.
"""
import contextlib
import random
import sys
import termios
import time
import tty

from ..hid import rgb, via, via_get_effect, via_set_effect
from ..protocol import (
    MAX_LEDS_PER_CALL,
    PER_KEY_RGB_GET_COLOR,
    PER_KEY_RGB_SET_COLOR,
    PER_KEY_RGB_SET_TYPE,
    PER_KEY_RGB_SOLID,
    RGB_GET_LED_COUNT,
    RGB_MATRIX_MODE_MAX_SENTINEL,
    VIA_DYNAMIC_KEYMAP_GET_KEYCODE,
    VIA_GET_KEYBOARD_VALUE,
    VIA_SWITCH_MATRIX_STATE,
)

SIDE = 10
CELLS = SIDE * SIDE

KC_1 = 0x001E                # what every key sends after the corner remap
CORNERS = ((0, 0), (0, 9), (9, 0), (9, 9))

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

POLL_S = 0.01                # ~90/sec, matching the measured rate
SHUFFLE_MOVES = 12


@contextlib.contextmanager
def quiet_terminal():
    """Stop the pad's keypresses from typing into the terminal while playing.

    Every key on this pad sends KC_1, so a game session otherwise fills the
    scrollback with `1111111...`. Raw mode with echo off swallows them; the
    original settings are restored on every exit path, including Ctrl-C.

    Does nothing when stdin is not a tty (piped, or under a test runner), so
    the game stays runnable in those contexts rather than raising.
    """
    if not sys.stdin.isatty():
        yield
        return
    saved = termios.tcgetattr(sys.stdin)
    try:
        tty.setcbreak(sys.stdin.fileno())
        yield
    finally:
        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, saved)
        # discard anything typed while playing, so it does not land on the
        # shell prompt the moment the game exits
        termios.tcflush(sys.stdin, termios.TCIFLUSH)


def read_matrix(fd):
    """Which keys are down, as {(row, col)}. The firmware debounces this."""
    reply = via(fd, VIA_GET_KEYBOARD_VALUE, VIA_SWITCH_MATRIX_STATE, 0)
    pressed = set()
    for row in range(SIDE):
        bits = (reply[3 + row * 2] << 8) | reply[4 + row * 2]
        for col in range(SIDE):
            if bits & (1 << col):
                pressed.add((row, col))
    return pressed


def check_corners(fd):
    """Warn if a corner still carries a quantum keycode.

    The four corners ship as RGB controls. Pressing one changes the lighting in
    firmware, out from under the game, and no host-side code can prevent it --
    so say so plainly rather than letting it look like a bug.
    """
    bad = []
    for row, col in CORNERS:
        reply = via(fd, VIA_DYNAMIC_KEYMAP_GET_KEYCODE, 0, row, col)
        keycode = (reply[4] << 8) | reply[5]
        if keycode != KC_1:
            bad.append(((row, col), keycode))
    for (row, col), keycode in bad:
        print(f"warning: corner row {row} col {col} sends 0x{keycode:04x}, not KC_1 --"
              f" pressing it will change the lighting mid-game")
    if bad:
        print("         remap the corners in Keychron Launcher to avoid this\n")


def read_all_colours(fd):
    """The pad's current per-key colours, so they can be given back on exit."""
    colours = []
    for start in range(0, CELLS, MAX_LEDS_PER_CALL):
        count = min(MAX_LEDS_PER_CALL, CELLS - start)
        reply = rgb(fd, PER_KEY_RGB_GET_COLOR, start, count)
        for i in range(count):
            colours.append((reply[3 + i * 3], reply[4 + i * 3], reply[5 + i * 3]))
    return colours


def write_colours(fd, colours):
    """Push HSV triples, at most MAX_LEDS_PER_CALL per command."""
    for start in range(0, len(colours), MAX_LEDS_PER_CALL):
        chunk = colours[start:start + MAX_LEDS_PER_CALL]
        payload = []
        for hsv in chunk:
            payload.extend(hsv)
        rgb(fd, PER_KEY_RGB_SET_COLOR, start, len(chunk), *payload)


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

    The caller owns the handle and closes it; this function restores what it
    borrowed but does not close, so there is exactly one owner.
    """
    reported = rgb(fd, RGB_GET_LED_COUNT)[3]
    if reported != CELLS:
        raise SystemExit(f"this pad reports {reported} LEDs; this game needs {CELLS}")

    check_corners(fd)
    saved_colours = read_all_colours(fd)
    saved_effect = via_get_effect(fd)

    try:
        with quiet_terminal():
            # Per-key colours render only while the matrix runs the custom
            # PER_KEY_RGB effect. Discover it: QMK clamps an out-of-range mode
            # to the last registered effect, and Keychron registers
            # PER_KEY_RGB then MIXED_RGB last
            # (keyboards/keychron/common/rgb/rgb_matrix_kb.inc).
            via_set_effect(fd, RGB_MATRIX_MODE_MAX_SENTINEL)
            per_key_effect = via_get_effect(fd) - 1
            via_set_effect(fd, per_key_effect)
            rgb(fd, PER_KEY_RGB_SET_TYPE, PER_KEY_RGB_SOLID)

            board = new_board()
            render(fd, board)
            was_pressed = set()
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
    finally:
        write_colours(fd, saved_colours)
        via_set_effect(fd, saved_effect)
    return 0
