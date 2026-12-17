# 🦄 Space Unicorn — EMF 2026 Hexpansion

A WS2812 NeoPixel hexpansion for the EMF Tildagon badge. An ATtiny85 setup as an I²C client
drives the LEDs with animated patterns, predefined colour palettes and a user
button for live pattern cycling. Settings can be saved to the ATtiny85's
internal EEPROM so the badge lights up on its own, without the control app.
This repository holds the firmware and the KiCad hardware design.

| Front | Rear |
|:-----:|:----:|
| ![Space Unicorn PCB — front](hardware/renders/hexpansion6.png) | ![Space Unicorn PCB — rear](hardware/renders/hexpansion6-rear.png) |

---

## Project links

The Space Unicorn is an EMF 2026 hexpansion — an ATtiny85 driving WS2812
NeoPixels, controlled over I²C from a Tildagon badge.

- 🦄 **Tildagon control app** — drive patterns, palettes, colour and speed from
  the badge: <https://github.com/Corteil/tildagon-space-unicorn>
- 📟 **This repo** — firmware (root) and the KiCad PCB design
  ([`hardware/`](hardware/)).
- 📇 **EMF hexpansion registry** — VID `0x1969` / PID `0x5355`, for OTA firmware:
  <https://github.com/emfcamp/hexpansion-firmwares/tree/main/0x1969/0x5355>
  (that is the badge app on the hexpansion's EEPROM; the ATtiny's firmware isn't updated over the
  air)
- 🗺️ **Plans** — [`plans/I2C_BOOTLOADER.md`](plans/I2C_BOOTLOADER.md): firmware updates through
  the badge slot, after a one-time install. The app repo's `HANDOVER.md` has where things stand.

---

## Hardware

The full KiCad design (schematic, board, footprint libraries, gerbers and
renders) is in [`hardware/`](hardware/).

ATtiny85 pin assignments:

| Pin | Port     | Function                                      |
|-----|----------|-----------------------------------------------|
| 1   | PB5/RESET| Reset button                                  |
| 2   | PB3      | NeoPixel data output                          |
| 3   | PB4      | User button (active-low, internal pull-up)    |
| 4   | GND      |                                               |
| 5   | PB0      | I2C SDA                                       |
| 6   | PB1      | Heartbeat LED (1 Hz blink; flashes on I2C data)|
| 7   | PB2      | I2C SCL                                       |
| 8   | VCC      |                                               |

### Circuit

```
                        ^ VCC
                        |
    +--------+----------+----------+-----+-------+
    |        |                     |     |       |
    |       |"| 10k                |     |       |
    |       |_|                   |"| 10k |"| 10k
    |        |   +--ATtiny85--+   |_|   |_|
    |        +---| Reset  Vcc |----+     |
    |            |            |          |
  _____ 0.1u     |        SCL |----------+-------<> SCL
  _____  ,-------| GND    SDA |------------------<> SDA
    |    |       +------------+
    |    v GND
    |
    +---------------------------------------------------> NeoPixel Data (PB3)
    |
    +--[ button ]-- GND                                   User button (PB4)
    |
    +--[ LED ]--[ 330R ]-- GND                            Heartbeat LED (PB1)
```

Pull-ups: 10 kΩ on SCL, SDA and RESET to VCC.

---

## Building

Requires `avr-gcc`, `avr-libc`, and `avrdude`.

```bash
sudo apt install gcc-avr avr-libc binutils-avr avrdude

git clone --recurse-submodules https://github.com/Corteil/tildagon-space-unicorn-hexpansion
cd tildagon-space-unicorn-hexpansion

make fuses  # MUST be run once on any new or replacement chip
make        # build and flash
```

**Flashing while the Space Unicorn is in a badge:** the ISP pins are the I²C pins, so hold the badge
in the REPL first (`mpremote exec "import time; time.sleep(90)"`), or verify fails at random bytes;
reset the badge afterwards. Flashing erases the ATtiny's EEPROM (EESAVE is off): set N_LEDS and
the fallback again and SAVE. Planned: flashing from a badge with the SWD Programmer app's ISP mode.

The default programmer is **Atmel-ICE (ISP)**. To use a different programmer
edit the top of `Makefile`:

```makefile
AVRDUDE_PROGRAMMER = usbasp     # or linuxspi, avrisp2, usbtiny, ...
AVRDUDE_PORT       = usb
```

Build artifacts (`main.hex`, `main.elf`) are not tracked in the repository —
always build from source so the hex matches the current code.

### Fuses — required on every fresh chip

> **Important:** ATtiny85 chips ship from the factory with `CKDIV8` programmed,
> running the CPU at 1 MHz. The WS2812 driver requires exactly 8 MHz. With the
> wrong clock the NeoPixels will be **stuck solid white** and the button will be
> unresponsive.
>
> Run `make fuses` once whenever fitting a new or replacement chip. This sets
> `LFUSE=0xE2` (8 MHz internal RC, no divider) and is safe to re-run on a
> chip that is already correctly programmed.

---

## Flash and RAM usage

| Section | Used    | Available |
|---------|---------|-----------|
| Flash   | 4244 B  | 8192 B    |
| RAM     | 418 B   | 512 B     |

Firmware 3.1, built with `build.sh`'s options (the Makefile's give a larger build). The RAM figure includes
the 384-byte register file and frame buffer; the 94 bytes left are the stack. The deepest call chain is about 57
bytes, and `STACK_FREE` (0x1C) reports what the chip has really left (39 bytes
never touched on the dev board with 3.0).

---

## I2C Protocol

**Slave address: 0x40** (hardcoded in `i2c/i2c_slave_defs.h`)

The full 8-bit register space (0x00–0xFF) is addressable.

Write transaction:

| Start | Addr (0x40) | Register | Data bytes… | Stop |

Read transaction:

| Start | Addr (0x40) | Register | Restart | Addr (0x41) | Data bytes… | Stop |

The register address auto-increments after each byte, so multi-byte reads and
writes are supported in a single transaction.

**LED values are updated only after a STOP condition is received.** Patterns
and the index buffer have no per-LED frame buffer — each pixel is computed on
the fly as the WS2812 stream is clocked out, so LED count is limited by power
and frame rate, not by RAM. From firmware 3.0 there is also an optional
full-colour frame buffer (see below), which shows only when `CTRL_SHOW` is
written.

`FB_DATA` (0x19) is a **data port**: bytes written to it go to the frame buffer
and the register address stays at 0x19, so a whole frame can follow one
register byte.

---

## Register Map

| Address     | Name           | Description                                    | Reset |
|-------------|----------------|-------------------------------------------------|-------|
| 0x00        | **CTRL**       | Control register                                | 0x00  |
| 0x01        | **PATTERN**    | Pattern ID (0–10, see table below)              | 0x01  |
| 0x02        | **SPEED**      | Ticks per animation frame (1=fast, 255=slow)    | 0x0A  |
| 0x03        | **FALLBACK**   | Pattern ID run on boot / after an idle timeout  | 0x07  |
| 0x04        | **N_LEDS_LO**  | Active LED count, low byte (3.1+: LEDs dropped by a smaller count go dark) | 0x40  |
| 0x05        | **N_LEDS_HI**  | Active LED count, high byte                     | 0x00  |
| 0x06        | **N_COLS**     | Matrix columns for RAINBOW_MTX (0 ⇒ 8)          | 0x08  |
| 0x07        | **IDLE_TO**    | Inactivity timeout in seconds before reverting to FALLBACK (0=off) | 0x00 |
| 0x08        | **PARAM1**     | Pattern-specific parameter                      | 0x01  |
| 0x09        | **PARAM2**     | Pattern-specific parameter                      | 0x05  |
| 0x0A        | **PAL_SEL**    | Palette selector (0=user, 1–7=predefined)       | 0x00  |
| 0x0B        | **LED_TYPE**   | Colour order + RGBW (2.2+, see below; kept by RST, stored at once) | 0x00 (GRB) |
| 0x0D        | **CAPS**       | What the firmware does (read-only, 3.0+): bit 0 LED_TYPE, bit 1 frame buffer | 0x03 |
| 0x0E        | **FW_MAJOR**   | Firmware version, major (read-only)             | 0x03  |
| 0x0F        | **FW_MINOR**   | Firmware version, minor (read-only)             | 0x01  |
| 0x10        | **GLB_G**      | Primary colour — green                          | 0x00  |
| 0x11        | **GLB_R**      | Primary colour — red                            | 0xFF  |
| 0x12        | **GLB_B**      | Primary colour — blue                           | 0x00  |
| 0x13        | **SEC_G**      | Secondary colour — green                        | 0x00  |
| 0x14        | **SEC_R**      | Secondary colour — red                          | 0x00  |
| 0x15        | **SEC_B**      | Secondary colour — blue                         | 0x00  |
| 0x16        | **FB_FMT**     | Frame buffer format: 0 RGB888, 1 RGB565, 2 RGB444 (3.0+) | 0x00 |
| 0x17–0x18   | **FB_PTR**     | Frame buffer byte pointer, low byte first (3.0+) | 0x0000 |
| 0x19        | **FB_DATA**    | Data port: reads and writes `fb[ptr++]`, address doesn't move (3.0+) | — |
| 0x1A–0x1B   | **FB_SIZE**    | Frame buffer bytes, read-only (3.0+)            | 352   |
| 0x1C        | **STACK_FREE** | Least free stack seen, bytes, read-only (3.0+)  | —     |
| 0x20–0x4F   | **PALETTE[0–15]** | 16-entry user colour palette, 3 bytes (G,R,B) each | 0x00 |
| 0x50–0xFF   | **INDEX[0–351]**  | Packed 4-bit palette-index buffer for matrix mode (see below) | 0x00 |

`N_LEDS_LO`/`N_LEDS_HI` form a 16-bit active LED count (little-endian); a
value of 0 is treated as 64. `PATTERN`, `SPEED`, `PARAM1`/`PARAM2` and colours
are unchanged in meaning from earlier firmware, but have moved address.

> Colour registers are G, R, B, the WS2812's own order. From firmware 2.2 the bytes
> on the wire follow `LED_TYPE`, so other strips work without changing anything else.

---

## LED Type (0x0B, firmware 2.2+)

Which colour order the strip reads, and whether it has a white channel:

| Bits | Meaning |
|------|---------|
| 0–2  | Colour order along the wire: **0 = GRB** (WS2812, default), 1 = RGB, 2 = BRG, 3 = RBG, 4 = GBR, 5 = BGR |
| 3    | **RGBW**: four bytes per LED (e.g. SK6812 RGBW), white last. The white part of a colour, min(R, G, B), moves to the W channel. |
| 4–7  | Must be 0 |

A value the firmware doesn't know (order 6 or 7, or bits 4–7 set) is made safe
(GRB, keeping the RGBW bit if the order was bad). `LED_TYPE` describes the strip,
not the show, so it is stored in the ATtiny's EEPROM (byte 65) as soon as it is
written, loaded at power-on even with no saved configuration, and left alone by
`RST`. Every pattern, palette, Direct mode and the boot fallback use it.

The mapping lives in [`led_type.h`](led_type.h). `tests/test_led_type.c` checks it
on a PC: one colour at full for each order lands on the byte its letter is on
(the same check as the X-mass lights' colour order test), mixed colours, RGBW and
bad values:

```bash
gcc -I. -Wall -o /tmp/test_led_type tests/test_led_type.c && /tmp/test_led_type
```

To find a strip's order, the app's **LED Type** tile has **Set colours**: the
strip lights one wire byte at a time and asks which colour is seen; two answers
give the order.

---

## Frame Buffer (firmware 3.0+)

Full colour, pixel by pixel. The buffer is `FB_SIZE` (352) bytes: it starts at
the palette (0x20), runs through the index buffer and on past the register
file into RAM that the Retro Blink and Twinkle patterns use as scratch. So
**while it shows, the palette and index buffer hold pixels**: write them back
after leaving it. The pattern scratch is cleared when the frame buffer stops.

| Format (`FB_FMT`) | Bytes | Layout | Up to |
|-------------------|-------|--------|-------|
| 0 **RGB888** | 3 a pixel | R, G, B | 117 LEDs |
| 1 **RGB565** | 2 a pixel | `RRRRRGGG GGGBBBBB`, high byte first | 176 LEDs |
| 2 **RGB444** | 3 for two | `R0G0 B0R1 G1B1`, high nibble first | 234 LEDs |

Short channels are stretched to 8 bits by repeating their top bits (full on is
255 in every format). `LED_TYPE` still applies on the way out, so RGBW and
other orders work too. The unpacking is in [`fb.h`](fb.h); `tests/test_fb.c`
checks it on a PC.

**Sending a frame:**

1. One write from `FB_FMT` (0x16): the format, pointer low, pointer high, then
   pixel bytes. The byte after the pointer lands on the data port, so the rest
   of the write goes into the buffer.
2. For a longer frame, more writes from `FB_PTR` (0x17): pointer, then pixels.
   Keep each write to about 200 bytes (14 ms on the badge's shared bus).
3. Write `CTRL = FB_EN | SHOW` (0x60). The strip is sent once, `SHOW` clears
   itself and `FB_EN` stays. Without `SHOW`, writes in FB mode don't touch the
   strip, so a frame never shows half-finished.

Writes past the end of the buffer are dropped (the pointer still counts).
Reading `FB_DATA` returns `fb[ptr++]`, 0 past the end.

On the badge (133 kHz I2C, whole `write()` in MicroPython, rainbow frames):
8 LEDs 3.1 ms, 64 LEDs 15.5 ms, 117 LEDs 27.9 ms (RGB888), 176 LEDs 36.2 ms
(RGB565), 234 LEDs 33.6 ms (RGB444). The 16-colour index path takes 4.7, 19.1,
32.2, 52.8 and 72.3 ms for the same frames.

---

## Firmware Version (0x0E, 0x0F)

From firmware 2.1, `FW_MAJOR` and `FW_MINOR` hold the firmware version (2.2 adds `LED_TYPE`; 3.0 adds the frame buffer and `CAPS`). They
are read-only: the firmware puts the values back after every I2C write.
Firmware 2.0 and older has no marker, so both read `0x00`.

The flash also holds the text `SpaceUnicorn fw 3.1`, so an ISP read of a chip
shows its version. Images of older firmware read from real chips are in
[`firmware-old/`](firmware-old/).

---

## CTRL Register (0x00)

| Bit | Name       | Description |
|-----|------------|-------------|
| 0   | **RST**    | Write 1 to reset all registers to defaults. Auto-clears. |
| 1   | **GLB**    | Write 1 to display the primary colour (GLB_G/R/B) on all LEDs. |
| 2   | **PAT_EN** | Write 1 to enable the pattern animation engine. |
| 3   | **IDX_EN** | Write 1 to stream LED colours from the packed index buffer (0x50–0xFF) instead of a pattern. |
| 4   | **SAVE**   | Write 1 to persist the current configuration to EEPROM. Auto-clears once saved. |
| 5   | **FB_EN**  | Show the frame buffer (3.0+). Takes priority over IDX_EN and patterns. |
| 6   | **SHOW**   | With FB_EN: send the frame now. Auto-clears. (3.0+) |
| 7   | —          | Reserved, read as 0. |

---

## Patterns (REG_PATTERN, 0x01)

| ID | Name            | Description                                                   | Uses |
|----|-----------------|---------------------------------------------------------------|------|
| 0  | OFF             | All LEDs off                                                  | —           |
| 1  | SOLID           | All LEDs show primary colour                                  | —           |
| 2  | CHASE           | Scrolling comet; tail dims by right-shift, capped at 1/128    | PARAM1 = tail length |
| 3  | BLINK           | All LEDs toggle between primary and off                       | —           |
| 4  | ALTERNATE       | Even LEDs = primary, odd = secondary; swaps each frame        | —           |
| 5  | WIPE            | Fill left→right one LED per frame, then clear                 | —           |
| 6  | TWINKLE         | Independently-timed sparkles fade in/out at random LEDs       | PARAM1 = number of simultaneous sparkles (max 8) |
| 7  | RAINBOW         | Full hue wheel cycling across the strip                       | PARAM2 = hue step per LED |
| 8  | RAINBOW_MTX     | Diagonal rainbow on an N_COLS-wide grid, rotates over time     | PARAM1 bit 0 = serpentine wiring |
| 9  | RETRO_BLINK     | Random LEDs toggle independently (50s computer effect); state kept for the first 512 LEDs only | PARAM1 = LEDs toggled per frame (max 8) |
| 10 | LARSON          | Cylon/KITT scanner; bright eye bounces end-to-end, tail dims same as CHASE | PARAM1 = tail length |

Enable a pattern by writing PAT_EN to CTRL and the ID to PATTERN. The user
button (PB4) also cycles through patterns 1–10 with a single press.

---

## Predefined Palettes (REG_PAL_SEL, 0x0A)

Writing a palette ID loads predefined primary and secondary colours from flash
(PROGMEM) into GLB and SEC registers. Writing 0 keeps the current user colours.

| ID | Name    | Primary (G R B)   | Secondary (G R B) |
|----|---------|-------------------|-------------------|
| 0  | USER    | *(unchanged)*     | *(unchanged)*     |
| 1  | FIRE    | 100, 255, 0       | 0, 128, 0         |
| 2  | OCEAN   | 255, 0, 255       | 0, 0, 64          |
| 3  | FOREST  | 200, 50, 0        | 48, 10, 0         |
| 4  | PARTY   | 0, 255, 0         | 0, 0, 255         |
| 5  | MONO_W  | 255, 255, 255     | 32, 32, 32        |
| 6  | RAINBOW | 0, 255, 0         | 0, 0, 255         |
| 7  | HEAT    | 0, 255, 0         | 200, 255, 0       |

---

## User Palette and Index Buffer (matrix mode)

Setting `CTRL_IDX_EN` switches LED output from the pattern engine to a
directly-addressable canvas, driven by two blocks:

- **`PALETTE[0–15]`** (0x20–0x4F) — 16 user-defined colours, 3 bytes (G, R, B)
  each. On reset, entries 0 and 1 are set to the primary/secondary colours;
  all 16 entries can be freely overwritten over I2C.
- **`INDEX[0–351]`** (0x50–0xFF) — one 4-bit palette index per LED, two LEDs
  packed per byte (LED *n*'s index is the low nibble of byte `n/2` if *n* is
  even, the high nibble if odd). Index **0 always renders as off/blank**,
  regardless of palette contents; indices 1–15 select `PALETTE[1]`…`PALETTE[15]`.

Index mode is bounded by the size of the index buffer: 176 bytes × 2 LEDs per
byte = **352 LEDs maximum**, irrespective of `N_LEDS`.

---

## Persistence, Fallback and Idle Timeout

- **Save**: writing `CTRL_SAVE` copies the control/colour registers and the
  16-entry user palette into the ATtiny85's internal EEPROM. The bit
  auto-clears once the save completes.
- **Boot**: on power-up, a valid saved configuration is reloaded; otherwise
  firmware defaults are used. The badge then runs the `FALLBACK` pattern
  immediately, so it lights up without the control app.
- **Idle timeout**: if `IDLE_TO` is non-zero and no I2C write is seen for that
  many seconds, the firmware reverts to the `FALLBACK` pattern.

---

## Heartbeat LED (PB1)

The LED on PB1 serves two purposes:

- **Heartbeat**: slow blink while the firmware is running, driven by Timer0 ISR.
- **Data activity**: overrides the heartbeat with a brief solid-on flash each
  time an I2C STOP condition is received.

---

## Testing

`test_registers.py` is a test tool for a Raspberry Pi, a Pi Pico (MicroPython) or a
Tildagon badge that verifies all registers over I2C.

**Raspberry Pi (Linux):**
```bash
sudo apt install python3-smbus2
python3 test_registers.py
```

**Pi Pico (MicroPython):**
```
# Copy test_registers.py to the Pico, then run from the REPL or Thonny.
# Edit MP_PIN_SDA / MP_PIN_SCL at the top of the file to match your wiring.
mpremote run test_registers.py
```

**Tildagon badge** (Space Unicorn in any hexpansion port):
```bash
mpremote run test_registers.py
```
On a badge the tool finds the Space Unicorn by scanning ports 1–6 (or set
`BADGE_PORT`), runs every test and a register dump without the menu, then puts
back the settings it found and saves them, since the save test overwrites the
ATtiny's EEPROM. `LED_TYPE` is tested too (on 2.2+) and put back as it was, and
the frame buffer on 3.0+ (data port, read back, formats, SHOW, stack room).
Firmware 3.0: 164 tests pass. 3.1 (LEDs past a smaller N_LEDS go dark): not run yet.

The pixel formats and colour orders also have PC tests:

```bash
gcc -I. -Wall -o /tmp/test_fb tests/test_fb.c && /tmp/test_fb
gcc -I. -Wall -o /tmp/test_led_type tests/test_led_type.c && /tmp/test_led_type
```

On a Pi or a Pico the tool provides an interactive menu for running automated
register tests and live control of patterns, palettes, colours, and individual LEDs.

---

## Acknowledgements

This firmware extends
[neopixel_i2c](https://github.com/usedbytes/neopixel_i2c) by
**Brian Starkey (usedbytes)**, which provides the USI I2C slave implementation
and the original WS2812 driving code. The WinAVR Makefile was written by
**Eric B. Weddington, Jörg Wunsch et al.** and modified by **Elliot Williams**.
The [light_ws2812](https://github.com/cpldcpu/light_ws2812) library by
**cpldcpu** is used for WS2812 output.

---

---

# Original README — neopixel_i2c (picopixel)

> The following is the original README from the upstream neopixel_i2c project
> by Brian Starkey (usedbytes), preserved for reference.

This is an AVR-based neopixel driver. It accepts commands over i2c to drive a
a number of ws2812 LED pixels.

The code on the master branch is set up for an Attiny85, with the LEDs on PB3,
using an usbasp programmer. The fuses should be set to use 8 MHz internal
oscillator, **no divider**

## How many LEDs?
The number of LEDs is currently hardcoded in the firmware. The maximum number
depends on the amount of RAM available on your AVR.
An Attiny45 should be able to drive 82 LEDs, and an Attiny85, 167.

## Circuit

Suggested circuit.

```
                            ^ VCC
                            |
    +--------+--------------+-------------+-----+-------+
    |        |                            |     |       |
    |       |"| 10k                       |     |       |
    |       |_|                           |     |       |
    |        |     +Attinyx5--------+     |    |"| 2k2 |"| 2k2
    |        +-----| Reset      Vcc |-----'    |_|     |_|
    |              |                |           |       |
  _____ 0.1u       |                |           |       |
  _____  ,---------|            SCL |-----------+-------|-----<> SCL
    |    |         |                |                   |
    |    |         |                |                   |
    |    |       --|                |--                 |
    |    |         |                |                   |
    |    |         |                |                   |
    +----|---+-----| GND        SDA |-------------------+-----<> SDA
         |   |     +----------------+
         |   v GND
         |
         '-----------------------------------------------------> NeoPixel Data

```

## Getting the code

This project uses git submodules (I kinda wish it didn't...). You can clone
it like so:

```git clone --recursive https://github.com/usedbytes/neopixel_i2c```

If your git version is too old to support that, do this instead:

```
git clone --recursive https://github.com/usedbytes/neopixel_i2c
cd neopixel_i2c
git submodule update --init --recursive
```


## Basic Functionality

There are two basic operating modes:
 * In *normal* mode, each LED is individually driven based on the value in its
   control register.
 * In *global* mode, all LEDs are driven to the same value, based on the values
   in the global value registers.

The operating modes are selected by flipping the *GLB* bit in the **CTRL**
register.

## i2c Protocol

**The slave address is currently hardcoded to 0x40 in the firmware**, see

```
i2c/i2c_slave_defs.h:30
```


This utilises my i2c slave library (https://github.com/usedbytes/usi_i2c_slave)
which means it follows a fairly standard i2c protocol (for more, see here:
http://www.robot-electronics.co.uk/i2c-tutorial).

Writes look like this:

| Start | Slave Address << 1 | Register Address | Data | Stop |
|-------|--------------------|------------------|------|------|

The register address will auto-increment after every byte, so you can write
data in bursts.

Reads look like this:

| Start | Slave Address | Register Address | Restart | (Slave Address << 1) + 1  | Data | Stop |
|-------|---------------|------------------|---------|---------------------------|------|------|

First you do a write transaction to set the register address to read from, then
a read transaction to read the data. When you've read all the data you want,
send a NAK after the last byte to terminate the read.

**The LED values are only updated after a STOP is received**

## Register Map
The register map consists of a number of global control registers - address
0x0-0x3 - followed by an array of registers which hold the individual value
for each LED in normal mode.

| **Address** | **Name**     | **Description**      | **Access** | **Reset** |
|------------:|--------------|:---------------------|--------|------:|
|   0x00      | **CTRL**     | Control Register     | R/W    |    0  |
|   0x01      | **GLB_G**    | Global Green Value   | R/W    |    0  |
|   0x02      | **GLB_R**    | Global Red Value     | R/W    |    0  |
|   0x03      | **GLB_B**    | Global Blue Value    | R/W    |    0  |
|Array follows|--------------|----------------------|--------|-------|
|   0x04      | **GREEN[0]** | Green value, LED0    | R/W    |    0  |
|   0x05      | **RED[0]**   | Red value, LED0      | R/W    |    0  |
|   0x06      | **BLUE[0]**  | Blue value, LED0     | R/W    |    0  |
|   ....      | ....         | ....                 | ....   | ....  |
| (3*n) + 4   | **GREEN[n]** | Green value, LEDn    | R/W    |    0  |
| (3*n) + 5   | **RED[n]**   | Red value, LEDn      | R/W    |    0  |
| (3*n) + 6   | **BLUE[n]**  | Blue value, LEDn     | R/W    |    0  |

## Register Descriptions

### **CTRL**
The control register sets the operating mode.

|   Name: | RSVD | RSVD | RSVD | RSVD | RSVD | RSVD | GLB  | RST  |
|--------:|:----:|:----:|:----:|:----:|:----:|:----:|:----:|:----:|
|    Bit: |    7 |    6 |    5 |    4 |    3 |    2 |    1 |    0 |
| Access: |    r |    r |   r  |   r  |   r  |   r  |  rw  |  rw  |

#### *RST*
Writing a 1 to this bit will reset the LED controler, setting all LEDs to OFF

This bit will be automatically cleared once the reset has completed.

#### *GLB*
Writing a one to this bit causes the global color value to be displayed on all
LEDs at the end of the transaction - Normally you would set the **GLB_R**,
**GLB_G**, and **GLB_B** values in the same transaction as setting the *GLB*
bit so that the new colour is immediately applied.

Writing a zero to this bit will disable the global colour override and return to
normal operation.

### **GLB_R**, **GLB_G**, **GLB_B**
These registers hold the global colour value. When the *GLB* bit in the
**CTRL** register is set, all LEDs will display this colour.

### **LED Value Array**
Everything after the global registers is an array of data for each LED.
When the *GLB* bit is not set, each LED will display whatever value is
programmed in its corresponding register set.
