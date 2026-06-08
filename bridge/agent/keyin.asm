; KEYIN.COM - stuff keystrokes into the BIOS keyboard buffer (40:1Eh ring),
; so DOS / a launched program reads them as if typed. Reads KEYS.BIN, a list of
; (ascii, scancode) byte pairs the Mac builds. Up to 256 keys.
; Build: nasm -f bin keyin.asm -o KEYIN.COM
        org     0x100
        cpu     8086
start:
        mov     ah, 0x3D            ; open KEYS.BIN read-only
        xor     al, al
        mov     dx, fname
        int     0x21
        jc      .done
        mov     bx, ax
        mov     ah, 0x3F            ; read up to 512 bytes
        mov     cx, 512
        mov     dx, buf
        int     0x21
        mov     di, ax              ; bytes read
        mov     ah, 0x3E            ; close
        int     0x21

        shr     di, 1               ; pair count
        jz      .done
        mov     si, buf
        mov     ax, 0x0040
        mov     es, ax
.inject:
        mov     al, [si]            ; ascii
        mov     ah, [si+1]          ; scancode
        add     si, 2
        mov     bx, [es:0x1C]       ; tail
        mov     bp, bx
        add     bp, 2
        cmp     bp, 0x3E
        jb      .nowrap
        mov     bp, 0x1E
.nowrap:
        cmp     bp, [es:0x1A]       ; head -> buffer full?
        je      .skip
        mov     [es:bx], ax         ; store key at tail
        mov     [es:0x1C], bp       ; advance tail
.skip:
        dec     di
        jnz     .inject
.done:
        mov     ax, 0x4C00
        int     0x21

fname   db      'KEYS.BIN', 0
buf:    times 512 db 0
