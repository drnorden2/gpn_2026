# Compaq control loop — Stage 1 (FTP mailbox)

Drive DOS on the Compaq from the Mac over Wi-Fi, using only the already-running
FTP share (`ftp_server.py`) and mTCP's `FTP.EXE` — **no new DOS binaries**.

## How it works

A request/response "mailbox" in the shared folder (`~/compaq-share`):

```
Mac (compaq_ctl.py)                    share (FTP)             Compaq (AGENT.BAT loop)
  write CMD.GO  ───────────────────────►  CMD.GO  ──FTP get──►  CALL CMD.GO > OUT.TXT
  wait for CMD.OUT  ◄──────────────────  CMD.OUT  ◄─FTP put───  (then DELETE CMD.GO)
  read + delete CMD.OUT
```

- **`CMD.GO`** holds the DOS command(s); written atomically (temp + rename) so the
  agent never reads a partial file.
- The agent **deletes `CMD.GO` on the server** after running, so the same command
  never re-runs; the Mac sees `CMD.OUT` appear and reads it (after its size settles,
  to avoid a half-uploaded read).
- Strict request/response: the Mac issues the next command only after reading the
  previous reply. No counters (DOS batch has no arithmetic).

Latency ≈ the agent poll interval (~2 s, paced by `CHOICE`). Captures **stdout only**
(`COMMAND.COM` can't redirect stderr). Commands must be non-interactive.

## Files

| File | Side | Role |
|---|---|---|
| `compaq_ctl.py` | Mac | send a command / REPL; the driver |
| `agent/AGENT.BAT` | Compaq | poll → run → return loop |
| `agent/GETGO.FTP` `agent/PUTOUT.FTP` | Compaq | mTCP FTP scripts (login + get/put/delete) |
| `stage.py` | Mac | copy the agent files into the share (CRLF) + print bootstrap steps |
| `protocol_test.py` | Mac | conformance test (see below) |

## Test / run

```sh
# 1. transport conformance (a Python stand-in for the DOS agent over the REAL FTP server)
/usr/bin/python3 protocol_test.py        # PROTOCOL TEST OK = controller + handshake + server good

# 2. stage the agent + print the Compaq bootstrap
/usr/bin/python3 stage.py

# 3. on the Compaq (once): NET, then FTP-get AGENT.BAT/GETGO.FTP/PUTOUT.FTP, SET MACIP=..., AGENT

# 4. drive it from the Mac
/usr/bin/python3 compaq_ctl.py "DIR C:\\"     # one-shot
/usr/bin/python3 compaq_ctl.py                # REPL
```

## Status / what's verified

- ✅ **Mac controller + file handshake + FTP server** — verified by `protocol_test.py`
  (two real round-trips through the live server).
- ⏳ **DOS side (`FTP.EXE` + `AGENT.BAT`)** — NOT yet verified on hardware. Needs an
  on-Compaq (or DOSBox-with-NE2000) smoke test. `protocol_test.py` deliberately uses a
  Python stand-in for the agent, so a green test does **not** prove the DOS side — only
  the transport. The first real `DIR C:\` from the Compaq is the acceptance gate.

## Notes / likely tweaks on first hardware run

- mTCP `FTP.EXE` scripting is via stdin redirect (`FTP %MACIP% < GETGO.FTP`). If a build
  wants a different form, it's a one-line change in `AGENT.BAT`.
- If `CHOICE` is absent, swap the `:WAIT` delay for an mTCP `PING` (a few echoes ≈ a sleep).
- Stage 2 (interactive, live screen) re-hosts an mTCP remote shell + RCON B800 capture —
  see the root README "Remote control loop" section.
