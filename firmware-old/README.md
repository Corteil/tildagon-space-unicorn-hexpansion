# Old firmware

Flash images read from real Space Unicorn hexpansions, kept so an older
firmware can be put back exactly as it was.

| File | Version | Source | Read |
|------|---------|--------|------|
| `space-unicorn-fw-v2.0-8513b90.hex` | 2.0 (no version marker) | commit `8513b90` (v2 fixes: random Retro Blink/Twinkle, index-0 blank) | 2026-12-16, Atmel-ICE over ISP |

The 2.0 image is 3,418 bytes of code (Intel HEX, whole 8 KB flash read).
Fuses on that chip: LFUSE `0xE2`, HFUSE `0xDF`, EFUSE `0xFF`, lock `0xFF`.
Firmware 2.0 has no version register: registers `0x0E`/`0x0F` read `0x00`.
It was identified from the LFSR mask `0xB4` (two `ldi` instructions), which
`8513b90` added and the first v2 build (`1124e27`) does not have.

To put it back:

```bash
avrdude -c atmelice_isp -P usb -p t85 -U flash:w:firmware-old/space-unicorn-fw-v2.0-8513b90.hex:i
```
