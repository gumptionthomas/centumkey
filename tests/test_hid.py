"""Framing, provable without a pad attached.

`transact` talks to a file descriptor, so a socketpair stands in for the pad:
real os.write, real select, real os.read, no hardware and no mocks. Queue the
bytes the pad would answer with, then call the real function.
"""
import socket

import pytest

from centumkey.hid import rgb, via
from centumkey.protocol import (
    CMD_KEYCHRON_RGB,
    REPORT_LEN,
    RGB_GET_LED_COUNT,
    VIA_GET_KEYBOARD_VALUE,
    VIA_SWITCH_MATRIX_STATE,
)


@pytest.fixture
def pad():
    """A file descriptor that answers with whatever the test queues on it."""
    ours, theirs = socket.socketpair()
    yield ours, theirs
    ours.close()
    theirs.close()


def answer(theirs, *reply):
    theirs.send(bytes(reply).ljust(REPORT_LEN, b"\x00"))


def test_rgb_accepts_a_reply_that_echoes_the_command(pad):
    ours, theirs = pad
    answer(theirs, CMD_KEYCHRON_RGB, RGB_GET_LED_COUNT, 0x00, 100)
    assert rgb(ours.fileno(), RGB_GET_LED_COUNT)[3] == 100


def test_rgb_refuses_a_reply_belonging_to_a_different_command(pad):
    """The failure this exists to name.

    A switch matrix report (0x02) reaching an 0xA8 call passes both of the
    checks that used to be here: byte 0 is not the 0xFF unknown-command
    sentinel, and byte 2 is 0, which reads as success. Byte 3 is then whatever
    that report happened to carry -- row 0 with column 8 held down is a 1 --
    and the caller believes the pad has one LED.
    """
    ours, theirs = pad
    answer(theirs, VIA_GET_KEYBOARD_VALUE, VIA_SWITCH_MATRIX_STATE, 0x00, 0x01)
    with pytest.raises(SystemExit) as raised:
        rgb(ours.fileno(), RGB_GET_LED_COUNT)
    assert "02030001" in str(raised.value)          # the raw bytes, to debug from


def test_rgb_refuses_a_reply_to_the_wrong_subcommand(pad):
    """Same group, different question: byte 1 has to match too."""
    ours, theirs = pad
    answer(theirs, CMD_KEYCHRON_RGB, RGB_GET_LED_COUNT + 1, 0x00, 100)
    with pytest.raises(SystemExit):
        rgb(ours.fileno(), RGB_GET_LED_COUNT)


def test_rgb_still_reports_an_unimplemented_command(pad):
    ours, theirs = pad
    answer(theirs, 0xFF, RGB_GET_LED_COUNT, 0x00)
    with pytest.raises(SystemExit) as raised:
        rgb(ours.fileno(), RGB_GET_LED_COUNT)
    assert "does not implement" in str(raised.value)


def test_rgb_still_reports_a_failure_status(pad):
    ours, theirs = pad
    answer(theirs, CMD_KEYCHRON_RGB, RGB_GET_LED_COUNT, 0x03)
    with pytest.raises(SystemExit) as raised:
        rgb(ours.fileno(), RGB_GET_LED_COUNT)
    assert "status 3" in str(raised.value)


def test_via_accepts_a_reply_that_echoes_the_command(pad):
    ours, theirs = pad
    answer(theirs, VIA_GET_KEYBOARD_VALUE, VIA_SWITCH_MATRIX_STATE, 0x00, 0x01)
    reply = via(ours.fileno(), VIA_GET_KEYBOARD_VALUE, VIA_SWITCH_MATRIX_STATE, 0)
    assert reply[3] == 1


def test_via_refuses_a_reply_belonging_to_a_different_command(pad):
    ours, theirs = pad
    answer(theirs, CMD_KEYCHRON_RGB, RGB_GET_LED_COUNT, 0x00, 100)
    with pytest.raises(SystemExit) as raised:
        via(ours.fileno(), VIA_GET_KEYBOARD_VALUE, VIA_SWITCH_MATRIX_STATE, 0)
    assert "a8050064" in str(raised.value)
