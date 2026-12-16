/*
 * LED colour types: the order the strip wants its colour bytes in, and
 * whether it has a fourth (white) channel. Kept apart from main.c so the
 * mapping can be tested on a PC (tests/test_led_type.c).
 *
 * REG_LED_TYPE (0x0B):
 *   bits 0-2  colour order, as read along the wire:
 *             0 = GRB (WS2812, the default)  1 = RGB  2 = BRG
 *             3 = RBG  4 = GBR  5 = BGR      (6, 7 are treated as GRB)
 *   bit 3     RGBW: four bytes per LED (e.g. SK6812 RGBW), white last. The
 *             white part of a colour, min(r, g, b), moves to the W channel.
 *   bits 4-7  must be 0; a value with any of them set is treated as 0.
 *
 * Colours inside the firmware stay in struct cRGB (g, r, b); only the bytes
 * sent to the strip change.
 */
#ifndef LED_TYPE_H
#define LED_TYPE_H

#include <stdint.h>

#ifdef __AVR__
#define REG_LED_TYPE    i2c_reg[0x0B]   /* not in i2c/ (a submodule) */
#endif

#define LED_ORDER_MASK  0x07
#define LED_RGBW        0x08
#define LED_TYPE_MASK   0x0F
#define LED_N_ORDERS    6

/* For each order: which byte of a cRGB (0 = g, 1 = r, 2 = b) goes 1st, 2nd, 3rd */
#ifdef __AVR__
#include <avr/pgmspace.h>
#define LT_READ(p) pgm_read_byte(p)
#define LT_TABLE   PROGMEM
#else
#define LT_READ(p) (*(p))
#define LT_TABLE
#endif

static const uint8_t led_order_table[LED_N_ORDERS][3] LT_TABLE = {
    { 0, 1, 2 },   /* GRB */
    { 1, 0, 2 },   /* RGB */
    { 2, 1, 0 },   /* BRG */
    { 1, 2, 0 },   /* RBG */
    { 0, 2, 1 },   /* GBR */
    { 2, 0, 1 },   /* BGR */
};

/* A register value made safe: unknown bits or orders -> GRB, RGB only */
static inline uint8_t led_type_valid(uint8_t t)
{
    if (t & ~LED_TYPE_MASK) return 0;
    if ((t & LED_ORDER_MASK) >= LED_N_ORDERS) return t & LED_RGBW;
    return t;
}

/* Where each wire byte comes from, looked up once per frame */
struct led_map { uint8_t a, b, c, w; };

static inline void led_map_make(uint8_t type, struct led_map *m)
{
    const uint8_t *row;
    type = led_type_valid(type);
    row  = led_order_table[type & LED_ORDER_MASK];
    m->a = LT_READ(row);
    m->b = LT_READ(row + 1);
    m->c = LT_READ(row + 2);
    m->w = (type & LED_RGBW) ? 1 : 0;
}

/* px is (g, r, b); out gets the wire bytes. Returns how many (3 or 4). */
static inline uint8_t led_wire(const uint8_t *px, const struct led_map *m, uint8_t *out)
{
    if (m->w) {
        uint8_t g = px[0], r = px[1], b = px[2];
        uint8_t w = g < r ? g : r;
        if (b < w) w = b;
        uint8_t t[3] = { (uint8_t)(g - w), (uint8_t)(r - w), (uint8_t)(b - w) };
        out[0] = t[m->a]; out[1] = t[m->b]; out[2] = t[m->c]; out[3] = w;
        return 4;
    }
    out[0] = px[m->a]; out[1] = px[m->b]; out[2] = px[m->c];
    return 3;
}

#endif
