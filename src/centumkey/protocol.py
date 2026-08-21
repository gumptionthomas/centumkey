"""The Keychron C100 8K's raw-HID protocol vocabulary.


Talks to the pad's vendor HID interface (usage page 0xFF60) using Keychron's
own raw-HID protocol, read from keyboards/keychron/common/ in
github.com/Keychron/qmk_firmware branch 2025q3.

SETTING A COLOUR WRITES RAM ONLY. Keychron's per_key_rgb_set_led_color()
assigns into a RAM array and contains no eeprom call; the whole of
per_key_rgb.c contains none. EEPROM is written by exactly one command,
RGB_SAVE, which calls eeprom_update_block.

*** RGB_SAVE IS DELIBERATELY NOT IMPLEMENTED HERE. ***

Sending it should require writing new code, not passing a different argument,
because EEPROM endurance is finite (~100k writes) and animating these LEDs
would exhaust it in hours. The same applies to two commands that would
interrupt the keyboard entirely:

    0xAA  KC_WIRELESS_DFU   -- drops the keyboard into its bootloader
    0xAB  KC_FACTORY_TEST   -- factory test mode

None of those three appear below. Keep it that way.

Task 2's fix round added a second command family: VIA's generic channel
protocol (quantum/via.c), used only to select which RGB matrix *effect* is
active -- distinct from Keychron's 0xA8 group above. VIA's effect setter
(id_custom_set_value on the rgb_matrix channel) calls
rgb_matrix_mode_noeeprom(). Per QMK's quantum/eeconfig.h,
eeconfig_flag_##name(bool v) is `dirty |= v`: passing false there declines
to MARK the shared dirty flag, it does not prevent a write. rgb_matrix_config
is one struct with one dirty flag, flushed periodically, so a noeeprom
change persists as a side effect the moment anything else marks that flag
dirty -- and Keychron's own process_record_keychron_rgb() does, on the
C100's RGB-control keys. Measured across a power cycle: the 0xA8 colour
write above reverted (h=0, having been set to h=85) -- confirmed RAM only --
but the effect read back unchanged (23, the value written, not the 1 active
before the test). So THIS write is NOT confirmed RAM-only, and the one
measurement taken points the other way. Full account:
docs/superpowers/specs/2026-08-20-keychron-rgb-design.md. VIA's own
EEPROM/reset/bootloader commands are the same shape of danger as RGB_SAVE
and 0xAA/0xAB above, and are likewise deliberately not implemented here:

    0x09  id_custom_save      -- would persist channel values to EEPROM
    0x0A  id_eeprom_reset     -- resets all EEPROM to firmware defaults
    0x0B  id_bootloader_jump  -- drops the keyboard into its bootloader

None of those three, or the original three above, appear below. Keep it
that way. This list is not exhaustive of VIA's full command set -- e.g.
0x06 id_dynamic_keymap_reset also wipes the keymap and is equally
forbidden in spirit, it is just unreachable from the verbs this tool
exposes today. Adding a new verb means re-checking VIA's command table
against this list, not assuming it is complete.

Design and the full protocol reading:
  docs/superpowers/specs/2026-08-20-keychron-rgb-design.md
"""

VENDOR_DESCRIPTOR_PREFIX = bytes([0x06, 0x60, 0xFF])
REPORT_LEN = 32
READ_TIMEOUT_S = 2.0

CMD_GET_SUPPORT_FEATURE = 0xA2
CMD_KEYCHRON_RGB = 0xA8

RGB_GET_LED_COUNT = 0x05
RGB_GET_LED_IDX = 0x06
PER_KEY_RGB_GET_TYPE = 0x07
PER_KEY_RGB_SET_TYPE = 0x08
PER_KEY_RGB_SET_COLOR = 0x0A

FEATURE_KEYCHRON_RGB = 0x80  # bit 7 of feature byte 0

PER_KEY_RGB_SOLID = 0
MAX_LEDS_PER_CALL = 9  # firmware: `if (count > 9) return false;`
NO_LED = 0xFF
BEYOND_MATRIX = 0xFE  # request-padding byte the firmware never writes back

# VIA generic channel protocol (quantum/via.c) -- a different command family
# from CMD_KEYCHRON_RGB above. Used only to select the active RGB matrix
# effect; id_custom_save/id_eeprom_reset/id_bootloader_jump (0x09/0x0A/0x0B)
# are deliberately absent -- see the module docstring.
VIA_CUSTOM_SET_VALUE = 0x07
VIA_CUSTOM_GET_VALUE = 0x08
VIA_CHANNEL_RGB_MATRIX = 0x03
VIA_RGB_MATRIX_EFFECT = 0x02
RGB_MATRIX_MODE_MAX_SENTINEL = 255  # clamps to the last registered effect --
# keyboards/keychron/common/rgb/rgb_matrix_kb.inc registers
# RGB_MATRIX_EFFECT(PER_KEY_RGB) immediately before
# RGB_MATRIX_EFFECT(MIXED_RGB), so that last slot is MIXED_RGB and the one
# before it is PER_KEY_RGB -- see cmd_effect's --per-key branch, which relies
# on exactly that order.

# Read-only additions used by the games. The WRITE counterparts --
# id_dynamic_keymap_set_keycode (0x05) and id_dynamic_keymap_reset (0x06) --
# are deliberately absent: this project does not modify the user's keymap.
PER_KEY_RGB_GET_COLOR = 0x09           # 0xA8 subcommand; read
VIA_GET_KEYBOARD_VALUE = 0x02          # VIA top-level; read
VIA_SWITCH_MATRIX_STATE = 0x03         # keyboard value id -- which keys are down
VIA_DYNAMIC_KEYMAP_GET_KEYCODE = 0x04  # VIA top-level; READ ONLY
