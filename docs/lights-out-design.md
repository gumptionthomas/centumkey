# Lights Out on the C100 — the board is the keypad

**Date:** 2026-08-20
**Status:** designed, not yet implemented

> **Outcome, 2026-08-21.** Built and played. The design held on every point
> that mattered — the 10x10 board, key positions read from the switch matrix
> so the keymap is never touched, borrow-and-restore of all 100 colours and
> the active effect, and generation by random legal moves so a board is always
> solvable.
>
> **Three things it got wrong, all found by playing it rather than by review.**
>
> **The per-key VALUE is ignored by the firmware.** Every per-key mode does
> `hsv.v = rgb_matrix_config.hsv.v`, discarding it for the global brightness —
> two modes even carry a commented-out `hsv.v = per_key_led[i].v;`, so it was
> considered and deliberately disabled. A key therefore **cannot be turned off
> individually**. The spec's `DARK = (0, 0, 0)` rendered as *white*: hue 0,
> saturation 0, at full brightness. Cells now differ by hue — amber and blue.
>
> **The pad typed into the terminal.** All 100 keys send `KC_1`, so a session
> filled the scrollback with `1111111…`. The game now holds stdin in cbreak
> mode with echo off while playing, restoring on every exit path.
>
> **It lives in `~/Development/centumkey`, not in dotfiles.** This spec was
> written assuming `.local/bin` and a module reachable through a stow symlink;
> that whole question evaporated once it became a real Python package. A
> dotfiles repo is for configuration, and `gumptactoe` and `flic` had already
> settled where a game belongs. Path references below are historical — read
> them as `src/centumkey/`.

## Context

`.local/bin/keychron-rgb` made the pad's 100 LEDs addressable, in RAM, without
touching EEPROM. This spends that capability on the thing the hardware is
uniquely good at: a game where **the display and the controller are the same
physical object**. You press the light you want to change.

Lights Out is the right first game for this pad. The rules are one sentence,
the classic board is 5x5 or 8x8 and this one is 10x10, and it needs no
animation — only a redraw when the
board changes.

## What was measured first

All on the running machine, 2026-08-20.

**1. Key positions are readable over the vendor interface, with no keymap
change and no new permissions.** VIA's `id_get_keyboard_value` (`0x02`) with
`id_switch_matrix_state` (`0x03`) returns the debounced switch matrix. Keychron
compiles it in unconditionally: upstream guards it with `#if
defined(VIA_INSECURE)`, and `keyboards/keychron/common/keychron_common.mk`
contains `OPT_DEFS += … -DVIA_INSECURE`.

Measured live over a 25-second sample, pressing keys by hand:

```
polls: 2307 in 25s  (92/sec)
   row 2 col 6  -> LED 26   (seen in 170 polls)
   row 3 col 3  -> LED 33   (seen in 168 polls)
   row 4 col 4  -> LED 44   (seen in  10 polls)
   row 5 col 4  -> LED 54   (seen in 272 polls)
   row 7 col 4  -> LED 74   (seen in 215 polls)
```

Three things follow. **Input and output share one coordinate system** — the
same `row*10 + col` that addresses the LEDs. **~92 polls/sec**, about 11ms,
which is well inside the threshold where a button feels immediate. And the
`LED 44` row is the useful outlier: 10 polls where others saw 150-270, i.e. a
quick tap of roughly 100ms, still caught. A faster tap could still fall between
polls; the game detects a press by diffing successive polls rather than
assuming it will see every state.

**2. The matrix is already debounced by the firmware.** `matrix_get_row()`
returns `matrix[]`, and `quantum/matrix_common.c` applies `debounce(raw_matrix,
matrix, changed)` before that array is updated. So the game needs no debounce
of its own. (An earlier draft of this reasoning claimed the opposite; it was
wrong, and reading the source is what settled it.)

**3. Four keys are reserved by the firmware, and they are exactly the
corners.** Reading layer 0 of the dynamic keymap over VIA
(`id_dynamic_keymap_get_keycode`, `0x04`) gives:

```
7822 .... .... .... .... .... .... .... .... 7822
.... (eight rows of KC_1) ....
7821 .... .... .... .... .... .... .... .... 7821
```

`0x001e` is `KC_1`; every other key sends it, which is why pressing three
different keys produced `111`. The corners carry QMK quantum keycodes and
change the lighting when pressed — observed directly: pressing the top-left key
changed the RGB effect. That matches Keychron's own "96 blank keys" framing.

**4. The pad has four keymap layers**
(`id_dynamic_keymap_get_layer_count` → 4). Not used by this design; recorded
because it is the obvious alternative if positions ever stop being readable.

## Decisions

### The board is the full 10x10, after the user remaps the corners

One hundred cells. The whole surface is live; no part of the pad is a dead
frame.

This depends on one thing the user does by hand: **remapping the four corner
keys in Keychron Launcher** so they send an ordinary keycode instead of the RGB
controls (`0x7822` top, `0x7821` bottom). Four keys, in the vendor's own tool.

The alternative designs were an 8x8 inner board, which excludes the corners and
needs no change but leaves a third of the pad dark, and a 96-cell board with
inert corners, which makes Lights Out's neighbour rule irregular at four places
and still lets a stray corner press disrupt the lighting. The full grid is the
better use of a 10x10 device.

What the user gives up is the pad's only *offline* RGB control. That is a
smaller loss than it appears: `keychron-rgb effect` now does the same job from
the host, so the corner keys are largely redundant for this machine.

**The remap writes the keymap to EEPROM** — a handful of writes against ~100k
endurance, done deliberately through the vendor's own tool, and reversible
there. Worth stating because this line of work has been careful about *the
tooling* never writing EEPROM unasked; a user configuring their own keyboard is
a different act.

### The game checks the remap at startup, and says so

The game reads layer 0 over VIA (`id_dynamic_keymap_get_keycode`, `0x04`) and
checks the four corners. If any still carries a quantum keycode, it warns that
pressing that corner will change the lighting mid-game — and continues anyway,
since the game is still playable and refusing would be worse than telling the
truth. This costs four reads at startup and turns a confusing visual glitch into
a sentence the user has already read.

### The keymap is not modified

The pad's keys all send `KC_1` today. That would be fatal for a design reading
*characters*, and is irrelevant here because the game reads *positions*.
Nothing is written to the dynamic keymap, so layer 0 stays exactly as the user
finds it, and no EEPROM write happens for input.

This is the second design where reading turned out to beat writing, and it is
worth stating plainly: the alternative — assigning 96 distinct keycodes through
Keychron Launcher or `id_dynamic_keymap_set_keycode` — would have been a
persistent change to the user's hardware in service of a game.

### `RGB_SAVE` remains absent, and now it matters more

The game writes colours continuously. `PER_KEY_RGB_SET_COLOR` is RAM-only —
established and behaviourally confirmed by the previous branch — so an
arbitrarily long session costs the EEPROM nothing. The single command that
would change that, `RGB_SAVE`, does not exist in the shared transport and must
not be added.

### Shared transport, so the safety rules live in one place

The game needs the same node discovery, framing and forbidden-command
discipline `keychron-rgb` already has. Duplicating that would put the safety
constants in two files that can drift apart independently — unacceptable for
the one property this whole line of work rests on.

So the transport moves to `.local/bin/keychron_hid.py`, imported by both
`keychron-rgb` and `lights-out`. Both are stowed into `~/.local/bin`, and
Python places the running script's directory on `sys.path`, so a plain `import
keychron_hid` should resolve. **That is an assumption about symlinked scripts
and is verified in the plan rather than trusted here.**

This is deliberate churn on a file that was reviewed heavily and merged hours
ago. The alternative — importing a hyphenated executable through `importlib` —
avoids the churn but adds magic to a safety-critical path.

### Restore what we borrow

The game overwrites all 100 per-key colours and changes the active effect. On
start it reads and saves both; on exit it puts them back, in a `finally` so
that Ctrl-C and a crash both restore. Reading 100 colours costs 12 reports and
happens once.

This matters because of a finding from the previous branch: an effect change is
**not** reliably RAM-only. QMK's `eeconfig_flag(v)` does `dirty |= v`, so
`noeeprom` declines to mark the config dirty rather than preventing a write,
and `rgb_matrix_config` has one shared dirty flag that a periodic task flushes.
Leaving the pad on the game's effect could therefore persist it. Restoring is
the honest thing to do regardless.

### Redraw only on change

The board changes only when a key is pressed. Rendering 100 LEDs costs 12
reports; doing that at poll rate would be ~1100 reports/sec for a static
picture. The game renders once at start and then only when the board differs.

### A solvable board, by construction

Lights Out puzzles are not all solvable. The game generates one by starting
from the solved state and applying a number of random legal moves, which
guarantees a solution exists without needing to test for it.

## The game

Press a cell: it and its orthogonal neighbours toggle. Clear every light to
win. Neighbours are clipped at the grid edge — no wrapping.

Lit cells are drawn in one hue and unlit ones dark. On a win, the board plays a
brief flourish and a new puzzle begins.

Every key is a board cell, so no key is free for "new game". On a win the game
plays a brief flourish and deals a fresh puzzle automatically. Ctrl-C in the
terminal quits and restores.

A board is never truly stuck: puzzles are generated by applying random legal
moves to a solved board, so a solution always exists even when it is not
obvious.

## Scope of changes

| File | Change |
|---|---|
| `.local/bin/keychron_hid.py` | new — node discovery, framing, forbidden-command discipline, shared |
| `.local/bin/keychron-rgb` | imports the shared module instead of defining the transport |
| `.local/bin/lights-out` | new — the game |
| `CLAUDE.md` | tracked-files rows; one bullet on reading key positions without a keymap change |

No tally moves: the game carries no Catppuccin hexes and themes nothing.

## Verification

1. **`keychron-rgb` still behaves identically after the refactor.** `features`,
   `count`, `map` and `effect --show` produce the same output as before. This is
   the regression risk the shared module introduces, and it is checked first.
2. **The documented call-site safety checker still passes** on both scripts and
   the shared module, and still fails on an injected inline `rgb(fd, 0x02)`.
   That checker exists and is adversarially verified; it must cover the new
   files too.
3. **A plain `import keychron_hid` works from a stowed symlink**, run as
   `lights-out` by bare name from a directory that is not the repo. If it does
   not, the design's import assumption is wrong and the plan says so rather
   than papering over it with `sys.path` manipulation.
4. **A press lights the right cell.** The user presses a known key and confirms
   that cell and its neighbours toggled — physical, and only the user can see it.
5. **Restore works.** After Ctrl-C, the effect and all 100 colours match what
   they were before the game started, checked by reading them back rather than
   by looking.
6. `python3 -m py_compile` on all three files.

## Out of scope

- **Any use of `RGB_SAVE`.** Permanent.
- **Modifying the keymap**, on any layer.
- **Other games.** Life, Snake and a status dashboard all become easy once this
  exists; each gets its own design.
- **Running without a terminal.** The game is launched by hand and quits with
  Ctrl-C; no Sway binding, no daemon.
- **Re-asserting the effect if a corner is still an RGB control.** The game
  warns at startup and otherwise leaves the firmware alone. Defending properly
  would mean re-asserting effect *and* brightness continuously, racing firmware
  the host cannot observe — for no gain over spending four keys in Launcher.
- **Performing the remap for the user.** `id_dynamic_keymap_set_keycode` exists
  and would work, but the tooling does not write the user's keymap. Launcher is
  the right instrument for that.
