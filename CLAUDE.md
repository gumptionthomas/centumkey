# centumkey

Drives a **Keychron C100 8K** macro pad: 100 keys and 100 LEDs in a 10x10 grid,
used at the same time. The pad is both the display and the controller.

## The one rule

**`RGB_SAVE` is the only command that writes the pad's EEPROM, and it does not
exist in this codebase** — not as a constant, not commented out. Sending it
should require writing new code, because the games drive the LEDs continuously
and EEPROM endurance is finite (~100k writes).

The same applies to `0xAA` wireless DFU, `0xAB` factory test, and VIA's
`id_custom_save` (`0x09`), `id_eeprom_reset` (`0x0A`) and `id_bootloader_jump`
(`0x0B`). All of them are named in `protocol.py` and appear nowhere else.

**This project never writes the keymap.** `id_dynamic_keymap_set_keycode`
(`0x05`) and `id_dynamic_keymap_reset` (`0x06`) are absent. Reading layer 0
with `0x04` is expected.

## Facts measured on the hardware, not assumed

**The frame** is `[0xA8, subcommand, payload…]` in a 32-byte report on the
`0xFF60` vendor interface. Replies echo bytes 0-1, byte 2 is status (0 = ok),
payload from byte 3. An unknown command comes back with `0xFF` in byte 0.

**100 LEDs, `index = row*10 + col`.** Verified two independent ways that
agreed: `RGB_GET_LED_COUNT` and the row/column map from `RGB_GET_LED_IDX`.

**Colours are HSV, at most 9 LEDs per command** (`if (count > 9) return
false`), so a full redraw costs 12 reports.

**The per-key VALUE is ignored.** Every per-key mode does `hsv.v =
rgb_matrix_config.hsv.v`, discarding the per-key brightness for the global
one — two modes carry a commented-out `hsv.v = per_key_led[i].v;`, so this is
deliberate. **A key cannot be turned off individually.** Distinguish cells by
hue and saturation. `(0, 0, 0)` renders as *white*, not dark.

**`SET_COLOR` writes RAM; `RGB_SAVE` writes EEPROM.** Read from Keychron's
`per_key_rgb.c`, then confirmed by power cycle: a colour set to `h=85` read
back `h=0` afterwards.

**Per-key colours only render while the active effect is the custom
`PER_KEY_RGB`** — selected through *VIA's* channel protocol, not the `0xA8`
group. Otherwise `set` lands correctly in an array nothing reads and the pad
looks broken. The index is **discovered, not hardcoded**: QMK clamps an
out-of-range mode to the last registered effect, and Keychron registers
`PER_KEY_RGB` then `MIXED_RGB` last.

**`noeeprom` does not mean "never persists".** QMK's `eeconfig_flag(v)` does
`dirty |= v` — passing `false` declines to *mark* the config dirty rather than
preventing a write, and `rgb_matrix_config` has one shared dirty flag that a
periodic task flushes. So an effect change can persist as a side effect of
anything else marking it dirty, including the pad's own RGB keys.

**Key positions are readable without touching the keymap.** VIA's
`id_get_keyboard_value` + `id_switch_matrix_state` returns the debounced switch
matrix, because Keychron compiles with `VIA_INSECURE`. This matters because all
100 keys ship sending `KC_1` — reading *characters* cannot tell them apart, and
reading *positions* can. Measured ~92 polls/sec (~11ms); one sample caught a
~100ms tap in only 10 polls, so a faster tap can fall between polls. The
firmware debounces, so a plain diff of successive polls is enough.

**The four corners ship as RGB controls** (`0x7822` top, `0x7821` bottom) and
change the lighting in firmware when pressed. Remapping them to `KC_1` in
Keychron Launcher frees the full grid; firmware `v1.0.1` added support for
exactly that.

## Apparatus warnings

**GitHub code search returns 0 matches for every query against
`Keychron/qmk_firmware`** — including terms that certainly occur — because it
is a *fork*, and forks are excluded from code search. Use the contents API.
Four such readings were nearly recorded as findings.

**A reply that does not echo the command is not yours.** Every reply this pad
sends echoes the request -- bytes 0-1 for the `0xA8` frame, byte 0 for the VIA
channel -- and `hid.py` now refuses one that does not. It did not always, and
the cost was a run of `life` that stopped with "this pad reports 1 LEDs" while
the identical call answered 100 a minute later. A stray report passed both
checks that existed: byte 0 was not the `0xFF` sentinel, and byte 2 was `0`,
which reads as success. The likeliest source is another client, because the
kernel delivers a device's input reports to EVERY open handle, not only the one
that asked -- Launcher in a Chrome tab is enough. That was never confirmed: it
happened once and has not recurred. What is confirmed is that the check now
names it instead of inventing an answer.

**Flashing needs a udev rule.** In bootloader mode the pad is a different USB
device (`2e3c:df11`, Artery — not the `0483` STM32 the vendor dialog names), so
the normal rule does not match and Chrome can list it but not write to it.
Launcher then shows a progress bar with nothing behind it, indistinguishable
from a bricked board. The only evidence that separates them is `ls -l` on the
device node. Rule lives in `~/dotfiles/install/etc/udev/rules.d/`.

## Layout

```
src/centumkey/
    protocol.py          command vocabulary, and what must never be sent
    hid.py               node discovery, framing
    cli.py               features · count · map · type · set · effect · lights-out · life
    games/pad.py         borrow/restore, switch matrix, quiet terminal, host keys
    games/lights_out.py  the board is the keypad
    games/life.py        10x10 torus; draw a pattern, then run it
tests/                   board logic; runs with no hardware attached
```

`pytest` works from the project root. Hardware verbs need the pad connected.
