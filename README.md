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

Linux, Python 3.11+, and a Keychron C100 8K. Every identifier below is that
pad's (`3434:042c`); another keyboard will not match.

### First, prepare the pad

Both of these happen in [Keychron Launcher](https://launcher.keychron.com), in a
Chromium-based browser — it uses WebHID, which Firefox and Safari do not
implement. Neither involves this program, and both come first for a reason: on
older firmware the second is impossible, and until it is done four of the
hundred keys fight whatever the host draws.

**1. Update the firmware, if it is older than v1.0.1.**

Connect the pad in Launcher; it shows the installed version and offers the
update. There is no way to check from the host — the pad answers VIA's
firmware-version query with zeros — so Launcher is the only place the version is
visible. v1.0.1 is the release that made the four corner keys remappable.

**On Linux, flashing needs a udev rule**, because in bootloader mode the pad is
not the same USB device:

```bash
sudo tee /etc/udev/rules.d/99-keychron-dfu.rules > /dev/null <<'EOF'
# Keychron C100 8K in BOOTLOADER mode -- a different device entirely.
SUBSYSTEM=="usb", ATTR{idVendor}=="2e3c", ATTR{idProduct}=="df11", MODE="0660", GROUP="plugdev"
EOF
sudo udevadm control --reload-rules
```

That rule grants the `plugdev` group, so if you are not in it yet, run the
`groupadd` and `usermod` from step 5 and log back in before flashing.

The pad enumerates as `2e3c:df11` — Artery, *not* the `0483` STMicro id
Keychron's own dialog tells you to look for — so nothing that matches the normal
`3434:042c` identity applies, and the node comes up `root:root`. Chrome can then
list the device but not claim it, and Launcher sits on a progress bar with no
write ever having started. That is indistinguishable from a bricked board; the
only thing that separates them is `ls -l` on the device node. The chip keeps its
bootloader in protected ROM, so an interrupted flash here is recoverable rather
than fatal.

**2. Remap the four corner keys to `1` on layer 0.**

The corners ship as RGB controls — `0x7822` on the top two, `0x7821` on the
bottom two — and change the lighting *in firmware* when pressed, out from under
whatever the host is drawing. No host-side code can prevent it, which is why
this is a setup step rather than something centumkey works around.

In Launcher, with **layer 0** selected, click each of the four corners and
assign `1`. All 100 keys then send the same keycode, which is exactly what this
program expects: it tells keys apart by reading their position from the switch
matrix, never by the character they send. Step 6 confirms it took.

### Then set up the host

**3. Install the program.**

```bash
uv tool install git+https://github.com/gumptionthomas/centumkey
```

Or clone it and `uv tool install .` from the checkout. `pipx install .` works
the same way. There are no dependencies.

**4. Grant access to the pad's vendor interface.**

The pad exposes three HID interfaces: `00` is the keyboard, `01` is the QMK/VIA
vendor interface, `02` is the mouse. Only `01` carries lighting commands, and it
comes up `root:root` `0600`, so nothing works until a udev rule opens it.

```bash
sudo tee /etc/udev/rules.d/99-keychron-hidraw.rules > /dev/null <<'EOF'
# Keychron C100 8K -- grant plugdev the VENDOR HID interface (01) only.
SUBSYSTEM=="hidraw", ATTRS{modalias}=="usb:v3434p042C*in01", MODE="0660", GROUP="plugdev"
EOF
```

**Do not use the broad rule QMK's documentation suggests.** That form —
`KERNEL=="hidraw*", ATTRS{idVendor}=="3434"` — also hands over interface `00`,
*the keystroke stream*, to every process running as plugdev. It is a keylogging
surface granted for no benefit. Only interface `01`'s modalias ends `in01`, so
the match above is exactly as narrow as it should be.

The obvious way to write that narrowing — `KERNELS=="*:1.1"` together with
`ATTRS{idVendor}` — matches nothing at all, silently. `man 7 udev` requires
every parent-matching key in one rule to match *the same* parent, and those two
match different ones: the USB interface, and the USB device above it. The
interface's `modalias` carries vendor, product and interface number together, on
one device, which is why it works where the pair does not.

**5. Join the group, reload, replug.**

```bash
sudo groupadd -f plugdev          # some distributions do not ship it
sudo usermod -aG plugdev "$USER"
sudo udevadm control --reload-rules
```

Then **log out and back in**, so your session picks up the new group, and
**unplug and replug the pad**. udev applies rules when a device appears; it does
not revisit one already connected. Skipping either step is the usual reason a
correct rule appears to do nothing.

**6. Check it.**

```
$ centumkey count
raw reply: a805006400000000000000000000000000000000000000000000000000000000
LED count: 100
```

`no 0xFF60 vendor interface found` means the pad is not connected. `permission
denied on /dev/hidrawN` means step 5 is incomplete — `ls -l /dev/hidrawN` should
show `crw-rw---- root plugdev`, and `id` should list you in plugdev.

Starting a game and quitting straight out of it confirms step 2. It names any
corner that still carries an RGB control, and says nothing when all four are
free:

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
    cli.py               features · count · map · type · set · effect · lights-out · life
    games/pad.py         borrow the pad as a display, read the keys, give it back
    games/lights_out.py  the board is the keypad
    games/life.py        the board is the keypad, and it keeps moving
```
