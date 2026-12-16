/*
 * Frame buffer pixel formats (firmware 3.0+). Kept apart from main.c so the
 * unpacking can be tested on a PC (tests/test_fb.c).
 *
 * The buffer holds pixels in R, G, B order:
 *   FB_RGB888  3 bytes a pixel: R, G, B
 *   FB_RGB565  2 bytes a pixel, high byte first: RRRRRGGG GGGBBBBB
 *   FB_RGB444  3 bytes for two pixels: R0G0 B0R1 G1B1 (high nibble first)
 * Short channels are stretched to 8 bits by repeating their top bits, so
 * full on is 255 and off is 0 in every format.
 */
#ifndef FB_H
#define FB_H

#include <stdint.h>

#define FB_RGB888   0
#define FB_RGB565   1
#define FB_RGB444   2
#define FB_N_FMTS   3

/* How many LEDs fit in `size` bytes */
static inline uint16_t fb_capacity(uint8_t fmt, uint16_t size)
{
    if (fmt == FB_RGB565) return size / 2;
    if (fmt == FB_RGB444) return (uint16_t)((size / 3) * 2 + ((size % 3) >= 2 ? 1 : 0));
    return size / 3;
}

/*
 * Unpack pixel i into px (g, r, b: struct cRGB order). Called with i = 0, 1,
 * 2 ... in turn; *pp walks the buffer.
 */
static inline void fb_next(uint8_t fmt, const volatile uint8_t **pp, uint16_t i, uint8_t *px)
{
    const volatile uint8_t *p = *pp;
    uint8_t r, g, b;

    if (fmt == FB_RGB565) {
        uint8_t hi = p[0], lo = p[1];
        r = hi & 0xF8;              r |= r >> 5;
        g = (uint8_t)((hi << 5) | ((lo >> 3) & 0x1C));  g |= g >> 6;
        b = (uint8_t)(lo << 3);     b |= b >> 5;
        *pp = p + 2;
    } else if (fmt == FB_RGB444) {
        if (!(i & 1)) {
            r = p[0] >> 4;  g = p[0] & 0x0F;  b = p[1] >> 4;
        } else {
            r = p[1] & 0x0F;  g = p[2] >> 4;  b = p[2] & 0x0F;
            *pp = p + 3;
        }
        r |= r << 4;  g |= g << 4;  b |= b << 4;
    } else {
        r = p[0];  g = p[1];  b = p[2];
        *pp = p + 3;
    }
    px[0] = g;  px[1] = r;  px[2] = b;
}

#endif
