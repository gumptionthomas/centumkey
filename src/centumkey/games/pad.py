"""The pad as a games device: borrow it, draw on it, read it, give it back.

Everything here is true of any game on this pad, not of any one game. It was
factored out of Lights Out when a second game needed the same ritual verbatim.

WHAT A GAME BORROWS AND GIVES BACK. All 100 per-key colours and the active RGB
matrix effect. `borrowed_pad` reads both at startup and restores them in a
`finally`, so Ctrl-C and a crash both put the pad back as it was found.

WHAT IT NEVER DOES. It writes no EEPROM and does not touch the keymap. Key
positions are READ from the switch matrix, so it does not matter that every key
ships sending KC_1. The forbidden commands are stated once, in protocol.py.
"""
import contextlib
import os
import select
import sys
import termios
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

POLL_S = 0.01                # ~90/sec, matching the measured rate


@contextlib.contextmanager
def quiet_terminal():
    """Stop the pad's keypresses from typing into the terminal while playing.

    Every key on this pad sends KC_1, so a game session otherwise fills the
    scrollback with `1111111...`. Raw mode with echo off swallows them; the
    original settings are restored on every exit path, including Ctrl-C.

    Does nothing when stdin is not a tty (piped, or under a test runner), so
    games stay runnable in those contexts rather than raising.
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


def poll_key():
    """One keystroke from the HOST keyboard, or None. Never blocks.

    A game that needs controls beyond the grid has nowhere to put them: all
    100 keys are the board, and all 100 send the same keycode. So the host
    keyboard carries them.

    Which means the pad's own `1`s arrive here too, mixed in with the real
    typing. They are drained and discarded -- a bare `1` is pad noise, not a
    control -- and the drain matters as much as the filter, since a minute of
    drawing would otherwise queue hundreds of bytes.

    Reads the file descriptor rather than `sys.stdin`, because `select` sees
    only the kernel buffer and would miss anything Python had already read
    ahead into its own. Returns None when stdin is not a tty, so controls go
    unused rather than raising.

    cbreak leaves ISIG on, so Ctrl-C never reaches here; it still raises
    KeyboardInterrupt as usual.
    """
    if not sys.stdin.isatty():
        return None
    fd = sys.stdin.fileno()
    while select.select([fd], [], [], 0)[0]:
        char = os.read(fd, 1).decode("utf-8", "ignore")
        if char and char != "1":
            return char
    return None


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


@contextlib.contextmanager
def borrowed_pad(fd):
    """Hold the pad as a display for the duration, then hand it back intact.

    The caller owns the file descriptor and closes it; this borrows what the
    pad shows, not the handle itself, so there is exactly one owner.
    """
    # the raw bytes go in the message because they are the whole diagnosis: a
    # count this refuses is either the pad's real answer or somebody else's
    reply = rgb(fd, RGB_GET_LED_COUNT)
    if reply[3] != CELLS:
        raise SystemExit(f"this pad reports {reply[3]} LEDs; this game needs {CELLS}\n"
                         f"  reply: {reply.hex()}")

    check_corners(fd)
    saved_colours = read_all_colours(fd)
    saved_effect = via_get_effect(fd)
    inherited = False

    try:
        with quiet_terminal():
            # Per-key colours render only while the matrix runs the custom
            # PER_KEY_RGB effect. Discover it: QMK clamps an out-of-range mode
            # to the last registered effect, and Keychron registers
            # PER_KEY_RGB then MIXED_RGB last
            # (keyboards/keychron/common/rgb/rgb_matrix_kb.inc).
            via_set_effect(fd, RGB_MATRIX_MODE_MAX_SENTINEL)
            per_key_effect = via_get_effect(fd) - 1
            # Finding the pad already in per-key mode means an earlier run did
            # not get to restore. Putting it back is then faithful and useless:
            # the pad is left on a static board, looking broken. We cannot know
            # what the effect was before that run, so say so rather than guess.
            inherited = saved_effect == per_key_effect
            via_set_effect(fd, per_key_effect)
            rgb(fd, PER_KEY_RGB_SET_TYPE, PER_KEY_RGB_SOLID)
            yield
    finally:
        write_colours(fd, saved_colours)
        via_set_effect(fd, saved_effect)
        if inherited:
            print(f"note: the pad was already on effect {saved_effect}, the per-key one,"
                  " so it has\n      been left there -- an earlier run exited without"
                  " restoring.\n      `centumkey effect 1` puts an animated one back.")
