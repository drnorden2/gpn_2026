#ifndef __I_CPQ__
#define __I_CPQ__

#if defined(MODE_CPQ)

void CPQ_InitGraphics(void);
void I_ProcessPalette(byte *palette);
void I_SetPalette(int numpalette);
void I_FinishUpdate(void);

#endif

#endif
