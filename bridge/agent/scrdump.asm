; SCRDUMP.COM - dump the 80x25 text screen to SCR.BIN so the Mac can read it.
; Output file layout:
;   [0] video mode (40:49)   [1] cursor col   [2] cursor row   [3] 0
;   [4..4003] 4000 bytes copied from the text buffer (char/attr cells)
; Text segment is B800 normally, B000 for mono mode 7.
; Build: nasm -f bin scrdump.asm -o SCRDUMP.COM
        org     0x100
        cpu     8086
start:
        push    cs
        pop     ds
        mov     ax, 0x0040
        mov     es, ax
        mov     al, [es:0x49]       ; video mode
        mov     [hdr+0], al
        mov     ax, [es:0x50]       ; AL=cursor col, AH=cursor row (page 0)
        mov     [hdr+1], al
        mov     [hdr+2], ah
        mov     word [txtseg], 0xB800
        cmp     byte [hdr+0], 7
        jne     .seg_ok
        mov     word [txtseg], 0xB000
.seg_ok:
        ; create SCR.BIN
        mov     ah, 0x3C
        xor     cx, cx
        mov     dx, fname
        int     0x21
        jc      .err
        mov     [fh], ax
        ; write 4-byte header
        mov     bx, [fh]
        mov     ah, 0x40
        mov     cx, 4
        mov     dx, hdr
        int     0x21
        ; write 4000 bytes from the text buffer (DS = text segment)
        mov     bx, [fh]
        mov     cx, 4000
        xor     dx, dx
        mov     ds, [cs:txtseg]
        mov     ah, 0x40
        int     0x21
        push    cs
        pop     ds
        ; close
        mov     bx, [fh]
        mov     ah, 0x3E
        int     0x21
        mov     ax, 0x4C00
        int     0x21
.err:
        mov     ax, 0x4C01
        int     0x21

fname   db      'SCR.BIN', 0
hdr     db      0, 0, 0, 0
txtseg  dw      0xB800
fh      dw      0
