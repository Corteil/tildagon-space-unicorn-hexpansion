/*
 * PC test of fb.h: frame buffer pixel formats (firmware 3.0+). Packs
 * colours the way the app does (to the spec in fb.h, written out again
 * here) and checks fb_next() gives them back.
 *
 *   gcc -I. -Wall -o /tmp/test_fb tests/test_fb.c && /tmp/test_fb
 */
#include <stdio.h>
#include <stdint.h>
#include "fb.h"

static int fails, checks;

#define CHECK(cond, ...) do { checks++; if (!(cond)) { fails++; printf("FAIL " __VA_ARGS__); printf("\n"); } } while (0)

static uint8_t buf[400];

/* Pack n colours (r, g, b triples) into buf in fmt */
static void pack(uint8_t fmt, const uint8_t *rgb, uint16_t n)
{
    for (uint16_t i = 0; i < n; i++) {
        uint8_t r = rgb[3 * i], g = rgb[3 * i + 1], b = rgb[3 * i + 2];
        if (fmt == FB_RGB888) {
            buf[3 * i] = r; buf[3 * i + 1] = g; buf[3 * i + 2] = b;
        } else if (fmt == FB_RGB565) {
            uint16_t v = (uint16_t)((r >> 3) << 11 | (g >> 2) << 5 | (b >> 3));
            buf[2 * i] = v >> 8; buf[2 * i + 1] = v & 0xFF;
        } else {
            uint16_t k = (i / 2) * 3;
            r >>= 4; g >>= 4; b >>= 4;
            if (!(i & 1)) { buf[k] = r << 4 | g; buf[k + 1] = (buf[k + 1] & 0x0F) | b << 4; }
            else { buf[k + 1] = (buf[k + 1] & 0xF0) | r; buf[k + 2] = g << 4 | b; }
        }
    }
}

/* What a channel comes back as after fmt's bits */
static uint8_t expect(uint8_t fmt, int ch, uint8_t v)
{
    if (fmt == FB_RGB888) return v;
    if (fmt == FB_RGB444) return (v >> 4) * 17;
    int bits = (ch == 1) ? 6 : 5;          /* green gets 6 in 565 */
    uint8_t q = v >> (8 - bits);
    return (uint8_t)(q << (8 - bits) | q >> (2 * bits - 8));
}

static const char *NAMES[3] = { "888", "565", "444" };

static void run(uint8_t fmt, const uint8_t *rgb, uint16_t n, const char *what)
{
    uint8_t px[3];
    pack(fmt, rgb, n);
    const volatile uint8_t *p = buf;
    for (uint16_t i = 0; i < n; i++) {
        fb_next(fmt, &p, i, px);
        uint8_t r = px[1], g = px[0], b = px[2];
        CHECK(r == expect(fmt, 0, rgb[3 * i]) && g == expect(fmt, 1, rgb[3 * i + 1]) &&
              b == expect(fmt, 2, rgb[3 * i + 2]),
              "%s %s LED %d: got %d,%d,%d from %d,%d,%d", NAMES[fmt], what, i, r, g, b,
              rgb[3 * i], rgb[3 * i + 1], rgb[3 * i + 2]);
    }
}

int main(void)
{
    static uint8_t rgb[3 * 120];
    uint32_t seed = 12345;

    for (uint8_t fmt = 0; fmt < FB_N_FMTS; fmt++) {
        /* Full on is 255 and off is 0 in every format */
        uint8_t edge[] = { 255, 255, 255, 0, 0, 0, 255, 0, 0, 0, 255, 0, 0, 0, 255 };
        run(fmt, edge, 5, "edges");
        uint8_t px[3];
        pack(fmt, edge, 5);
        const volatile uint8_t *p = buf;
        fb_next(fmt, &p, 0, px);
        CHECK(px[0] == 255 && px[1] == 255 && px[2] == 255, "%s white is 255", NAMES[fmt]);
        /* Random colours, even and odd counts (444 packs two LEDs in 3 bytes) */
        for (int k = 0; k < 3 * 120; k++) {
            seed = seed * 1103515245u + 12345u;
            rgb[k] = (uint8_t)(seed >> 16);
        }
        run(fmt, rgb, 120, "random");
        run(fmt, rgb, 7, "odd count");
        /* Every step of every channel */
        for (int v = 0; v < 256; v++) {
            rgb[3 * (v % 100)] = (uint8_t)v; rgb[3 * (v % 100) + 1] = (uint8_t)(255 - v);
            rgb[3 * (v % 100) + 2] = (uint8_t)(v * 7);
            if (v % 100 == 99 || v == 255) run(fmt, rgb, v % 100 + 1, "ramp");
        }
    }

    /* 565 keeps 6 bits of green: 0x04 steps are told apart */
    {
        uint8_t two[] = { 0, 0x04, 0, 0, 0x08, 0 };
        uint8_t a[3], b[3];
        pack(FB_RGB565, two, 2);
        const volatile uint8_t *p = buf;
        fb_next(FB_RGB565, &p, 0, a);
        fb_next(FB_RGB565, &p, 1, b);
        CHECK(a[0] != b[0], "565 green steps");
    }

    /* Capacity for the 352-byte buffer, and odd sizes for 444 */
    CHECK(fb_capacity(FB_RGB888, 352) == 117, "888 cap %d", fb_capacity(FB_RGB888, 352));
    CHECK(fb_capacity(FB_RGB565, 352) == 176, "565 cap %d", fb_capacity(FB_RGB565, 352));
    CHECK(fb_capacity(FB_RGB444, 352) == 234, "444 cap %d", fb_capacity(FB_RGB444, 352));
    for (uint16_t size = 0; size < 40; size++) {
        uint16_t n = fb_capacity(FB_RGB444, size);
        CHECK((3 * n + 1) / 2 <= size && (3 * (n + 1) + 1) / 2 > size, "444 cap for %d bytes = %d", size, n);
    }

    printf("%d checks, %d failed\n", checks, fails);
    return fails != 0;
}
