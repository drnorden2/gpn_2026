; REBOOT.COM - cold-boot the machine (full POST; re-inits the PicoMEM + Wi-Fi).
        org 0x100
        cpu 8086
        mov ax, 0x0040
        mov ds, ax
        mov word [0x0072], 0x0000   ; 0000h = cold boot (1234h would be warm)
        jmp 0xFFFF:0x0000
