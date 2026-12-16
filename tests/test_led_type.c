/*
 * PC test of led_type.h: which wire byte each colour lands in, for every
 * colour order, RGB and RGBW. The same check as the X-mass lights'
 * test_colour_orders_match_the_driver: light one colour at full and look
 * where it comes out on the wire.
 *
 *   gcc -I.. -Wall -o /tmp/t test_led_type.c && /tmp/t      (from tests/)
 *   or: python3 tests/run_c_tests.py
 */
#include <stdio.h>
#include <string.h>
#include "led_type.h"

static int fails, checks;

static void expect(const char *what, const uint8_t *got, const uint8_t *want, uint8_t n)
{
    checks++;
    if (memcmp(got, want, n)) {
        fails++;
        printf("FAIL %s: got", what);
        for (uint8_t i = 0; i < n; i++) printf(" %d", got[i]);
        printf(", want");
        for (uint8_t i = 0; i < n; i++) printf(" %d", want[i]);
        printf("\n");
    }
}

/* Send logical (r, g, b) through type; return the wire bytes */
static uint8_t send(uint8_t type, uint8_t r, uint8_t g, uint8_t b, uint8_t *out)
{
    uint8_t px[3] = { g, r, b };      /* struct cRGB order */
    struct led_map m;
    led_map_make(type, &m);
    return led_wire(px, &m, out);
}

static const char *ORDERS[LED_N_ORDERS] = { "GRB", "RGB", "BRG", "RBG", "GBR", "BGR" };

int main(void)
{
    uint8_t out[4], want[4], n;
    char what[48];

    /* Every order: each colour at full lands where its letter is */
    for (uint8_t o = 0; o < LED_N_ORDERS; o++) {
        for (uint8_t c = 0; c < 3; c++) {          /* 0 = R, 1 = G, 2 = B */
            uint8_t v[3] = { 0, 0, 0 };
            v[c] = 255;
            n = send(o, v[0], v[1], v[2], out);
            for (uint8_t k = 0; k < 3; k++)
                want[k] = (ORDERS[o][k] == "RGB"[c]) ? 255 : 0;
            snprintf(what, sizeof what, "%s %c", ORDERS[o], "RGB"[c]);
            checks++; if (n != 3) { fails++; printf("FAIL %s: %d bytes\n", what, n); }
            expect(what, out, want, 3);
        }
    }

    /* A mixed colour keeps its values, only moved */
    n = send(1, 10, 20, 30, out);       /* RGB */
    expect("RGB mixed", out, (const uint8_t[]){ 10, 20, 30 }, 3);
    n = send(0, 10, 20, 30, out);       /* GRB, the WS2812 default */
    expect("GRB mixed", out, (const uint8_t[]){ 20, 10, 30 }, 3);
    n = send(5, 10, 20, 30, out);       /* BGR */
    expect("BGR mixed", out, (const uint8_t[]){ 30, 20, 10 }, 3);

    /* RGBW: four bytes, white last, the white part moved to W */
    n = send(LED_RGBW | 0, 255, 255, 255, out);
    checks++; if (n != 4) { fails++; printf("FAIL RGBW: %d bytes\n", n); }
    expect("GRBW white", out, (const uint8_t[]){ 0, 0, 0, 255 }, 4);
    send(LED_RGBW | 0, 255, 0, 0, out);
    expect("GRBW red", out, (const uint8_t[]){ 0, 255, 0, 0 }, 4);
    send(LED_RGBW | 1, 200, 120, 50, out);
    expect("RGBW warm", out, (const uint8_t[]){ 150, 70, 0, 50 }, 4);
    send(LED_RGBW | 5, 0, 0, 0, out);
    expect("BGRW black", out, (const uint8_t[]){ 0, 0, 0, 0 }, 4);

    /* Bad register values are made safe */
    checks += 5;
    if (led_type_valid(0xFF) != 0) { fails++; printf("FAIL 0xFF (erased EEPROM) -> GRB\n"); }
    if (led_type_valid(0x10) != 0) { fails++; printf("FAIL high bits -> GRB\n"); }
    if (led_type_valid(6) != 0) { fails++; printf("FAIL order 6 -> GRB\n"); }
    if (led_type_valid(LED_RGBW | 7) != LED_RGBW) { fails++; printf("FAIL RGBW order 7 -> GRBW\n"); }
    if (led_type_valid(LED_RGBW | 5) != (LED_RGBW | 5)) { fails++; printf("FAIL BGRW kept\n"); }
    send(7, 255, 0, 0, out);           /* unknown order sends as GRB */
    expect("order 7 red", out, (const uint8_t[]){ 0, 255, 0 }, 3);

    printf("%d checks, %d failed\n", checks, fails);
    return fails != 0;
}
