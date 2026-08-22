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

**The per-key VALUE is ignored — measured on this pad, not just read in the
source.** The mode this project uses, `per_key_rgb_solid`, takes hue and
saturation from `per_key_led[i]` and then overwrites the value outright with
`hsv.v = rgb_matrix_config.hsv.v`. The other per-key modes compute a value of
their own — breathing, fade, reactive splash — and every one derives it from the
global brightness, never from `per_key_led[i].v`.

**It is a policy, not a limit.** Those built-in effects vary brightness per key
on every frame, so the panel and the driver can plainly do it; the firmware just
declines to let the HOST set what its own effects set freely. Two of the modes
carry the enabling code commented out, and its shape shows the intent was
careful rather than absent:

```c
// if (per_key_led[i].v < hsv.v)
//     hsv.v = per_key_led[i].v;
```

That is a clamp DOWNWARD — a host value could only darken a key relative to the
global brightness, never exceed it — which keeps the pad's own brightness keys
working as the master control. The likeliest reason it is disabled is the
failure it would otherwise allow: a key dimmed to nothing that the brightness
keys cannot recover, on a board that then looks broken. `per_key_rgb_solid`, the
mode we use, does not even carry the commented-out form; enabling it there would
mean editing the assignment, not uncommenting a line.

That source is the shared Keychron tree rather than this pad's build, so it was
tested directly: a value
ladder from 0 to 255 across the ten rows renders FLAT — at `s=255`, again at
`s=0` where brightness would show most, and again as alternating rows of
`v=255` and `v=0`, which are indistinguishable.

That also excludes a CLAMP, which the observation this note used to rest on
never did. `(0, 0, 0)` coming up white is equally consistent with v being
replaced and with low values being floored to a minimum, and a floor would have
left the top of the ladder visibly graded. It is not.

**The array stores v faithfully** — the ladder reads back exactly as written —
so the discard happens at render, not at write. That is why nothing was ever
noticed: every write this codebase makes uses `v=255`.

**A key cannot be turned off individually.** Distinguish cells by hue and
saturation. `(0, 0, 0)` renders as *white*, not dark.

**Saturation carries a second signal, and it is legible across a desk.** Life
uses it for the one thing brightness would have been for: dead cells are the
same blue at `s=255` while the clock runs and `s=110` while you draw, so the
board says which mode it is in. Confirmed by playing it — the pale blue is
obvious at a glance, without looking at the terminal. That is a full state's
worth of information the ignored VALUE would otherwise have cost.

**But it only works with ONE hue under it.** Battleship tried the same trick
with four -- water, miss, hit, ship -- and at `s=110` they are not tellable
apart: the misses scattered in a player's own ocean could not be found. Moving
the miss hue right across the wheel, `h=128` to `h=210`, was "not much better",
so this is saturation crushing hue in general and not one bad pairing. Raising
the wash to `s=160` made the hues legible and the board then "looked like their
ocean" -- the identity signal spent to buy the separation. Measured on the pad,
three palettes, same layout.

So saturation carries a second signal only where hue carries at most one. Life
fits; a four-state board does not. The channel is not free.

Battleship's answer was to put the whole signal on the WATER: saturated blue is
your ocean, washed blue is theirs, and every other state is the same fully
saturated colour on both boards. One hue under the wash, which is the case that
works. Confirmed on the pad at `s=130` against `s=255`.

**`SET_COLOR` writes RAM; `RGB_SAVE` writes EEPROM.** Read from Keychron's
`per_key_rgb.c`, then confirmed by power cycle: a colour set to `h=85` read
back `h=0` afterwards.

**Per-key colours only render while the active effect is the custom
`PER_KEY_RGB`** — selected through *VIA's* channel protocol, not the `0xA8`
group. Otherwise `set` lands correctly in an array nothing reads and the pad
looks broken. The index is **discovered, not hardcoded**: QMK clamps an
out-of-range mode to the last registered effect, and Keychron registers
`PER_KEY_RGB` then `MIXED_RGB` last.

**The LAST effect draws crosses over the per-key colours, and discovery lands on
it.** On this pad the clamp gives 24 and `PER_KEY_RGB` is 23. Effect 24 renders
the per-key array *and* stamps five-cell plus shapes near the corners — red at
the top, blue at the bottom — while 23 with identical colours is clean. Measured
by setting each one directly, so the sentinel is not the culprit; landing on 24
is. The discovery dance is on 24 for about 20ms every startup, which is a blink,
not a state: leaving 24 clears them.

That matters because the array is NO evidence here. A uniform fill reads back
100/100 correct while the panel shows crosses, because the effect draws over
what we store. Four rounds went into testing our own rendering before the cheap
control -- unplug the pad, look at it with nothing running -- said the crosses
were not there at all.

**A run that exits without restoring poisons every run after it.** The effect
left behind is the per-key one, so the next game saves THAT as the effect to
restore and faithfully puts it back, and the pad sits in a static per-key board
looking dead. `borrowed_pad` says so on exit when it notices it inherited the
effect it was about to select. None of this is EEPROM: a replug came back on
effect 1, so the stuck value only ever lived in RAM.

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
channel, measured across five commands on both framings -- and `hid.py` refuses
one that does not.

It did not always. `life` once stopped with "this pad reports 1 LEDs" and then
ran fine a minute later, because a stray report passed the only two checks
there were: byte 0 was not the `0xFF` sentinel, and byte 2 was `0`, which reads
as success. Byte 3 became the LED count. Several reports carry `01` there --
`id_custom_get_value` answering with the effect index, or a switch matrix reply
with row 0 column 8 held down.

**How that report reached the read is still unknown**, and the negative results
are worth as much as the positive one, because they are what stops the next
person repeating the experiments:

- It is not the refactor. The check is byte-identical to the one that shipped
  with Lights Out, so `lights-out` would have failed the same way.
- It is not the pad while awake: 100 LEDs from five fresh handles, and a
  100-command `map` run that still cross-checks AGREE.
- Nothing was queued in the kernel buffer before the first command, tested by
  opening the interface and draining it without sending anything -- while
  awake, after a replug, and after a lid-close that took the pad dark.
- Another client is the obvious suspect, since the kernel delivers a device's
  input reports to EVERY open handle and not only the one that asked. But
  Launcher was not open, and nothing on the machine held a hidraw handle.

The one condition never reproduced is the one that failed: an OVERNIGHT
suspend, first command on waking. A few seconds of dark is evidently not the
same thing. `open_pad` deliberately does NOT drain on open -- draining would be
a fix for a mechanism nobody has demonstrated, and would permanently hide the
evidence if this happens again.

**The C100's source is not published, but the 8K family is.**
`Keychron/qmk_firmware` branch `2025q3` carries `c1_pro_8k`, `c2_pro_8k`,
`c3_pro_8k`, `v1_8k`, `v3_8k` and `v6_8k`, and its
`keyboards/keychron/common/rgb/per_key_rgb.c` is where the value handling above
was read. No branch carries a `c100` — checked across `master`, `playground`,
`wireless_playground`, `wired_wb`, `2025q3` and `hall_effect_playground` — so
that is the branch to watch. Read it through the contents API, for the reason
in the warning above.

**Flashing needs a udev rule.** In bootloader mode the pad is a different USB
device (`2e3c:df11`, Artery — not the `0483` STM32 the vendor dialog names), so
the normal rule does not match and Chrome can list it but not write to it.
Launcher then shows a progress bar with nothing behind it, indistinguishable
from a bricked board. The only evidence that separates them is `ls -l` on the
device node. Both rules live in `~/dotfiles/install/etc/udev/rules.d/` on this
machine; the README carries both in full, for anyone else, as install steps.

## Layout

```
src/centumkey/
    protocol.py          command vocabulary, and what must never be sent
    hid.py               node discovery, framing
    cli.py               features · count · map · type · set · effect
                         lights-out · life · battleship
    games/pad.py         borrow/restore, switch matrix, quiet terminal, host keys
    games/lights_out.py  the board is the keypad
    games/life.py        10x10 torus; draw a pattern, then run it
    games/battleship.py  10x10, no wrap; two oceans, flipped with space
tests/                   board logic; runs with no hardware attached
```

`pytest` works from the project root. Hardware verbs need the pad connected.
