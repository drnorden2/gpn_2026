; RENDER.COM -- box-pixel video demo for the Compaq Portable III concept.
;
; Reads FRAME.BIN (2000 bytes = 80x25 cells). Each byte encodes a 2-wide x
; 4-tall grid of boxes (bit = row*2 + col). Expands every box into a 2x2 pixel
; block in VGA mode 13h (320x200), giving a 160x100 image scaled x2. Then dumps
; the live video framebuffer (A000:0, 64000 bytes) to DUMP.BIN so the host can
; verify the pixels byte-for-byte and turn them into a PNG.
;
; NOTE: the DOSBox demo uses VGA mode 13h for a trivial linear framebuffer. The
; real Portable III renderer targets its 640x400 CGA-class graphics mode with
; box=4 (see CONCEPT.md). The byte->box mapping here is identical.
;
; Build:  nasm -f bin render.asm -o RENDER.COM

        cpu     8086
        org     0x100

section .text
start:
        ; --- open + read FRAME.BIN ---
        mov     dx, fn_frame
        mov     ax, 0x3D00          ; DOS open, read-only
        int     0x21
        jc      .fail
        mov     bx, ax              ; file handle
        mov     ah, 0x3F            ; read
        mov     cx, 2000
        mov     dx, frame
        int     0x21
        mov     ah, 0x3E            ; close
        int     0x21

        ; --- VGA mode 13h (320x200x256, linear A000) ---
        mov     ax, 0x0013
        int     0x10

        ; --- palette: index 0 = black, index 255 = white ---
        mov     dx, 0x3C8
        xor     al, al
        out     dx, al              ; DAC write index 0
        inc     dx                  ; 0x3C9
        xor     al, al
        out     dx, al
        out     dx, al
        out     dx, al
        mov     dx, 0x3C8
        mov     al, 255
        out     dx, al              ; DAC write index 255
        inc     dx
        mov     al, 63
        out     dx, al
        out     dx, al
        out     dx, al

        ; --- render ---
        mov     ax, 0xA000
        mov     es, ax
        xor     si, si              ; si = cell index 0..1999
        xor     bp, bp              ; bp = row pixel offset (cy*8*320 = cy*2560)
        mov     byte [cyc], 25
.row:
        mov     di, bp              ; di = cell pixel offset at start of row
        mov     byte [cxc], 80
.col:
        mov     bl, [frame + si]    ; cell byte (shifted out bit by bit)
        mov     cl, 8               ; 8 boxes
        xor     dx, dx              ; dx = box table index (0,2,4,..14)
.bit:
        shr     bl, 1
        jnc     .skip
        push    bx                  ; preserve cell byte (bl)
        mov     bx, dx
        mov     ax, [boxoff + bx]   ; pixel offset of this box within the cell
        add     ax, di
        mov     bx, ax
        mov     word [es:bx], 0xFFFF        ; top 2 px
        mov     word [es:bx + 320], 0xFFFF  ; bottom 2 px
        pop     bx                  ; restore cell byte
.skip:
        add     dx, 2
        dec     cl
        jnz     .bit

        inc     si                  ; next cell
        add     di, 4               ; next cell is 4 px to the right
        dec     byte [cxc]
        jnz     .col

        add     bp, 2560            ; next cell row is 8 scanlines down
        dec     byte [cyc]
        jnz     .row

        ; --- dump live framebuffer A000:0 (64000 bytes) to DUMP.BIN ---
        mov     dx, fn_dump
        mov     ah, 0x3C            ; create
        xor     cx, cx
        int     0x21
        jc      .nodump
        mov     si, ax              ; handle (cells are done; si free)
        push    ds
        mov     ax, 0xA000
        mov     ds, ax              ; source = video memory
        mov     bx, si
        mov     cx, 64000
        xor     dx, dx
        mov     ah, 0x40            ; write
        int     0x21
        pop     ds
        mov     bx, si
        mov     ah, 0x3E            ; close
        int     0x21
.nodump:
        ; hold ~2s so a windowed run is visible (INT 15h AH=86h, CX:DX = us)
        mov     ah, 0x86
        mov     cx, 0x001E
        mov     dx, 0x8480          ; 0x001E8480 = 2,000,000 us
        int     0x15

        mov     ax, 0x0003          ; back to text mode
        int     0x10
        mov     ax, 0x4C00          ; exit, code 0
        int     0x21
.fail:
        mov     ax, 0x4C01          ; exit, code 1 (FRAME.BIN missing)
        int     0x21

; --- emitted data ---
fn_frame db "FRAME.BIN", 0
fn_dump  db "DUMP.BIN", 0
; pixel offset of each box within a cell = row*2*320 + col*2 = row*640 + col*2
boxoff   dw 0, 2, 640, 642, 1280, 1282, 1920, 1922
cxc      db 0
cyc      db 0

; --- uninitialised (DOS grants the whole 64K segment to a .COM) ---
frame:   ; 2000-byte frame buffer lives here at runtime
