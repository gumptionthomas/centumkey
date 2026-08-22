"""Command-line access to the pad: read its layout, set colours, pick an effect.

Verbs, never raw command bytes -- a tool that accepts an arbitrary byte is one
typo away from the commands `protocol.py` forbids.
"""
import argparse
import os
import sys

from .hid import open_pad, rgb, transact, via_get_effect, via_set_effect
# the games themselves are imported lazily, in the verbs that hand them the
# pad -- but `life`'s defaults have to be on the parser before that happens
from .games.life import DENSITY, GENERATION_S
from .protocol import (
    BEYOND_MATRIX,
    CMD_GET_SUPPORT_FEATURE,
    FEATURE_KEYCHRON_RGB,
    MAX_LEDS_PER_CALL,
    NO_LED,
    PER_KEY_RGB_GET_TYPE,
    PER_KEY_RGB_SET_COLOR,
    PER_KEY_RGB_SET_TYPE,
    PER_KEY_RGB_SOLID,
    RGB_GET_LED_COUNT,
    REPORT_LEN,
    RGB_GET_LED_IDX,
    RGB_MATRIX_MODE_MAX_SENTINEL,
)

def cmd_features(fd, args):
    reply = transact(fd, bytes([CMD_GET_SUPPORT_FEATURE]))
    print(f"raw reply: {reply.hex()}")
    if reply[0] == 0xFF:
        print("firmware does not implement 0xA2 (get support feature)")
        return 1
    byte0, byte1 = reply[2], reply[3]
    print(f"feature bytes: 0x{byte0:02x} 0x{byte1:02x}")
    has_rgb = bool(byte0 & FEATURE_KEYCHRON_RGB)
    print(f"FEATURE_KEYCHRON_RGB (bit 7 of byte 0): {'SET' if has_rgb else 'CLEAR'}")
    return 0 if has_rgb else 1


def cmd_count(fd, args):
    reply = rgb(fd, RGB_GET_LED_COUNT)
    print(f"raw reply: {reply.hex()}")
    print(f"LED count: {reply[3]}")
    return 0


def cmd_map(fd, args):
    """Walk rows until the firmware rejects one or the LED count is reached.

    Each row request is padded with BEYOND_MATRIX (0xFE) rather than 0x00.
    Keychron's per_key_rgb_get_led_idx() writes exactly MATRIX_COLS bytes
    starting at reply offset 3 -- each either a real LED index or the 0xFF
    "no LED here" sentinel -- and leaves everything past that alone. A
    0xFE surviving in the reply therefore marks "past the matrix width",
    not a real column; without this, a 0x00-padded request comes back with
    trailing 0x00s that are indistinguishable from LED index 0.

    Their row bound check is also off by one (`row > MATRIX_ROWS`, not
    `>=`), so row MATRIX_ROWS is wrongly accepted and returns garbage
    before row MATRIX_ROWS + 1 is finally rejected. Stopping as soon as
    the LED count from 0x05 is reached avoids ever reading that row.
    """
    max_valid_cols = REPORT_LEN - 3  # reply[3 + c]; reply is REPORT_LEN bytes, indices 0..REPORT_LEN-1
    if not 0 < args.max_cols <= max_valid_cols:
        raise SystemExit(
            f"--max-cols must be 1-{max_valid_cols} (reply[3 + c] indexes a "
            f"{REPORT_LEN}-byte reply), got {args.max_cols}"
        )

    count_reply = rgb(fd, RGB_GET_LED_COUNT)
    target = count_reply[3]
    print(f"LED count (0x05): {target}")

    seen = set()
    matrix_cols = None
    for row in range(args.max_rows):
        try:
            reply = rgb(fd, RGB_GET_LED_IDX, row, 0xFF, 0xFF, 0xFF, pad=BEYOND_MATRIX)
        except SystemExit as exc:
            print(f"row {row}: rejected -- {exc}")
            print(f"\nrows with LEDs: {row}")
            break
        cols = []
        for c in range(args.max_cols):
            b = reply[3 + c]
            if b == BEYOND_MATRIX:
                break
            cols.append(b)
        if matrix_cols is None:
            matrix_cols = len(cols)
        real = [i for i in cols if i != NO_LED]
        seen.update(real)
        shown = " ".join("--" if i == NO_LED else f"{i:2d}" for i in cols)
        print(f"row {row:2d} ({len(cols)} cols): {shown}")
        if len(seen) >= target:
            print(f"\nreached LED count ({target}) after row {row}; stopping")
            break

    print(f"LEDs found in map: {len(seen)}")
    if matrix_cols is not None:
        print(f"matrix width discovered: {matrix_cols} columns")
    agree = len(seen) == target
    print(f"cross-check: {'AGREE' if agree else 'DISAGREE'} (count={target}, map={len(seen)})")
    return 0 if agree else 1


def cmd_type(fd, args):
    """Set the per-key RGB mode. RAM only.

    PER_KEY_RGB_SOLID (0) is the mode that displays static per-key colours;
    the other modes are animations that overwrite them.
    """
    if not 0 <= args.mode <= 255:
        raise SystemExit(f"mode must be 0-255, got {args.mode}")
    rgb(fd, PER_KEY_RGB_SET_TYPE, args.mode)
    reply = rgb(fd, PER_KEY_RGB_GET_TYPE)
    print(f"per-key RGB type now: {reply[3]}")
    return 0


def cmd_set(fd, args):
    """Set one LED's colour. RAM only -- see the module docstring.

    `led` is checked against the LED count the device itself reports, via
    the same RGB_GET_LED_COUNT read `count` and `map` use. Keychron's
    per_key_rgb_set_led_color() bounds-checks `count` (`if (count > 9)
    return false`) but never `start` -- per_key_led[] is sized
    RGB_MATRIX_LED_COUNT (100 on this pad), so an out-of-range `led` would
    write past the end of it into adjacent RGB state that RGB_SAVE, if
    ever sent, would persist. Indices past the LED count but still within
    the 100-entry array were previously accepted silently; indices past
    the array raised a raw ValueError instead of a clean SystemExit.

    The firmware accepts at most MAX_LEDS_PER_CALL LEDs per command; this
    verb sets exactly one, which is all it needs, and asserts that against
    the ceiling rather than assuming it.
    """
    led_count = rgb(fd, RGB_GET_LED_COUNT)[3]
    if not 0 <= args.led < led_count:
        raise SystemExit(
            f"led must be 0-{led_count - 1} (device reports {led_count} LEDs), got {args.led}"
        )
    for name, value in (("hue", args.h), ("sat", args.s), ("val", args.v)):
        if not 0 <= value <= 255:
            raise SystemExit(f"{name} must be 0-255, got {value}")
    count = 1
    if count > MAX_LEDS_PER_CALL:
        raise SystemExit(f"cmd_set can set at most {MAX_LEDS_PER_CALL} LEDs per call, got {count}")
    rgb(fd, PER_KEY_RGB_SET_COLOR, args.led, count, args.h, args.s, args.v)
    print(f"LED {args.led} set to h={args.h} s={args.s} v={args.v} (in RAM)")
    return 0



def cmd_effect(fd, args):
    """Get/set the RGB matrix's active effect via VIA's channel protocol.

    Keychron's per_key_rgb() is a registered RGB_MATRIX_EFFECT, not a mode
    of the 0xA8 group -- Task 2's `type`/`set` verbs write into an array
    that only renders while THIS effect is active. VIA's setter calls QMK's
    rgb_matrix_mode_noeeprom(), which declines to mark the shared RAM/EEPROM
    dirty flag but does not prevent a write -- unlike the 0xA8 colour write,
    this one is NOT confirmed RAM-only; see the module docstring.
    """
    if args.show:
        print(f"active RGB matrix effect: {via_get_effect(fd)}")
        return 0

    if args.per_key:
        via_set_effect(fd, RGB_MATRIX_MODE_MAX_SENTINEL)
        # The device reply is a bare number -- it carries no effect name.
        # "MIXED_RGB" below is an inference from rgb_matrix_kb.inc's
        # registration order (see RGB_MATRIX_MODE_MAX_SENTINEL's comment),
        # not something the hardware confirms on its own.
        mixed_rgb = via_get_effect(fd)
        print(f"set {RGB_MATRIX_MODE_MAX_SENTINEL} -> clamped read-back: {mixed_rgb} (presumed MIXED_RGB, last registered per rgb_matrix_kb.inc)")
        per_key = mixed_rgb - 1
        print(f"PER_KEY_RGB = {mixed_rgb} - 1 = {per_key}")
        via_set_effect(fd, per_key)
        confirmed = via_get_effect(fd)
        print(f"active RGB matrix effect now: {confirmed}")
        if confirmed != per_key:
            raise SystemExit(
                f"read-back {confirmed} != expected {per_key} -- stopping, not retrying"
            )
        return 0

    if args.mode is None:
        raise SystemExit("effect: give a mode, or pass --per-key / --show")
    via_set_effect(fd, args.mode)
    print(f"active RGB matrix effect now: {via_get_effect(fd)}")
    return 0


def build_parser():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="verb", required=True)

    sub.add_parser("features", help="what the firmware says it supports (read-only)")
    sub.add_parser("count", help="how many LEDs the firmware reports (read-only)")

    m = sub.add_parser("map", help="row/column to LED index map (read-only)")
    m.add_argument("--max-rows", type=int, default=16)
    m.add_argument("--max-cols", type=int, default=24)

    t = sub.add_parser("type", help="set per-key RGB mode (0 = solid); RAM only")
    t.add_argument(
        "mode", type=int, nargs="?", default=PER_KEY_RGB_SOLID,
        help=f"0-255; defaults to PER_KEY_RGB_SOLID ({PER_KEY_RGB_SOLID}) if omitted",
    )

    s = sub.add_parser("set", help="set one LED's HSV colour; RAM only")
    s.add_argument("led", type=int)
    s.add_argument("h", type=int)
    s.add_argument("s", type=int)
    s.add_argument("v", type=int)

    e = sub.add_parser("effect", help="get/set the active RGB matrix effect; persistence not confirmed RAM-only")
    e.add_argument(
        "mode", type=int, nargs="?", default=None,
        help="explicit effect number -- NOTE: 0 does not select effect 0; VIA "
        "treats 0 as rgb_matrix_disable_noeeprom() and turns the matrix off, "
        "so a later --per-key would then read back 0 and die computing -1",
    )
    e.add_argument("--show", action="store_true", help="read the active effect only")
    e.add_argument(
        "--per-key", dest="per_key", action="store_true",
        help="discover PER_KEY_RGB's index and switch to it",
    )

    sub.add_parser(
        "lights-out",
        help="play Lights Out on the pad's 10x10 grid; RAM only, restores on exit",
    )

    battleship = sub.add_parser(
        "battleship",
        help="play Battleship against the computer; RAM only, restores on exit",
    )
    battleship.add_argument(
        "--seed", type=int, default=None, metavar="N",
        help="fix the computer's fleet and aim, so a game can be replayed",
    )

    life = sub.add_parser(
        "life",
        help="Conway's Game of Life on the pad's 10x10 torus; RAM only, restores on exit",
    )
    life.add_argument(
        "--interval", type=float, default=GENERATION_S, metavar="SECONDS",
        help=f"seconds per generation while running (default {GENERATION_S})",
    )
    life.add_argument(
        "--density", type=float, default=DENSITY, metavar="FRACTION",
        help=f"live fraction of the `r` random fill, 0-1 (default {DENSITY})",
    )

    return p


def cmd_lights_out(fd, args):
    """Hand the open pad to the game. main() still owns and closes the handle."""
    from .games.lights_out import play

    return play(fd)


def cmd_battleship(fd, args):
    """Hand the open pad to the game. main() still owns and closes the handle."""
    from .games.battleship import play

    return play(fd, seed=args.seed)


def cmd_life(fd, args):
    """Hand the open pad to the game. main() still owns and closes the handle."""
    from .games.life import play

    return play(fd, interval=args.interval, density=args.density)


VERBS = {
    "features": cmd_features,
    "count": cmd_count,
    "map": cmd_map,
    "type": cmd_type,
    "set": cmd_set,
    "effect": cmd_effect,
    "lights-out": cmd_lights_out,
    "life": cmd_life,
    "battleship": cmd_battleship,
}


def main():
    args = build_parser().parse_args()
    fd = open_pad()
    try:
        return VERBS[args.verb](fd, args)
    finally:
        os.close(fd)


if __name__ == "__main__":
    sys.exit(main())