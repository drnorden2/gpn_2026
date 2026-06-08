/* BOXTEST.EXE -- isolates the box-font RENDER path from the network.
 * Same font + B800 write as BOXVIEW, but fills a known test pattern (every box
 * value 0..255 tiled). If this shows texture, font+render work and any black
 * screen in BOXVIEW is a receive problem -- not a render problem.
 *   wcc -2 -ox -ms -zq -bt=dos boxtest.c ; wlink ... (see build-test.sh)
 */
#include <i86.h>
#include <conio.h>

#define COLS 80
#define ROWS 25
#define CELLS (COLS*ROWS)
#define TSEG 0xB800

static unsigned char font[256*16];
static unsigned char frame[CELLS];

static void build_font(void){int n,r,b;for(n=0;n<256;n++)for(r=0;r<16;r++){b=r>>2;
    font[n*16+r]=(unsigned char)(((n>>(b*2))&1?0xF0:0)|((n>>(b*2+1))&1?0x0F:0));}}

void load_font(unsigned seg, unsigned off);
#pragma aux load_font = "push bp" "mov es,ax" "mov bp,dx" "mov ax,1110h" \
    "mov bx,1000h" "mov cx,256" "xor dx,dx" "int 10h" "pop bp" \
    parm [ax][dx] modify [ax bx cx dx es];

static void set_mode(unsigned m){union REGS r;r.x.ax=m;int86(0x10,&r,&r);}
static void dots8(void){outp(0x3C4,1);outp(0x3C5,inp(0x3C5)|1);}
static void init_attrs(void){unsigned char far*v=(unsigned char far*)MK_FP(TSEG,1);
    unsigned i;for(i=0;i<CELLS;i++)v[i<<1]=0x07;}
static void show(void){unsigned char far*v=(unsigned char far*)MK_FP(TSEG,0);
    unsigned i;for(i=0;i<CELLS;i++)v[i<<1]=frame[i];}

int main(void){
    unsigned i;
    build_font();
    set_mode(0x0003);
    {unsigned char far*fp=(unsigned char far*)font;load_font(FP_SEG(fp),FP_OFF(fp));}
    dots8();
    init_attrs();
    for(i=0;i<CELLS;i++) frame[i]=(unsigned char)(i & 0xFF);  /* tile 0..255 */
    show();
    { union REGS r; r.h.ah=0; int86(0x16,&r,&r); }  /* hard block for a key */
    set_mode(0x0003);
    return 0;
}
