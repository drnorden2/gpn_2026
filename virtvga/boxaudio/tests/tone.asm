; Minimal PC-speaker square-wave tone (~440 Hz) held for ~2 s of real time,
; used to verify the boxaudio tap captures non-silent mixed PCM. Build:
;   nasm -f bin tone.asm -o TONE.COM
; Run under cycles=fixed so the BIOS-tick wait tracks wall-clock.
bits 16
org 0x100
        mov al, 0xB6        ; PIT: channel 2, mode 3 (square wave)
        out 0x43, al
        mov ax, 2712        ; 1193182 / 440 Hz
        out 0x42, al
        mov al, ah
        out 0x42, al
        in  al, 0x61        ; enable speaker gate (bits 0,1)
        or  al, 3
        out 0x61, al
        xor ax, ax
        mov es, ax
        mov bx, [es:0x46C]  ; BIOS tick counter low word (18.2 Hz)
.wait:
        mov ax, [es:0x46C]
        sub ax, bx
        cmp ax, 36          ; ~36 ticks ~= 2 s
        jb  .wait
        in  al, 0x61        ; speaker off
        and al, 0xFC
        out 0x61, al
        mov ax, 0x4C00
        int 0x21
