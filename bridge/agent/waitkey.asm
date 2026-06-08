; WAITKEY.COM - wait up to N seconds for a keypress.
;   WAITKEY [seconds]   (default 1; single digit 1-9)
; Exit code: 1 if a key was pressed (and consumed), 0 if it timed out.
; Used by AUTOEXEC.BAT for the "press any key to cancel autostart" countdown.
        org     0x100
        cpu     8086
start:
        mov     si, 0x0081          ; PSP command tail
        mov     cl, [0x0080]        ; tail length
        xor     ch, ch
        mov     bl, 1               ; default 1 second
.scan:
        jcxz    .have
        mov     al, [si]
        inc     si
        dec     cx
        cmp     al, '0'
        jb      .scan
        cmp     al, '9'
        ja      .scan
        sub     al, '0'
        jz      .scan               ; ignore 0, keep >=1
        mov     bl, al
.have:
        mov     al, bl
        mov     bl, 18              ; ~18.2 BIOS ticks per second
        mul     bl                  ; AX = seconds * 18  (8-bit mul: DX untouched)
        mov     di, ax              ; DI = ticks to wait
        xor     ax, ax
        mov     es, ax
        mov     dx, [es:0x046C]     ; last tick (low word of 40:6C)
.loop:
        mov     ah, 0x01
        int     0x16                ; ZF=0 -> a key is waiting
        jnz     .key
        mov     bx, [es:0x046C]
        cmp     bx, dx
        je      .loop               ; same tick, keep polling
        mov     dx, bx
        dec     di
        jnz     .loop
        mov     al, 0               ; timed out, no key
        jmp     .exit
.key:
        xor     ah, ah
        int     0x16                ; consume the keystroke
        mov     al, 1
.exit:
        mov     ah, 0x4C
        int     0x21
