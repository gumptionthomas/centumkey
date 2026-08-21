# centumkey

Drive a **Keychron C100 8K** macro pad from Linux: 100 keys and 100 LEDs, used
at the same time. The pad becomes a 10×10 display you can press.

```
$ centumkey map
row  0:  0  1  2  3  4  5  6  7  8  9
row  1: 10 11 12 13 14 15 16 17 18 19
...
cross-check: AGREE (count=100, map=100)

$ centumkey lights-out
Lights Out -- press a key to toggle it and its neighbours.

$ centumkey life
Game of Life -- press keys to draw a pattern, then run it.
```

## Why it exists

The pad ships as a hundred blank keys that all send `1`, with no way to tell
them apart and no host control over the lighting. Both turn out to be solvable
without flashing custom firmware:

- **Colours** are set over Keychron's raw-HID protocol on the vendor interface.
- **Key positions** are read from the switch matrix, so the keymap never has to
  be modified — which matters, because all 100 keys send the same keycode.

## Install

```bash
uv tool install ~/Development/centumkey
```

Needs a udev rule granting access to the pad's vendor HID interface. On this
machine that lives in `~/dotfiles/install/etc/udev/rules.d/`.

## The one rule

**`RGB_SAVE` is the only command that writes the pad's EEPROM, and it does not
exist in this codebase** — not as a constant, not commented out. Setting a
colour writes RAM, so a game can drive the LEDs indefinitely at no cost.
Sending the one command that would change that should require writing new code.

The same applies to wireless DFU, factory test, and the VIA commands that reset
the EEPROM, jump to the bootloader, or write the keymap. See `protocol.py`.

## Layout

```
src/centumkey/
    protocol.py          the command vocabulary, and what must never be sent
    hid.py               node discovery and framing
    cli.py               features · count · map · type · set · effect · lights-out · life
    games/pad.py         borrow the pad as a display, read the keys, give it back
    games/lights_out.py  the board is the keypad
    games/life.py        the board is the keypad, and it keeps moving
```
