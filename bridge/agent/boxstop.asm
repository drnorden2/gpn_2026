; BOXSTOP.COM - remote panic / escape-hatch TSR for the Compaq Portable III.
;
; Registers a receiver with the PicoMEM packet driver (PM2000, default INT 60h)
; for a magic EtherType 0x9000. Because the NIC's interrupt fires INDEPENDENTLY
; of the foreground program, this works even when a full-screen app (SHADE,
; SETUP, a game) has the CPU completely locked -- the very situation where keys
; and even the agent are dead.
;
; Magic packet payload (first 4 bytes, after the 14-byte Ethernet header):
;   "STOP"  -> stuff ESC into the BIOS keyboard buffer (graceful: the app's
;              getch/INT 16h sees ESC and exits, returning control to the agent)
;   "RSET"  -> cold boot (nuclear: recovers a truly wedged machine)
;
; Build: nasm -f bin boxstop.asm -o BOXSTOP.COM
        org     0x100
        cpu     8086
PKTINT  equ     0x60

        jmp     install

; ---------- resident data ----------
etype   db      0x90, 0x00          ; EtherType 0x9000 (big-endian on the wire)
handle  dw      0
pktbuf  times 1520 db 0             ; full received frame lands here

; ---------- receiver: the packet driver calls this (interrupt context) ----------
;   AX=0 : driver wants a buffer  -> return ES:DI (NULL ES:DI rejects)
;   AX=1 : frame delivered into our buffer (DS:SI=buf, CX=len)
receiver:
        or      ax, ax
        jnz     .deliver
        push    cs
        pop     es
        mov     di, pktbuf
        retf
.deliver:
        push    ax
        push    si
        push    ds
        push    cs
        pop     ds
        mov     si, pktbuf + 14     ; payload (skip dst/src/type)
        mov     al, [si]
        cmp     al, 'S'
        je      .chk_stop
        cmp     al, 'R'
        je      .chk_rset
        jmp     .done
.chk_stop:
        cmp     byte [si+1], 'T'
        jne     .done
        cmp     byte [si+2], 'O'
        jne     .done
        cmp     byte [si+3], 'P'
        jne     .done
        call    inject_esc
        jmp     .done
.chk_rset:
        cmp     byte [si+1], 'S'
        jne     .done
        cmp     byte [si+2], 'E'
        jne     .done
        cmp     byte [si+3], 'T'
        jne     .done
        call    do_reset            ; never returns
.done:
        pop     ds
        pop     si
        pop     ax
        retf

inject_esc:
        push    es
        push    bx
        push    dx
        mov     ax, 0x0040
        mov     es, ax
        mov     bx, [es:0x1C]       ; keyboard buffer tail
        mov     dx, bx
        add     dx, 2
        cmp     dx, 0x3E
        jb      .ok
        mov     dx, 0x1E            ; wrap
.ok:
        cmp     dx, [es:0x1A]       ; == head -> buffer full, drop
        je      .full
        mov     word [es:bx], 0x011B ; AH=scan 0x01, AL=ascii 0x1B (ESC)
        mov     [es:0x1C], dx
.full:
        pop     dx
        pop     bx
        pop     es
        ret

do_reset:
        cli
        mov     ax, 0x0040
        mov     ds, ax
        mov     word [0x0072], 0x0000  ; 0 = cold boot
        jmp     0xFFFF:0x0000

; ---------- install (discarded after going resident) ----------
install:
        push    cs
        pop     ds
        push    cs
        pop     es
        mov     ah, 0x02            ; access_type
        mov     al, 0x01            ; class 1 = DIX Ethernet
        mov     bx, 0xFFFF          ; any interface type
        mov     dl, 0x00            ; interface 0
        mov     si, etype
        mov     cx, 2               ; 2-byte EtherType
        mov     di, receiver
        int     PKTINT
        jc      .fail
        mov     [handle], ax
        mov     dx, msg_ok
        mov     ah, 0x09
        int     0x21
        mov     dx, install         ; keep PSP + data + receiver resident
        add     dx, 15
        mov     cl, 4
        shr     dx, cl
        mov     ax, 0x3100
        int     0x21
.fail:
        mov     dx, msg_fail
        mov     ah, 0x09
        int     0x21
        mov     ax, 0x4C01
        int     0x21

msg_ok   db 'BOXSTOP resident: send EtherType 9000 STOP(=ESC) / RSET(=reboot)', 13, 10, '$'
msg_fail db 'BOXSTOP: no packet driver at INT 60h (run NET first)', 13, 10, '$'
