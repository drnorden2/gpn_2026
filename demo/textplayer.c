/* TEXTPLAY.EXE -- box-pixel movie player via a REPROGRAMMED FONT (text mode).
 *
 * Default build is an interactive MENU player: it scans the C: drive for movie
 * files and lists them. The file EXTENSION declares the playback mode --
 *   *.SHD  = shaded   (4000-byte char+attr frames, plasma half-intensity amber)
 *   *.MON  = mono     (2000-byte 1-bit box frames)
 *   *.CAP  = captioned (4000-byte char+attr; HALF font -- box glyphs in codes
 *            128..255 + inverse-video reach all 256 patterns, leaving codes 0..127
 *            as the ROM ASCII font, so real text captions sit over the box image)
 * -- and the base name is free, so MATRIX.SHD, MATRIX.MON, MATRIX.CAP, DOOM.SHD ...
 * all coexist. The header's frame_bytes must agree with the suffix or the file is
 * rejected (no silent mode mismatch). Pick by number/letter; ESC returns to menu.
 *
 * The 256-glyph 8x16 font IS the box LUT (glyph N == box pattern N), so a frame
 * is just writing 2000 character bytes to a text page -- the hardware expands
 * byte->pixels for free (no per-frame pixel loop). Double-buffered: the next
 * frame is written to the off-screen text page, then the BIOS flips pages
 * (tear-free, the original "buffered mode").
 *
 * DOSBox/VGA demo loads the font with INT 10h AX=1110h and forces 8-dot cells
 * (Sequencer) so 80x16-dot == 640 wide, matching the Portable III's gap-free
 * 8-dot cells. On the real machine: upload the font via the char-gen RAM
 * (port 23C6h) and use the native 80x25/8x16 text mode; the per-frame loop is
 * identical.
 *
 *   wcc -2 -ox -ms -zq -bt=dos -fo=textplay.obj textplayer.c
 *   wlink system dos name TEXTPLAY.EXE file textplay.obj
 * Defines: -dVIEW loop until key | -dBENCH time render | -dSTILL=<n> hold frame n
 */
#include <stdio.h>
#include <i86.h>
#include <conio.h>
#include <dos.h>
#include <string.h>

#define COLS   80
#define ROWS   25
#define CELLS  (COLS * ROWS)       /* 2000 */
#define TSEG   0xB800
#define PAGESZ 0x1000              /* bytes per text page */
#define PACE   5                   /* vsyncs per frame when playing (~14 fps) */

/* playback modes (declared by the file extension; see scan_movies) */
#define M_MONO   0                 /* *.MON 2000-byte 1-bit box frames, full box font */
#define M_SHADED 1                 /* *.SHD 4000-byte char+attr, half-intensity amber  */
#define M_CAPT   2                 /* *.CAP 4000-byte char+attr, HALF font + ROM text  */

static unsigned char font[256 * 16];   /* box glyphs == the LUT (mono/shaded: full 256) */
static unsigned char hfont[128 * 16];  /* CAPT: 128 box glyphs -> codes 128..255 (0..127 = ROM) */
static unsigned char frame[CELLS * 2];  /* up to a full text page: char+attr interleaved */

static void build_font(void)
{
    int n, r, brow;
    for (n = 0; n < 256; n++)
        for (r = 0; r < 16; r++) {
            brow = r >> 2;
            font[n * 16 + r] = (unsigned char)
                (((n >> (brow * 2)) & 1 ? 0xF0 : 0) |
                 ((n >> (brow * 2 + 1)) & 1 ? 0x0F : 0));
        }
}

/* CAPT half-font: 128 box glyphs for patterns 0..127. The inverse-video attribute
 * (0x70) reaches patterns 128..255 (complement), so these 128 glyphs cover all 256
 * box patterns -- leaving character codes 0..127 for the untouched ROM ASCII font, so
 * captions (real letters) and box-graphics coexist in one frame. */
static void build_hfont(void)
{
    int c, r, brow;
    for (c = 0; c < 128; c++)
        for (r = 0; r < 16; r++) {
            brow = r >> 2;
            hfont[c * 16 + r] = (unsigned char)
                (((c >> (brow * 2)) & 1 ? 0xF0 : 0) |
                 ((c >> (brow * 2 + 1)) & 1 ? 0x0F : 0));
        }
}

/* INT 10h AX=1110h: load user 8x16 font block 0, ES:BP=font, CX=256, BH=16 */
void load_font(unsigned seg, unsigned off);
#pragma aux load_font =          \
    "push bp"                    \
    "mov  es, ax"                \
    "mov  bp, dx"                \
    "mov  ax, 1110h"             \
    "mov  bx, 1000h"             \
    "mov  cx, 256"               \
    "xor  dx, dx"                \
    "int  10h"                   \
    "pop  bp"                    \
    parm [ax] [dx]               \
    modify [ax bx cx dx es];

/* CAPT: load 128 glyphs into char codes 128..255 (CX=128, DX=128 char offset). Codes
 * 0..127 keep the ROM font that set_mode(0x03) restored -> ASCII text stays live. */
void load_hfont(unsigned seg, unsigned off);
#pragma aux load_hfont =         \
    "push bp"                    \
    "mov  es, ax"                \
    "mov  bp, dx"                \
    "mov  ax, 1110h"             \
    "mov  bx, 1000h"             \
    "mov  cx, 128"               \
    "mov  dx, 128"               \
    "int  10h"                   \
    "pop  bp"                    \
    parm [ax] [dx]               \
    modify [ax bx cx dx es];

static void set_mode(unsigned m) { union REGS r; r.x.ax = m; int86(0x10, &r, &r); }

#ifdef CPQ
/* Real Portable III text path. The font lives in char-gen RAM, mapped into B800
   by port 23C6h bit 3 (seasip/John Elliott; verified on hardware via CALIB).
   Save the BIOS glyphs so the menu/prompt stay readable after playback. */
static unsigned char saved_font[256 * 16];
static void font_io(unsigned char *buf, int wr)
{
    unsigned char far *p = (unsigned char far *) MK_FP(0xB800, 0x0000);
    unsigned char v = (unsigned char) inp(0x23C6);
    int i;
    outp(0x23C6, v | 0x08);                /* map char-gen RAM in */
    for (i = 0; i < 256 * 16; i++) { if (wr) p[i] = buf[i]; else buf[i] = p[i]; }
    outp(0x23C6, v);                       /* back to text display */
}
/* CAPT on hardware: font[] = ROM glyphs (saved BIOS, codes 0..127) + box glyphs
   (codes 128..255), uploaded whole via the 23C6h path so ASCII text stays readable. */
static void compose_hfont(void)
{
    int i;
    build_hfont();
    for (i = 0; i < 128 * 16; i++) font[i] = saved_font[i];
    for (i = 0; i < 128 * 16; i++) font[128 * 16 + i] = hfont[i];
}
static void cpq_tick(void)                 /* pace via BIOS 18.2 Hz tick (no 3DA) */
{
    volatile unsigned long far *t = (volatile unsigned long far *) MK_FP(0x40, 0x6C);
    unsigned long s = *t;
    while (*t == s) ;                      /* volatile -> re-read (else -ox spins) */
}
#endif

static void dots8(void)          /* 8-dot character clock -> 640 wide, no 9th-col gap */
{
    outp(0x3C4, 0x01);
    outp(0x3C5, inp(0x3C5) | 0x01);
}

static void set_page(unsigned p) { union REGS r; r.h.ah = 5; r.h.al = (unsigned char) p; int86(0x10, &r, &r); }

/* Flip to a text page by pointing the CRTC start address straight at where we
   wrote it (B800 + page*PAGESZ). INT 10h AH=05h derived the display start from a
   different page size than our 0x1000 base, so every other page (page 1) showed
   shifted -> "shake". Setting the 6845 start address directly is exact and works
   on DOSBox and the real Compaq CGA-class CRTC alike. */
static void set_start(unsigned page)
{
    unsigned w = page * (PAGESZ >> 1);                         /* start in 2-byte cells */
    outp(0x3D4, 0x0C); outp(0x3D5, (unsigned char)(w >> 8));   /* start addr high */
    outp(0x3D4, 0x0D); outp(0x3D5, (unsigned char)(w & 0xFF)); /* start addr low  */
}

static void init_attrs(unsigned page)    /* attribute byte of every cell = 0x07 */
{
    unsigned char far *v = (unsigned char far *) MK_FP(TSEG, page * PAGESZ + 1);
    unsigned i;
    for (i = 0; i < CELLS; i++) v[i << 1] = 0x07;
}

static void show_frame(unsigned page)    /* char-only frame: 2000 char writes */
{
    unsigned char far *v = (unsigned char far *) MK_FP(TSEG, page * PAGESZ);
    unsigned i;
    for (i = 0; i < CELLS; i++) v[i << 1] = frame[i];
}

static void show_full(unsigned page)     /* shaded frame: full char+attr text page */
{
    unsigned char far *v = (unsigned char far *) MK_FP(TSEG, page * PAGESZ);
    unsigned i;
    for (i = 0; i < CELLS * 2; i++) v[i] = frame[i];
}

static void disable_blink(void)          /* free attribute bit 7 -> bright backgrounds */
{
    union REGS r;
    r.x.ax = 0x1003; r.x.bx = 0x0000;    /* INT 10h: blinking off / intensity on */
    int86(0x10, &r, &r);
}

static void vsync(void)
{
    while (inp(0x3DA) & 0x08) ;
    while (!(inp(0x3DA) & 0x08)) ;
}

static int keyhit(void)
{
    unsigned far *h = (unsigned far *) MK_FP(0x40, 0x1A);
    unsigned far *t = (unsigned far *) MK_FP(0x40, 0x1C);
    return *h != *t;
}

static unsigned long ticks(void) { return *(unsigned long far *) MK_FP(0x40, 0x6C); }

static volatile int g_spin = 0;

#define K_ESC 0x1B
#define K_SPC 0x20

static unsigned getkey(void)             /* blocking BIOS read: AH=scan, AL=ascii */
{
    union REGS r; r.h.ah = 0; int86(0x16, &r, &r); return r.x.ax;
}

static FILE *mv;                         /* the open movie */
static unsigned mv_count, mv_fbytes;
static int mv_mode;                      /* M_MONO | M_SHADED | M_CAPT */

/* open + parse PXM1 header. `mode`: M_MONO/M_SHADED/M_CAPT to force, or -1 = detect
   from the header. When forced, the header's frame_bytes MUST agree with the suffix-
   declared mode, else the file is REJECTED (no silent mode mismatch). */
static int open_movie(const char *name, int mode)
{
    unsigned char hdr[8];
    mv = fopen(name, "rb");
    if (!mv) return 0;
    if (fread(hdr, 1, 8, mv) != 8 ||
        hdr[0] != 'P' || hdr[1] != 'X' || hdr[2] != 'M' || hdr[3] != '1') {
        fclose(mv); return 0;
    }
    mv_count = (unsigned) hdr[4] | ((unsigned) hdr[5] << 8);
    mv_fbytes = (unsigned) hdr[6] | ((unsigned) hdr[7] << 8);
    if (mode < 0) {
        mv_mode = (mv_fbytes == CELLS * 2) ? M_SHADED : M_MONO;   /* size can't tell SHD/CAP apart */
    } else {
        mv_mode = mode;
        if (mv_fbytes != (unsigned) (mode == M_MONO ? CELLS : CELLS * 2)) { fclose(mv); return 0; }
    }
    return 1;
}

/* ---- movie library: scan C: for *.SHD (shaded), *.MON (mono), *.CAP (captioned) clips.
   The file EXTENSION declares the playback mode; the base name (e.g. MATRIX, DOOM) is
   free, so multiple variants in any mode coexist. ---- */
#define MAXMOV 20
static char mov_name[MAXMOV][13];
static char mov_mode[MAXMOV];

static int scan_ext(const char *pat, int mode, int n)
{
    struct find_t ff;
    unsigned rc = _dos_findfirst(pat, _A_NORMAL, &ff);
    while (rc == 0 && n < MAXMOV) {
        strcpy(mov_name[n], ff.name);
        mov_mode[n] = (char) mode;
        n++;
        rc = _dos_findnext(&ff);
    }
    return n;
}

static int scan_movies(void)
{
    int n = scan_ext("*.SHD", M_SHADED, 0);
    n = scan_ext("*.MON", M_MONO, n);
    return scan_ext("*.CAP", M_CAPT, n);
}

static char idx_key(int i) { return (i < 9) ? (char) ('1' + i) : (char) ('A' + (i - 9)); }

static void setup_display(void)          /* font + 8-dot + blink/attr for the movie mode */
{
    set_mode(0x0003);
#ifdef CPQ
    if (mv_mode == M_CAPT) {
        compose_hfont();                               /* font[] = ROM 0..127 + box 128..255 */
        font_io(font, 1);
        outp(0x23C6, inp(0x23C6) & ~0xE0);             /* normal intensity (text + box) */
        disable_blink();                               /* attrs 0x07/0x70: bit7 never set */
    } else {
        build_font();                                  /* full box glyphs (CAPT may have clobbered font[]) */
        font_io(font, 1);                              /* upload box glyphs via 23C6h */
        if (mv_mode == M_SHADED) {
            outp(0x23C6, (inp(0x23C6) & ~0xE0) | 0x80);/* 23C6h bits5-7=4: half-intensity */
            disable_blink();    /* bit7 must NOT blink: clip uses only {0x00,0x0F,0x07} but be safe */
        }
        else init_attrs(0);                            /* single page on the plasma */
    }
#else
    if (mv_mode == M_CAPT) {
        build_hfont();
        { unsigned char far *fp = (unsigned char far *) hfont;
          load_hfont(FP_SEG(fp), FP_OFF(fp)); }        /* box -> codes 128..255; ROM stays 0..127 */
        dots8();
        disable_blink();                               /* attrs come from the frame; bit7 never set */
    } else {
        { unsigned char far *fp = (unsigned char far *) font;
          load_font(FP_SEG(fp), FP_OFF(fp)); }
        dots8();
        if (mv_mode == M_SHADED) disable_blink();
        else { init_attrs(0); init_attrs(1); }
    }
#endif
}

/* play the open movie endlessly. SPACE pauses (SPACE resumes); ESC ends -> menu. */
static void play_movie(void)
{
    unsigned i;
    { unsigned far *h = (unsigned far *) MK_FP(0x40, 0x1A);
      unsigned far *t = (unsigned far *) MK_FP(0x40, 0x1C); *h = *t; }   /* flush */
#ifdef CPQ
    for (;;) {                               /* plasma: single page, BIOS-tick paced */
        fseek(mv, 8L, SEEK_SET);
        for (i = 0; i < mv_count; i++) {
            if (fread(frame, 1, mv_fbytes, mv) != mv_fbytes) break;
            cpq_tick();
            if (mv_mode != M_MONO) show_full(0); else show_frame(0);
            if (keyhit()) {
                unsigned k = getkey() & 0xFF;
                if (k == K_ESC) return;
                if (k == K_SPC)
                    for (;;) { unsigned k2 = getkey() & 0xFF;
                        if (k2 == K_SPC) break; if (k2 == K_ESC) return; }
            }
        }
    }
#else
  { unsigned j, page = 0;
    for (;;) {
        fseek(mv, 8L, SEEK_SET);
        for (i = 0; i < mv_count; i++) {
            if (fread(frame, 1, mv_fbytes, mv) != mv_fbytes) break;
            page ^= 1;
            if (mv_mode != M_MONO) show_full(page); else show_frame(page);  /* draw off-screen page */
            /* Arm the start address during ACTIVE display so the CRTC latches it at the
               NEXT retrace, then wait for that retrace so the flip has happened. */
            while (inp(0x3DA) & 0x08) ;            /* wait out any current retrace */
            set_start(page);                       /* arm flip (latches next retrace) */
            while (!(inp(0x3DA) & 0x08)) ;         /* retrace: flip is now live */
            for (j = 1; j < PACE; j++) vsync();    /* hold for pacing */
            if (keyhit()) {
                unsigned k = getkey() & 0xFF;
                if (k == K_ESC) return;                  /* end -> menu */
                if (k == K_SPC)                          /* pause */
                    for (;;) {
                        unsigned k2 = getkey() & 0xFF;
                        if (k2 == K_SPC) break;          /* resume */
                        if (k2 == K_ESC) return;         /* end -> menu */
                    }
            }
        }
    }
  }
#endif
}

/* ---- shade calibration screen (menu 'T') ----------------------------------
   Writes labelled solid bars straight to text page 0 so you can EYEBALL which
   attribute renders as which level and confirm the mapping (or report a swap)
   BEFORE we trust the shaded benchmark. Runs in the DEFAULT text mode (blink
   ENABLED) -- that is exactly why the bit-7 attribute BLINKS and is unusable as
   a 4th shade. The shaded clip itself uses only {0x00, 0x07, 0x0F}. */
static void cell(int row, int col, unsigned char ch, unsigned char attr)
{
    unsigned char far *v = (unsigned char far *) MK_FP(TSEG, 0);   /* page 0 */
    unsigned off = ((unsigned) row * COLS + col) << 1;
    v[off] = ch; v[off + 1] = attr;
}
static void text_at(int row, int col, const char *s, unsigned char attr)
{
    while (*s) cell(row, col++, (unsigned char) *s++, attr);
}
static void bar(int row, int col, int w, unsigned char attr)     /* solid swatch */
{
    int i;
    cell(row, col - 1, '[', 0x07);                                /* bracket so a */
    for (i = 0; i < w; i++) cell(row, col + i, 0xDB, attr);       /* BLACK bar is */
    cell(row, col + w, ']', 0x07);                                /* still locatable */
}

static void shade_test(void)
{
    set_mode(0x0003);                       /* normal text, BIOS font, BLINK ON */
#ifdef CPQ
    outp(0x23C6, inp(0x23C6) & ~0xE0);      /* normal intensity */
    font_io(saved_font, 1);                 /* readable BIOS glyphs */
#endif
    text_at(1, 3,  "S H A D E   C A L I B R A T I O N", 0x0F);
    text_at(2, 3,  "Read each bar. Does it match its label? ESC = back to menu.", 0x07);

    text_at(5, 3,  "THIS SHOULD BE  BLACK", 0x07);    bar(5, 32, 16, 0x00);
    text_at(5, 52, "(attr 00)", 0x08);
    text_at(7, 3,  "THIS SHOULD BE  MIDDLE", 0x07);   bar(7, 32, 16, 0x07);
    text_at(7, 52, "(attr 07)", 0x08);
    text_at(9, 3,  "THIS SHOULD BE  BRIGHT", 0x07);   bar(9, 32, 16, 0x0F);
    text_at(9, 52, "(attr 0F)", 0x08);
    text_at(11, 3, "THIS SHOULD BE  BLINKING", 0x07); bar(11, 32, 16, 0x87);
    text_at(11, 52, "(attr 87)", 0x08);

    text_at(15, 3, "all four candidates, low -> high:", 0x07);
    bar(16, 6, 8, 0x00);  text_at(17, 6,  "00", 0x08);
    bar(16, 18, 8, 0x08); text_at(17, 18, "08", 0x08);
    bar(16, 30, 8, 0x07); text_at(17, 30, "07", 0x08);
    bar(16, 42, 8, 0x0F); text_at(17, 42, "0F", 0x08);
    text_at(19, 3, "If MIDDLE/BRIGHT look swapped, or a different bar blinks,"
                   " tell me the right order.", 0x07);

    while ((getkey() & 0xFF) != K_ESC) ;
    set_mode(0x0003);
}

int main(void)
{
    build_font();
#ifdef CPQ
    font_io(saved_font, 0);              /* keep the BIOS glyphs for the menu */
#endif

#ifdef CAPSTILL   /* hold frame <n> of MATRIX.CAP on screen (visual font/caption check) */
    if (!open_movie("MATRIX.CAP", M_CAPT)) { printf("MATRIX.CAP missing or bad\n"); return 1; }
    setup_display();
    fseek(mv, 8L + (long) CAPSTILL * (long) mv_fbytes, SEEK_SET);
    fread(frame, 1, mv_fbytes, mv);
    show_full(0);
    set_page(0);
    while (!g_spin) ;
    fclose(mv);
    set_mode(0x0003);
    return 0;
#endif

#ifdef CAPPLAY    /* auto-play MATRIX.CAP (no menu) -- for a DOSBox demonstration recording */
    if (!open_movie("MATRIX.CAP", M_CAPT)) { printf("MATRIX.CAP missing or bad\n"); return 1; }
    setup_display();
    play_movie();            /* loops until ESC */
    fclose(mv);
    set_mode(0x0003);
    return 0;
#endif

#ifdef SHDPLAY    /* auto-play MATRIX.SHD (no menu) -- DOSBox shaded-playback demonstration */
    if (!open_movie("MATRIX.SHD", M_SHADED)) { printf("MATRIX.SHD missing or bad\n"); return 1; }
    setup_display();
    play_movie();
    fclose(mv);
    set_mode(0x0003);
    return 0;
#endif

#ifdef SHCPLAY    /* auto-play MATRIXC.SHD (shaded + baked box-pixel captions) */
    if (!open_movie("MATRIXC.SHD", M_SHADED)) { printf("MATRIXC.SHD missing or bad\n"); return 1; }
    setup_display();
    play_movie();
    fclose(mv);
    set_mode(0x0003);
    return 0;
#endif

#if defined(BENCH) || defined(STILL)
    if (!open_movie("MOVIE.BIN", -1)) { printf("MOVIE.BIN missing or bad\n"); return 1; }
    setup_display();
#ifdef BENCH
    {
        unsigned long start, frames = 0, el;
        fread(frame, 1, mv_fbytes, mv);
        start = ticks();
        while (ticks() - start < 73) { if (mv_mode != M_MONO) show_full(0); else show_frame(0); frames++; }
        el = ticks() - start;
        set_mode(0x0003);
        { FILE *r = fopen("RESULT.TXT", "w");
          if (r) { fprintf(r, "frames=%lu ticks=%lu\n", frames, el); fclose(r); } }
    }
#else   /* STILL */
    fseek(mv, 8L + (long) STILL * (long) mv_fbytes, SEEK_SET);
    fread(frame, 1, mv_fbytes, mv);
    if (mv_mode != M_MONO) show_full(0); else show_frame(0);
    set_page(0);
    while (!g_spin) ;
#endif
    fclose(mv);
    set_mode(0x0003);
    return 0;

#else   /* interactive selectable player -- dynamic menu from the C: movie library */
    for (;;) {
        unsigned k;
        int n, i, sel;
        set_mode(0x0003);
#ifdef CPQ
        outp(0x23C6, inp(0x23C6) & ~0xE0);   /* intensity mode -> normal for the menu */
        font_io(saved_font, 1);              /* BIOS glyphs back -> readable menu */
#endif
        n = scan_movies();
        printf("\r\n\r\n   B O X - P I X E L   P L A Y E R\r\n\r\n");
        if (n == 0) {
            printf("   no movies found (need *.SHD, *.MON or *.CAP on C:)\r\n"
                   "   press a key to quit\r\n");
            getkey(); set_mode(0x0003); return 0;
        }
        for (i = 0; i < n; i++)
            printf("      %c )  %-12s  %s\r\n", idx_key(i), mov_name[i],
                   mov_mode[i] == M_SHADED ? "[amber]" :
                   mov_mode[i] == M_CAPT   ? "[capt]"  : "[mono]");
        printf("      T )  shade calibration (verify black/middle/bright/blink)\r\n");
        printf("    ESC )  quit\r\n\r\n"
               "   while playing:  SPACE = pause/resume,  ESC = stop\r\n\r\n   > ");
        k = getkey() & 0xFF;
        if (k == K_ESC) { set_mode(0x0003); return 0; }
        if (k == 't' || k == 'T') { shade_test(); continue; }   /* calibration screen */
        sel = -1;
        if (k >= '1' && k <= '9') sel = (int) k - '1';
        else { unsigned u = (k >= 'a' && k <= 'z') ? k - 32 : k;
               if (u >= 'A' && u <= 'Z') sel = 9 + (int) (u - 'A'); }
        if (sel < 0 || sel >= n) continue;
        if (!open_movie(mov_name[sel], mov_mode[sel])) {
            printf("\r\n   %s: bad or mode/format mismatch - press a key\r\n",
                   mov_name[sel]); getkey(); continue;
        }
        setup_display();
        play_movie();                        /* returns on ESC -> back to menu */
        fclose(mv);
        set_page(0);
    }
#endif
}
