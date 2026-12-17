/*
 * NeoPixel I2C Slave — Space Unicorn firmware v3.0 (buffer-free streaming + frame buffer)
 *
 * Pin map (ATtiny85):
 *   PB0 (pin 5) : I2C SDA
 *   PB1 (pin 6) : Heartbeat LED  (slow blink = alive; brief flash = I2C data)
 *   PB2 (pin 7) : I2C SCL
 *   PB3 (pin 2) : NeoPixel data
 *   PB4 (pin 3) : User button    (active-low, internal pull-up)
 *   PB5 (pin 1) : RESET
 *
 * There is no per-LED RGB frame buffer. Each pixel's colour is computed on the
 * fly (see patterns.c) as the WS2812 signal is clocked out, so the number of
 * LEDs is limited by power and frame rate, not by the ATtiny85's 512 bytes of
 * RAM. See i2c/i2c_slave_defs.h for the register map.
 *
 * Persistence:
 *   - Writing CTRL_SAVE stores the current configuration to the ATtiny85's
 *     internal EEPROM.
 *   - On power-on the saved configuration is reloaded (or firmware defaults if
 *     none), and the REG_FALLBACK pattern runs so the badge lights up without
 *     needing the control app.
 *   - If no I2C write is seen for REG_IDLE_TO seconds, the firmware reverts to
 *     the REG_FALLBACK pattern.
 *   - Frame buffer (3.0): with CTRL_FB_EN the strip shows FB_SIZE bytes of
 *     pixels (RGB888/565/444, fb.h) written through the FB_DATA port. It
 *     overlays the palette, index buffer and pattern scratch; a frame is sent
 *     only when CTRL_SHOW is written, so it can arrive in several writes.
 *   - REG_LED_TYPE (colour order, RGBW) describes the strip, not the show: it
 *     is stored in EEPROM as soon as it is written, is loaded at power-on even
 *     with no saved configuration, and CTRL_RST leaves it alone.
 */

#include <util/delay.h>
#include <avr/io.h>
#include <avr/interrupt.h>
#include <avr/pgmspace.h>
#include <avr/eeprom.h>
#include <Light_WS2812/light_ws2812.h>
#include <i2c/i2c_slave_defs.h>
#include <i2c/i2c_machine.h>
#include "patterns.h"
#include "led_type.h"
#include "fb.h"

/* Firmware version, readable over I2C at REG_FW_MAJOR / REG_FW_MINOR.
 * Firmware older than 2.1 has no marker: both registers read 0x00. */
#define FW_MAJOR      3
#define FW_MINOR      1
#define REG_FW_MAJOR  i2c_reg[0x0E]
#define REG_FW_MINOR  i2c_reg[0x0F]
#define STR_(x)       #x
#define STR(x)        STR_(x)

/* The same version as text in flash, so an ISP read of the chip shows it */
const char fw_id[] PROGMEM __attribute__((used)) =
    "SpaceUnicorn fw " STR(FW_MAJOR) "." STR(FW_MINOR);

#define PIN_NEOPIXEL  PB3
#define PIN_HB_LED    PB1
#define PIN_BUTTON    PB4

/* Default primary colour in WS2812 G/R/B order: pure red */
static const uint8_t init_color[3] PROGMEM = { 0x00, 0xFF, 0x00 };

/* Default 16-colour user palette, G/R/B per entry. Slots 0/1 are overwritten
 * with the primary/secondary colours by do_reset(). */
static const uint8_t default_palette[PAL_ENTRIES][3] PROGMEM = {
    { 255, 255, 255 }, {   0,   0,   0 }, {   0, 255,   0 }, { 255,   0,   0 },
    {   0,   0, 255 }, { 255, 255,   0 }, { 255,   0, 255 }, {   0, 255, 255 },
    { 128, 255,   0 }, {   0, 128, 255 }, { 255,   0, 128 }, {   0, 255, 128 },
    {  64,  64,  64 }, { 128, 128, 128 }, { 192, 192, 192 }, { 200, 255, 100 },
};

/* The registers, then the rest of the frame buffer and the pattern scratch */
volatile uint8_t i2c_reg[I2C_N_REG + FB_EXTRA];

static struct pat_state pat;
static uint8_t  last_pal_sel;
static uint8_t  last_pattern;
static uint8_t  dirty;              /* a fresh frame needs streaming */
static uint8_t  fb_on;              /* the frame buffer was showing */

/* ------------------------------------------------------------------ */
/* Stack watch: RAM above the variables is painted at start; the lowest */
/* untouched part is how close the stack came (REG_STACK_FREE)          */
/* ------------------------------------------------------------------ */

#define STACK_PAINT 0xC5
extern uint8_t __heap_start;

static void stack_paint(void)
{
    uint8_t *p = &__heap_start;
    while (p < (uint8_t *)SP - 8)
        *p++ = STACK_PAINT;
}

static uint8_t stack_free(void)
{
    const uint8_t *p = &__heap_start;
    uint8_t n = 0;
    while (*p++ == STACK_PAINT && n < 255)
        n++;
    return n;
}

/* Set by Timer0 at ~30 Hz; drives animation timing and the inactivity counter */
static volatile uint8_t  tick_flag;
static volatile uint16_t idle_ticks;
static volatile uint8_t  flash_timer;
static volatile uint8_t  btn_event;

/* ------------------------------------------------------------------ */
/* EEPROM persistence                                                   */
/* ------------------------------------------------------------------ */

#define EE_MAGIC_ADDR 0
#define EE_MAGIC_VAL  0x5E
/* Config block: 0x01..0x11 mirrors the control/colour registers */
#define EE_CFG_BASE   1     /* PATTERN,SPEED,FALLBACK,NLEDS_LO,NLEDS_HI,NCOLS,
                             * IDLE_TO,PARAM1,PARAM2,PAL_SEL,GLB_G,GLB_R,GLB_B,
                             * SEC_G,SEC_R,SEC_B  (16 bytes) */
#define EE_CFG_LEN    16
#define EE_PAL_BASE   (EE_CFG_BASE + EE_CFG_LEN)   /* 17: 48 palette bytes */
#define EE_LED_TYPE   (EE_PAL_BASE + PAL_ENTRIES * 3)   /* 65: REG_LED_TYPE (2.2+) */

static uint8_t led_type_saved;      /* what EEPROM holds, to write only changes */

/* REG_LED_TYPE: made safe, and kept in EEPROM on its own (not by CTRL_SAVE) */
static void led_type_store(void)
{
    REG_LED_TYPE = led_type_valid(REG_LED_TYPE);
    if (REG_LED_TYPE != led_type_saved) {
        eeprom_update_byte((uint8_t *)EE_LED_TYPE, REG_LED_TYPE);
        led_type_saved = REG_LED_TYPE;
    }
}

/* At power-on: an erased byte (0xFF) or a bad value reads as 0 = GRB */
static void led_type_load(void)
{
    uint8_t t = eeprom_read_byte((uint8_t *)EE_LED_TYPE);
    led_type_saved = t;
    REG_LED_TYPE = led_type_valid(t);
}

static const uint8_t cfg_regs[EE_CFG_LEN] = {
    0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A,
    0x10, 0x11, 0x12, 0x13, 0x14, 0x15,
};

static void save_state(void)
{
    uint8_t i;
    for (i = 0; i < EE_CFG_LEN; i++)
        eeprom_update_byte((uint8_t *)(EE_CFG_BASE + i), i2c_reg[cfg_regs[i]]);
    for (i = 0; i < PAL_ENTRIES * 3; i++)
        eeprom_update_byte((uint8_t *)(EE_PAL_BASE + i), i2c_reg[PAL_BASE + i]);
    eeprom_update_byte((uint8_t *)EE_MAGIC_ADDR, EE_MAGIC_VAL);   /* validate last */
}

/* Returns non-zero if a valid saved configuration was loaded. */
static uint8_t load_state(void)
{
    uint8_t i;
    if (eeprom_read_byte((uint8_t *)EE_MAGIC_ADDR) != EE_MAGIC_VAL)
        return 0;
    for (i = 0; i < EE_CFG_LEN; i++)
        i2c_reg[cfg_regs[i]] = eeprom_read_byte((uint8_t *)(EE_CFG_BASE + i));
    for (i = 0; i < PAL_ENTRIES * 3; i++)
        i2c_reg[PAL_BASE + i] = eeprom_read_byte((uint8_t *)(EE_PAL_BASE + i));
    return 1;
}

/* ------------------------------------------------------------------ */
/* Timer0 ISR — heartbeat, button debounce, animation + idle timing     */
/* ------------------------------------------------------------------ */

ISR(TIMER0_OVF_vect)
{
    static uint8_t hb_div   = 0;
    static uint8_t btn_cnt  = 0;
    static uint8_t btn_held = 0;

    tick_flag = 1;
    if (idle_ticks < 0xFFFF)
        idle_ticks++;

    if (flash_timer) {
        flash_timer--;
        PORTB |= (1 << PIN_HB_LED);
    } else if (++hb_div >= 15) {
        hb_div = 0;
        PORTB ^= (1 << PIN_HB_LED);
    }

    /* User button — active low */
    if (!(PINB & (1 << PIN_BUTTON))) {
        if (btn_cnt < 255) btn_cnt++;
        if (btn_cnt == 3 && !btn_held) {
            btn_held  = 1;
            btn_event = 1;
        }
    } else {
        btn_cnt  = 0;
        btn_held = 0;
    }
}

static inline void hb_flash(void) { flash_timer = 6; }

/* ------------------------------------------------------------------ */
/* Configuration helpers                                                */
/* ------------------------------------------------------------------ */

static void init_default_palette(void)
{
    uint8_t i;
    for (i = 0; i < PAL_ENTRIES * 3; i++)
        i2c_reg[PAL_BASE + i] = pgm_read_byte(&default_palette[0][0] + i);
}

static void do_reset(void)
{
    REG_CTRL      = 0;
    REG_PATTERN   = PAT_SOLID;
    REG_SPEED     = 10;
    REG_FALLBACK  = PAT_RAINBOW;
    REG_N_LEDS_LO = 64;
    REG_N_LEDS_HI = 0;
    REG_N_COLS    = 8;
    REG_IDLE_TO   = 0;
    REG_PARAM1    = 1;
    REG_PARAM2    = 5;
    REG_PAL_SEL   = 0;

    REG_GLB_G = pgm_read_byte(init_color);
    REG_GLB_R = pgm_read_byte(init_color + 1);
    REG_GLB_B = pgm_read_byte(init_color + 2);
    REG_SEC_G = 0; REG_SEC_R = 0; REG_SEC_B = 0;

    init_default_palette();
    /* Slots 0 and 1 alias the primary / secondary colours */
    i2c_reg[PAL_BASE + 0] = REG_GLB_G;
    i2c_reg[PAL_BASE + 1] = REG_GLB_R;
    i2c_reg[PAL_BASE + 2] = REG_GLB_B;
    i2c_reg[PAL_BASE + 3] = REG_SEC_G;
    i2c_reg[PAL_BASE + 4] = REG_SEC_R;
    i2c_reg[PAL_BASE + 5] = REG_SEC_B;

    last_pal_sel = 0;
    pat_init(&pat);
}

static void apply_fallback(void)
{
    fb_on = 0;
    REG_PATTERN  = REG_FALLBACK;
    REG_CTRL     = CTRL_PAT_EN;
    last_pattern = REG_PATTERN;
    pat_init(&pat);
    dirty = 1;
}

/* ------------------------------------------------------------------ */
/* Buffer-free frame streaming                                          */
/* ------------------------------------------------------------------ */

/* LEDs the last frame lit: when N_LEDS shrinks, the LEDs past the new count
 * still hold their last colour, so the next frame sends them black (3.1). */
static uint16_t shown_n;

static inline uint16_t active_n_leds(void)
{
    uint16_t n = ((uint16_t)REG_N_LEDS_HI << 8) | REG_N_LEDS_LO;
    return n ? n : 64;
}

static void stream_frame(void)
{
    uint16_t n = active_n_leds();
    uint16_t i;
    uint8_t  sreg;
    uint8_t  wire[4], nw;
    struct led_map map;
    uint8_t  fb  = REG_CTRL & CTRL_FB_EN;
    uint8_t  fmt = REG_FB_FMT < FB_N_FMTS ? REG_FB_FMT : FB_RGB888;
    const volatile uint8_t *fp = &i2c_reg[FB_BASE];

    led_map_make(REG_LED_TYPE, &map);

    if (fb) {
        uint16_t cap = fb_capacity(fmt, FB_SIZE);
        if (n > cap)
            n = cap;
    } else if (REG_CTRL & CTRL_IDX_EN) {
        /* Index mode is bounded by the size of the packed index buffer */
        if (n > (uint16_t)(IDX_BYTES * 2))
            n = IDX_BYTES * 2;
    } else {
        pat_prep(&pat, n);
    }

    /* Interrupts off for the whole frame: the WS2812 stream must not be
     * interrupted, and ws2812_sendarray() restores SREG (so it will not
     * re-enable interrupts while we hold them off). */
    sreg = SREG;
    cli();

    for (i = 0; i < n; i++) {
        struct cRGB px;
        if (fb) {
            fb_next(fmt, &fp, i, (uint8_t *)&px);
        } else if (REG_CTRL & CTRL_IDX_EN) {
            uint8_t byte = i2c_reg[IDX_BASE + (i >> 1)];
            uint8_t idx  = (i & 1) ? (byte >> 4) : (byte & 0x0F);
            if (idx == 0) {
                /* Index 0 = blank/off, so an unpainted matrix reads as an empty
                 * canvas that matches the editor's blank cells. */
                px.g = 0; px.r = 0; px.b = 0;
            } else {
                uint8_t base = PAL_BASE + idx + (idx << 1);   /* PAL_BASE + idx*3 */
                px.g = i2c_reg[base];
                px.r = i2c_reg[base + 1];
                px.b = i2c_reg[base + 2];
            }
        } else {
            compute_led(&pat, i, n, &px);
        }
        nw = led_wire((uint8_t *)&px, &map, wire);
        ws2812_sendarray(wire, nw);
    }

    /* Black for the LEDs the count no longer reaches; n is at least 1, so nw
     * already holds this strip's bytes per LED (3, or 4 for RGBW) */
    if (shown_n > n) {
        wire[0] = wire[1] = wire[2] = wire[3] = 0;   /* nw: the last LED's */
        for (i = n; i < shown_n; i++)
            ws2812_sendarray(wire, nw);
    }
    shown_n = n;

    SREG = sreg;
    _delay_us(50);   /* latch */
}

/* ------------------------------------------------------------------ */
/* Main                                                                 */
/* ------------------------------------------------------------------ */

/* The read-only registers: put back after every write */
static inline void set_fw_version(void)
{
    REG_FW_MAJOR   = FW_MAJOR;
    REG_FW_MINOR   = FW_MINOR;
    REG_CAPS       = CAPS_LED_TYPE | CAPS_FB;
    REG_FB_SIZE_LO = (uint8_t)FB_SIZE;
    REG_FB_SIZE_HI = (uint8_t)(FB_SIZE >> 8);
    REG_STACK_FREE = stack_free();
}

/* One read of fw_id, so --gc-sections keeps the text in flash */
static void keep_fw_id(void)
{
    (void)pgm_read_byte(&fw_id[0]);
}

int main(void)
{
    stack_paint();
    DDRB  = (1 << PIN_NEOPIXEL) | (1 << PIN_HB_LED);
    PORTB = (1 << PIN_BUTTON);

    /* Timer0 overflow at 8 MHz / 1024 / 256 ≈ 30 Hz */
    TCCR0B = (1 << CS02) | (1 << CS00);
    TIMSK |= (1 << TOIE0);

    if (!load_state())
        do_reset();
    led_type_load();

    apply_fallback();      /* power on into the fallback effect */
    set_fw_version();
    keep_fw_id();

    i2c_init();
    sei();

    for (;;) {
        uint8_t changed = i2c_check_stop();

        if (changed) {
            idle_ticks = 0;
            hb_flash();
            set_fw_version();      /* read-only: undo any write to them */
            led_type_store();

            if (REG_CTRL & CTRL_RST) {
                do_reset();
                apply_fallback();
            } else {
                if (REG_CTRL & CTRL_SAVE) {
                    save_state();
                    REG_CTRL &= ~CTRL_SAVE;    /* acknowledge the save */
                }
                if (REG_PAL_SEL != last_pal_sel) {
                    load_palette(REG_PAL_SEL);
                    last_pal_sel = REG_PAL_SEL;
                }
                if (REG_PATTERN != last_pattern) {
                    last_pattern = REG_PATTERN;
                    if (!(REG_CTRL & CTRL_FB_EN))
                        pat_init(&pat);     /* else when FB mode ends */
                }
                /* FB mode: a frame may come in several writes, so send it
                 * only when asked (CTRL_SHOW, cleared here) */
                if (!(REG_CTRL & CTRL_FB_EN) || (REG_CTRL & CTRL_SHOW))
                    dirty = 1;
                REG_CTRL &= ~CTRL_SHOW;
            }
            if (fb_on && !(REG_CTRL & CTRL_FB_EN)) {
                pat_init(&pat);             /* the frame buffer covered its scratch */
                dirty = 1;
            }
            fb_on = REG_CTRL & CTRL_FB_EN;
        }

        /* User button: cycle to the next pattern */
        if (btn_event) {
            btn_event = 0;
            uint8_t next = REG_PATTERN + 1;
            if (next > PAT_MAX) next = PAT_SOLID;
            REG_PATTERN  = next;
            REG_CTRL     = CTRL_PAT_EN;
            fb_on        = 0;
            last_pattern = next;
            pat_init(&pat);
            idle_ticks = 0;
            dirty = 1;
        }

        /* Inactivity fallback */
        if (REG_IDLE_TO) {
            uint16_t ticks;
            cli(); ticks = idle_ticks; sei();
            if (ticks >= (uint16_t)REG_IDLE_TO * 30) {
                apply_fallback();
                cli(); idle_ticks = 0; sei();
            }
        }

        /* Advance the animation at ~30 Hz, subdivided by REG_SPEED */
        if (tick_flag) {
            tick_flag = 0;
            if ((REG_CTRL & (CTRL_PAT_EN | CTRL_FB_EN)) == CTRL_PAT_EN) {
                if (pat_tick(&pat, active_n_leds()) && pat_is_animated(REG_PATTERN))
                    dirty = 1;
            }
        }

        if (dirty) {
            stream_frame();
            dirty = 0;
        }
    }
}
