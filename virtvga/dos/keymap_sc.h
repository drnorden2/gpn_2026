/* keymap_sc.h -- IBM PC set-1 scancode -> DOSBox KBD_KEYS wire code tables.
 *
 * KEYSEND hooks INT 9 and reads raw set-1 scancodes from port 0x60. A make code
 * is the scancode itself; a break code is scancode | 0x80. The 0xE0 prefix marks
 * the "grey"/extended keys (arrows, right-Ctrl/Alt, keypad-Enter, etc.).
 *
 * The wire code (byte0 of a BXK1 event) is the integer value of DOSBox's
 * KBD_KEYS enum -- the SAME numbers ../boxkeys/keymap.py uses (the enum is
 * positional). We do NOT guess these; they were generated from keymap.py.
 *
 * Two tables:
 *   kbd_main[128]  : scancodes with NO 0xE0 prefix  (index = scancode & 0x7F)
 *   kbd_ext[128]   : scancodes that arrived after a 0xE0 byte
 * A value of 0 (== KBD_NONE) means "unmapped" -- KEYSEND drops it (counted),
 * never sends a wrong key. No silent wrong-key fallback.
 *
 * Cross-platform note: this header is compiled by OpenWatcom for DOS only; it is
 * pure data and has no host-side use.
 */
#ifndef KEYMAP_SC_H
#define KEYMAP_SC_H

/* KBD_KEYS wire codes (from ../boxkeys/keymap.py enum order). */
#define K_NONE        0
#define K_1           1
#define K_2           2
#define K_3           3
#define K_4           4
#define K_5           5
#define K_6           6
#define K_7           7
#define K_8           8
#define K_9           9
#define K_0          10
#define K_q          11
#define K_w          12
#define K_e          13
#define K_r          14
#define K_t          15
#define K_y          16
#define K_u          17
#define K_i          18
#define K_o          19
#define K_p          20
#define K_a          21
#define K_s          22
#define K_d          23
#define K_f          24
#define K_g          25
#define K_h          26
#define K_j          27
#define K_k          28
#define K_l          29
#define K_z          30
#define K_x          31
#define K_c          32
#define K_v          33
#define K_b          34
#define K_n          35
#define K_m          36
#define K_f1         37
#define K_f2         38
#define K_f3         39
#define K_f4         40
#define K_f5         41
#define K_f6         42
#define K_f7         43
#define K_f8         44
#define K_f9         45
#define K_f10        46
#define K_esc        49
#define K_tab        50
#define K_backspace  51
#define K_enter      52
#define K_space      53
#define K_leftalt    54
#define K_rightalt   55
#define K_leftctrl   56
#define K_rightctrl  57
#define K_leftshift  60
#define K_rightshift 61
#define K_capslock   62
#define K_scrolllock 63
#define K_numlock    64
#define K_grave      65
#define K_minus      66
#define K_equals     67
#define K_backslash  68
#define K_lbracket   69
#define K_rbracket   70
#define K_semicolon  71
#define K_quote      72
#define K_period     74
#define K_comma      75
#define K_slash      76
#define K_insert     80
#define K_home       81
#define K_pageup     82
#define K_delete     83
#define K_end        84
#define K_pagedown   85
#define K_left       86
#define K_up         87
#define K_down       88
#define K_right      89
#define K_kp1        90
#define K_kp2        91
#define K_kp3        92
#define K_kp4        93
#define K_kp5        94
#define K_kp6        95
#define K_kp7        96
#define K_kp8        97
#define K_kp9        98
#define K_kp0        99
#define K_kpdivide  100
#define K_kpmul     101
#define K_kpminus   102
#define K_kpplus    103
#define K_kpenter   104
#define K_kpperiod  105

/* --- non-extended set-1 scancodes (index = code & 0x7F) -------------------- */
static const unsigned char kbd_main[128] = {
/* 0x00 */ K_NONE,    K_esc,     K_1,       K_2,       K_3,       K_4,       K_5,       K_6,
/* 0x08 */ K_7,       K_8,       K_9,       K_0,       K_minus,   K_equals,  K_backspace, K_tab,
/* 0x10 */ K_q,       K_w,       K_e,       K_r,       K_t,       K_y,       K_u,       K_i,
/* 0x18 */ K_o,       K_p,       K_lbracket,K_rbracket,K_enter,   K_leftctrl,K_a,       K_s,
/* 0x20 */ K_d,       K_f,       K_g,       K_h,       K_j,       K_k,       K_l,       K_semicolon,
/* 0x28 */ K_quote,   K_grave,   K_leftshift,K_backslash,K_z,     K_x,       K_c,       K_v,
/* 0x30 */ K_b,       K_n,       K_m,       K_comma,   K_period,  K_slash,   K_rightshift,K_kpmul,
/* 0x38 */ K_leftalt, K_space,   K_capslock,K_f1,      K_f2,      K_f3,      K_f4,      K_f5,
/* 0x40 */ K_f6,      K_f7,      K_f8,      K_f9,      K_f10,     K_numlock, K_scrolllock,K_kp7,
/* 0x48 */ K_kp8,     K_kp9,     K_kpminus, K_kp4,     K_kp5,     K_kp6,     K_kpplus,  K_kp1,
/* 0x50 */ K_kp2,     K_kp3,     K_kp0,     K_kpperiod,K_NONE,    K_NONE,    K_NONE,    K_NONE,
/* 0x58 */ K_NONE,    K_NONE,    K_NONE,    K_NONE,    K_NONE,    K_NONE,    K_NONE,    K_NONE,
/* 0x60.. unused (32 entries -> total 128) */
           K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,
           K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,
           K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,
           K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE
};

/* --- extended (0xE0-prefixed) set-1 scancodes (index = code & 0x7F) -------- *
 * The grey keys: arrow cluster, keypad Enter/divide, right Ctrl/Alt, the
 * Insert/Home/PgUp/Delete/End/PgDn nav block. Everything else unmapped. */
static const unsigned char kbd_ext[128] = {
/* 0x00 */ K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,
/* 0x08 */ K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,
/* 0x10 */ K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,
/* 0x18 */ K_NONE,K_NONE,K_NONE,K_NONE,K_kpenter,K_rightctrl,K_NONE,K_NONE,
/* 0x20 */ K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,
/* 0x28 */ K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,
/* 0x30 */ K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_kpdivide,K_NONE,K_NONE,
/* 0x38 */ K_rightalt,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,
/* 0x40 */ K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_home,
/* 0x48 */ K_up,  K_pageup,K_NONE,K_left,K_NONE,K_right,K_NONE,K_end,
/* 0x50 */ K_down,K_pagedown,K_insert,K_delete,K_NONE,K_NONE,K_NONE,K_NONE,
/* 0x58 */ K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,
/* 0x60.. unused (32 entries -> total 128) */
           K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,
           K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,
           K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,
           K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE,K_NONE
};

#endif /* KEYMAP_SC_H */
