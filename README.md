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

$ centumkey battleship
Battleship -- place five ships, then trade shots with the computer.
```

## Why it exists

The pad ships as a hundred blank keys that all send `1`, with no way to tell
them apart and no host control over the lighting. Both turn out to be solvable
without flashing custom firmware:

- **Colours** are set over Keychron's raw-HID protocol on the vendor interface.
- **Key positions** are read from the switch matrix, so the keymap never has to
  be modified — which matters, because all 100 keys send the same keycode.

## Install

Linux, Python 3.11+, and a Keychron C100 8K. Every identifier below is that
pad's (`3434:042c`); another keyboard will not match.

**1. Give yourself access to the pad.**

Nothing else works first, including Keychron's own tooling. The pad's HID nodes
come up `root:root` `0600` and Chrome runs as you, so Launcher cannot reach the
pad either until this is done — on this machine the only `hidraw` rule that
systemd's `uaccess` applies is for AV production controllers, and a keyboard is
not one. macOS and Windows need none of this; Linux does.

```bash
sudo tee /etc/udev/rules.d/99-keychron-hidraw.rules > /dev/null <<'EOF'
# Keychron C100 8K -- grant plugdev the VENDOR HID interface (01) only.
SUBSYSTEM=="hidraw", ATTRS{modalias}=="usb:v3434p042C*in01", MODE="0660", GROUP="plugdev"
EOF

sudo tee /etc/udev/rules.d/99-keychron-dfu.rules > /dev/null <<'EOF'
# The same pad in BOOTLOADER mode, where it is a different device entirely.
SUBSYSTEM=="usb", ATTR{idVendor}=="2e3c", ATTR{idProduct}=="df11", MODE="0660", GROUP="plugdev"
EOF

sudo groupadd -f plugdev          # some distributions do not ship it
sudo usermod -aG plugdev "$USER"
sudo udevadm control --reload-rules
```

Then **log out and back in**, so your session picks up the new group, and
**unplug and replug the pad**. udev applies rules when a device appears; it does
not revisit one already connected. Skipping either is the usual reason a correct
rule appears to do nothing.

*Why the first rule is written that way.* The pad exposes three HID interfaces:
`00` is the keyboard, `01` is the QMK/VIA vendor interface, `02` is the mouse.
Only `01` carries lighting commands, so only `01` is granted. **Do not use the
broad rule QMK's documentation suggests** — `KERNEL=="hidraw*",
ATTRS{idVendor}=="3434"` also hands over interface `00`, *the keystroke stream*,
to every process running as plugdev. That is a keylogging surface granted for no
benefit. Only interface `01`'s modalias ends `in01`, so the match above is
exactly as narrow as it should be. The obvious way to write that narrowing —
`KERNELS=="*:1.1"` together with `ATTRS{idVendor}` — matches nothing at all, and
silently: `man 7 udev` requires every parent-matching key in one rule to match
*the same* parent, and those two match different ones, the USB interface and the
USB device above it.

*Why the second rule exists.* In bootloader mode the pad enumerates as
`2e3c:df11` — Artery, *not* the `0483` STMicro id Keychron's own dialog tells you
to look for — so nothing matching its normal identity applies and the node comes
up `root:root`. Chrome can then list the device but not claim it, and Launcher
sits on a progress bar with no write ever having started. That is
indistinguishable from a bricked board; the only thing separating them is
`ls -l` on the device node. The chip keeps its bootloader in protected ROM, so an
interrupted flash is recoverable rather than fatal. You need this only if you
flash firmware, which the next step may ask you to.

**2. Prepare the pad in Keychron Launcher.**

Two things happen in [Launcher](https://launcher.keychron.com), in a
Chromium-based browser — it uses WebHID, which Firefox and Safari do not
implement. Neither involves this program, and both come before it.

*Update the firmware if it is older than v1.0.1.* Launcher shows the installed
version and offers the update. There is no way to check from the host — the pad
answers VIA's firmware-version query with zeros — so Launcher is the only place
the version is visible. v1.0.1 is the release that made the corner keys
remappable, so on anything older the rest of this step is impossible.

*Remap the four corner keys to `1` on layer 0.* They ship as RGB controls —
`0x7822` on the top two, `0x7821` on the bottom two — and change the lighting *in
firmware* when pressed, out from under whatever the host is drawing. No
host-side code can prevent it, which is why this is a setup step rather than
something centumkey works around. With **layer 0** selected, click each corner
and assign `1`. All 100 keys then send the same keycode, which is exactly what
this program expects: it tells keys apart by reading their position from the
switch matrix, never by the character they send.

**3. Install the program.**

```bash
uv tool install git+https://github.com/gumptionthomas/centumkey
```

Or clone it and `uv tool install .` from the checkout. `pipx install .` works the
same way. There are no dependencies.

**4. Check it.**

```
$ centumkey count
raw reply: a805006400000000000000000000000000000000000000000000000000000000
LED count: 100
```

`no 0xFF60 vendor interface found` means the pad is not connected. `permission
denied on /dev/hidrawN` means step 1 is incomplete — `ls -l /dev/hidrawN` should
show `crw-rw---- root plugdev`, and `id` should list you in plugdev.

Starting a game and quitting straight out of it confirms the corner remap. It
names any corner that still carries an RGB control, and says nothing when all
four are free:

```
$ centumkey life          # press q to quit
warning: corner row 0 col 0 sends 0x7822, not KC_1 -- pressing it will change the lighting mid-game
         remap the corners in Keychron Launcher to avoid this
```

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
    cli.py               features · count · map · type · set · effect
                         lights-out · life · battleship
    games/pad.py         borrow the pad as a display, read the keys, give it back
    games/lights_out.py  the board is the keypad
    games/life.py        the board is the keypad, and it keeps moving
    games/battleship.py  one board, two oceans, and only one of them at a time
```
