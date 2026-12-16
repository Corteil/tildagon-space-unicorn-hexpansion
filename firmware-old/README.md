# Old firmware

Flash images read from real Space Unicorn hexpansions, kept so an older
firmware can be put back exactly as it was.

| File | Version | Source | Read |
|------|---------|--------|------|
| `space-unicorn-fw-v2.0-8513b90.hex` | 2.0 (no version marker) | commit `8513b90` (v2 fixes: random Retro Blink/Twinkle, index-0 blank) | 2026-12-16, Atmel-ICE over ISP |
| `space-unicorn-fw-v2.1-4af30da.hex` | 2.1 (version marker) | commit `4af30da`, built with avr-gcc 14 on the Pi | 2026-12-16, Atmel-ICE over ISP, before flashing 2.2 |
| `space-unicorn-fw-v2.2-bd049ce.hex` | 2.2 (LED_TYPE) | commit `bd049ce`, built with avr-gcc 14 on the Pi | 2026-12-16, Atmel-ICE over ISP, before flashing 3.0 |

The 2.0 image is 3,418 bytes of code (Intel HEX, whole 8 KB flash read).
Fuses on that chip: LFUSE `0xE2`, HFUSE `0xDF`, EFUSE `0xFF`, lock `0xFF`.
Firmware 2.0 has no version register: registers `0x0E`/`0x0F` read `0x00`.
It was identified from the LFSR mask `0xB4` (two `ldi` instructions), which
`8513b90` added and the first v2 build (`1124e27`) does not have.

The 2.1 image holds the text `SpaceUnicorn fw 2.1`.

**Flashing in a badge:** the ISP pins are the I2C pins, so the badge's I2C traffic
can corrupt the write (verify fails at a random byte). Hold the badge in the REPL
while flashing, e.g. `mpremote exec "import time; time.sleep(90)"`, then reset it.

To put it back:

```bash
avrdude -c atmelice_isp -P usb -p t85 -U flash:w:firmware-old/space-unicorn-fw-v2.0-8513b90.hex:i
```
