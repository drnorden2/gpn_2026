# boxkeys — remote keyboard control (keystroke receiver) for DOSBox

The reverse direction of `../boxstream` (video) and `../boxaudio` (audio). Those
two **send** the emulated machine's display and sound to a remote client;
`boxkeys` **receives** keystrokes from that client and injects them into the
emulated keyboard, so a remote viewer can actually steer the running program
(e.g. play DOOM: arrows, Ctrl=fire, Alt=strafe, Space, Esc, Enter, numbers).

One patched DOSBox now does all three: video out (6400), audio out (6401),
keys in (**6402**).

## Threading — the one real subtlety

`KEYBOARD_AddKey()` (in `src/hardware/input/keyboard.h`) **must run on the
emulation thread** — the same thread the SDL/mapper key path and the keyboard's
own typematic-repeat PIC events use. So:

```
network worker thread:  TCP accept → parse 2-byte frames → push KeyEvent onto a
                        mutex-protected std::queue   (never touches the keyboard)
emulation thread:       a recurring PIC_AddEvent timer DRAINS the queue every
                        ~5 ms and calls KEYBOARD_AddKey(key, is_pressed)
```

This is the same marshalling DOSBox itself relies on (PIC events fire on the
emulation thread). The worker never calls `KEYBOARD_AddKey` directly.

`Accept()` and `ReceiveArray()` from `misc_util.h` are non-blocking, so the
worker loop polls + sleeps and checks a `stop_worker` atomic each iteration;
`BOXKEYS_Destroy()` sets it, removes the PIC event, and joins the thread — no
hang.

## Wire protocol (BXK1)

On connect the server sends a **4-byte magic `BXK1`** (the client confirms it
reached a boxkeys server). The client then sends a stream of **fixed 2-byte key
events**, forever:

| byte | meaning |
|---|---|
| 0 | key code = the DOSBox **`KBD_KEYS` enum value** (see `input/keyboard.h`) |
| 1 | flags — **bit0 = is_pressed** (1 = make/key-down, 0 = break/key-up); other bits 0 |

Using the enum value directly as the wire code means zero ambiguity. `keymap.py`
ships the same name→code table (the enum in order). **Make/break is explicit** —
the sender must send a make AND a later break for every key (DOOM needs held
keys); the sender decides timing.

## The key-up limitation (honest)

A bare cooked/raw **terminal delivers only key presses, never releases**. So
`keysend.py` synthesises a break a short fixed hold after each make — a "tap".
Holding a key in the terminal just auto-repeats taps (the `--hold` flag sets the
gap, default 60 ms). Fine for menus/aimed movement; **not** true key-hold —
sustained DOOM strafing feels the repeat gaps. True hold needs a real key-up
source (a GUI client), not a TTY. The *protocol* fully supports hold; only the
terminal *sender* is limited.

## Real-hardware caveat

This controls **DOSBox on the Mac** (Computer 1). It is **NOT** a path to the
real Compaq Portable III's keyboard — that machine takes input from its own
attached keyboard (or, for remote control, the separate FTP-mailbox / BIOS
keystroke-injection path in `../../bridge/`, which is unrelated to this module).

## Files

```
box_keys.{h,cpp}     the module (built into dosbox src/hardware/boxkeys by ../build.sh)
keymap.py            KBD_KEYS name→wire-code table (enum order) + ASCII→KBD map
keysend.py           interactive terminal sender (POSIX/termios; arrows, Ctrl, etc.)
tests/run_tests.py   framing unit check + end-to-end injection (types into a DOS file)
tests/typeinto.conf  test conf: [boxkeys] on, runs TYPEINTO.BAT (COPY CON RESULT.TXT)
tests/TYPEINTO.BAT   the in-DOS receiver of the typed string
```

## Run it

Start the patched DOSBox with `[boxkeys]` enabled, then run the sender:

```sh
# Computer 1 (Mac): launch dosbox with boxkeys on (see ../demo confs or tests/typeinto.conf)
.../dosbox --noprimaryconf --nolocalconf --conf <a conf with [boxkeys] boxkeys_enabled=true>

# Computer 2 (or same Mac): drive it
/usr/bin/python3 keysend.py --host <mac-ip> --port 6402
```

Config: `[boxkeys] boxkeys_enabled = true`, `boxkeys_port = 6402` (default).

## Test (verified end-to-end on the Mac)

```sh
/usr/bin/python3 tests/run_tests.py
```

Launches DOSBox with `typeinto.conf` (a `COPY CON RESULT.TXT` prompt), connects,
checks the `BXK1` greeting + frame encoding, types `hello123`, then **reads
`RESULT.TXT` back out of the mounted dir** to prove the keys reached the emulated
keyboard. Fails hard on any mismatch (no WARNING-and-continue).
```
  magic/framing    PASS  BXK1 + 2-byte frames
  key injection    PASS  DOS file = 'hello123\x1a'
```
The interactive `keysend.py` path was additionally verified through a pseudo-tty
(typed `abc789` → `RESULT.TXT` = `abc789`).
```
