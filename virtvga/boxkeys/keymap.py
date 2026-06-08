"""KBD_KEYS name -> wire code table for the boxkeys protocol.

The wire code is the integer value of the DOSBox ``KBD_KEYS`` enum (defined in
``src/hardware/input/keyboard.h``). The enum starts at ``KBD_NONE = 0`` and every
following entry increments by one, so the table below is simply that enum in
order. Keeping it as the source-of-truth enum order means the Python sender and
the C++ receiver agree with zero ambiguity -- byte0 on the wire IS the enum
value.

If keyboard.h ever changes the enum ORDER, regenerate this list from it (the
values are positional, not arbitrary). The trailing ``KBD_LAST`` sentinel is the
count and is not a real key.

Cross-platform: pure data, no platform assumptions.
"""

# KBD_KEYS in enum order (keyboard.h). KBD_NONE is index 0.
_KBD_ORDER = [
    "KBD_NONE",
    "KBD_1", "KBD_2", "KBD_3", "KBD_4", "KBD_5",
    "KBD_6", "KBD_7", "KBD_8", "KBD_9", "KBD_0",
    "KBD_q", "KBD_w", "KBD_e", "KBD_r", "KBD_t",
    "KBD_y", "KBD_u", "KBD_i", "KBD_o", "KBD_p",
    "KBD_a", "KBD_s", "KBD_d", "KBD_f", "KBD_g",
    "KBD_h", "KBD_j", "KBD_k", "KBD_l",
    "KBD_z", "KBD_x", "KBD_c", "KBD_v", "KBD_b", "KBD_n", "KBD_m",
    "KBD_f1", "KBD_f2", "KBD_f3", "KBD_f4", "KBD_f5", "KBD_f6",
    "KBD_f7", "KBD_f8", "KBD_f9", "KBD_f10", "KBD_f11", "KBD_f12",
    "KBD_esc", "KBD_tab", "KBD_backspace", "KBD_enter", "KBD_space",
    "KBD_leftalt", "KBD_rightalt",
    "KBD_leftctrl", "KBD_rightctrl",
    "KBD_leftgui", "KBD_rightgui",
    "KBD_leftshift", "KBD_rightshift",
    "KBD_capslock", "KBD_scrolllock", "KBD_numlock",
    "KBD_grave", "KBD_minus", "KBD_equals", "KBD_backslash",
    "KBD_leftbracket", "KBD_rightbracket",
    "KBD_semicolon", "KBD_quote",
    "KBD_oem102",
    "KBD_period", "KBD_comma", "KBD_slash", "KBD_abnt1",
    "KBD_printscreen", "KBD_pause",
    "KBD_insert", "KBD_home", "KBD_pageup",
    "KBD_delete", "KBD_end", "KBD_pagedown",
    "KBD_left", "KBD_up", "KBD_down", "KBD_right",
    "KBD_kp1", "KBD_kp2", "KBD_kp3", "KBD_kp4", "KBD_kp5",
    "KBD_kp6", "KBD_kp7", "KBD_kp8", "KBD_kp9", "KBD_kp0",
    "KBD_kpdivide", "KBD_kpmultiply", "KBD_kpminus", "KBD_kpplus",
    "KBD_kpenter", "KBD_kpperiod",
    "KBD_LAST",
]

# name -> wire code (0-based enum value)
KBD = {name: i for i, name in enumerate(_KBD_ORDER)}

# Convenience: printable ASCII char -> KBD name (unshifted US layout).
# Used by the terminal sender to map letters/digits/symbols straight through.
CHAR_TO_KBD = {}
for _c in "abcdefghijklmnopqrstuvwxyz":
    CHAR_TO_KBD[_c] = "KBD_" + _c
for _c in "0123456789":
    CHAR_TO_KBD[_c] = "KBD_" + _c
CHAR_TO_KBD.update({
    " ": "KBD_space",
    "-": "KBD_minus",
    "=": "KBD_equals",
    "[": "KBD_leftbracket",
    "]": "KBD_rightbracket",
    ";": "KBD_semicolon",
    "'": "KBD_quote",
    "`": "KBD_grave",
    "\\": "KBD_backslash",
    ",": "KBD_comma",
    ".": "KBD_period",
    "/": "KBD_slash",
})


def code(name):
    """Return the wire code for a KBD_KEYS name, raising on typos (no silent 0)."""
    if name not in KBD:
        raise KeyError("unknown KBD_KEYS name: %r" % name)
    return KBD[name]
