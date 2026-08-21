"""Talking to the pad over its vendor HID interface.

The commands that must never be sent, and why, are stated once in
`protocol.py`. Nothing here adds to that vocabulary -- every byte this module
puts on the wire comes from a named constant defined there.
"""
import glob
import os
import select

from .protocol import (
    CMD_KEYCHRON_RGB,
    REPORT_LEN,
    READ_TIMEOUT_S,
    RGB_MATRIX_MODE_MAX_SENTINEL,
    VENDOR_DESCRIPTOR_PREFIX,
    VIA_CHANNEL_RGB_MATRIX,
    VIA_CUSTOM_GET_VALUE,
    VIA_CUSTOM_SET_VALUE,
    VIA_RGB_MATRIX_EFFECT,
)

def find_vendor_node():
    """The hidraw node whose report descriptor is the 0xFF60 vendor page.

    Never hardcode /dev/hidrawN: the numbering is enumeration order and does
    not survive a replug.
    """
    for path in sorted(glob.glob("/dev/hidraw*")):
        name = os.path.basename(path)
        try:
            with open(f"/sys/class/hidraw/{name}/device/report_descriptor", "rb") as fh:
                if fh.read().startswith(VENDOR_DESCRIPTOR_PREFIX):
                    return path
        except OSError:
            continue
    return None


def open_pad():
    path = find_vendor_node()
    if path is None:
        raise SystemExit("no 0xFF60 vendor interface found -- is the pad plugged in?")
    try:
        return os.open(path, os.O_RDWR | os.O_NONBLOCK)
    except PermissionError:
        raise SystemExit(
            f"permission denied on {path}\n"
            "  the udev rule grants plugdev; was the pad replugged after it was installed?"
        )


def transact(fd, payload, pad=0x00):
    """Send one 32-byte report and return the 32-byte reply.

    `pad` fills the request buffer past `payload` -- 0x00 by default. The
    reply IS this same buffer, modified in place by the firmware: whatever
    it does not write comes back unchanged. `cmd_map` passes BEYOND_MATRIX
    (0xFE) instead, so an unmodified byte in the reply is distinguishable
    from both a real LED index and the firmware's own 0xFF "no LED here"
    sentinel.
    """
    if len(payload) > REPORT_LEN:
        raise ValueError(f"payload is {len(payload)} bytes, max {REPORT_LEN}")
    buf = bytes(payload) + bytes([pad]) * (REPORT_LEN - len(payload))
    # Linux hidraw wants a leading report-ID byte; QMK uses unnumbered
    # reports, so it is 0x00 and the kernel strips it.
    os.write(fd, b"\x00" + buf)
    ready, _, _ = select.select([fd], [], [], READ_TIMEOUT_S)
    if not ready:
        raise SystemExit(f"no reply within {READ_TIMEOUT_S}s to command 0x{buf[0]:02x}")
    return os.read(fd, REPORT_LEN)


def mismatch(sent, reply):
    """The message for a reply that answers a question we did not ask.

    Every reply this pad sends echoes the command that prompted it -- measured
    across both framings -- so one that does not is not ours, and believing it
    is how a stray report becomes a plausible-looking answer. It cost an hour
    once: a report carrying 0x01 in byte 3 passed the two checks that were here
    (byte 0 was not the 0xFF sentinel, byte 2 was 0) and read as "this pad
    reports 1 LEDs".

    The likeliest source is another client. The kernel delivers a device's
    input reports to EVERY open handle, not only the one that asked, so
    anything else holding the pad -- Keychron Launcher in a Chrome tab, a
    second copy of this program -- puts its answers in our queue too.
    """
    return (
        f"reply does not answer command {sent}: it echoes 0x{reply[0]:02x}\n"
        f"  reply: {reply.hex()}\n"
        "  is something else talking to the pad? Launcher, or another centumkey"
    )


def rgb(fd, subcmd, *payload, pad=0x00):
    """Send an 0xA8 RGB-group command and return the reply, checking status."""
    reply = transact(fd, bytes([CMD_KEYCHRON_RGB, subcmd]) + bytes(payload), pad=pad)
    if reply[0] == 0xFF:
        raise SystemExit(
            f"firmware does not implement command 0xA8/0x{subcmd:02x}\n"
            f"  reply: {reply.hex()}"
        )
    if reply[0] != CMD_KEYCHRON_RGB or reply[1] != subcmd:
        raise SystemExit(mismatch(f"0xA8/0x{subcmd:02x}", reply))
    if reply[2] != 0:
        raise SystemExit(
            f"command 0xA8/0x{subcmd:02x} reported failure (status {reply[2]})\n"
            f"  reply: {reply.hex()}"
        )
    return reply


def via(fd, cmd, *payload):
    """Send a VIA generic-channel command (not the 0xA8 Keychron group).

    VIA's own reply convention doesn't carry the 0xA8 group's status byte
    (reply[2]) -- only the unknown-command sentinel (0xFF in byte 0)
    applies here, so that's all this checks.
    """
    reply = transact(fd, bytes([cmd]) + bytes(payload))
    if reply[0] == 0xFF:
        raise SystemExit(
            f"firmware does not implement VIA command 0x{cmd:02x}\n"
            f"  reply: {reply.hex()}"
        )
    if reply[0] != cmd:
        raise SystemExit(mismatch(f"0x{cmd:02x}", reply))
    return reply
def via_get_effect(fd):
    reply = via(fd, VIA_CUSTOM_GET_VALUE, VIA_CHANNEL_RGB_MATRIX, VIA_RGB_MATRIX_EFFECT)
    return reply[3]


def via_set_effect(fd, mode):
    if not 0 <= mode <= 255:
        raise SystemExit(f"mode must be 0-255, got {mode}")
    via(fd, VIA_CUSTOM_SET_VALUE, VIA_CHANNEL_RGB_MATRIX, VIA_RGB_MATRIX_EFFECT, mode)


