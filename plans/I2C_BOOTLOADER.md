# Space Unicorn: firmware updates over I²C (a bootloader)

Plan, 2026-12-16. Not started.

**Goal:** once a board has the bootloader, its ATtiny firmware can be updated from the badge
through the slot it is plugged into, with no programmer and no wiring. The Space Unicorn app offers
the update; a failed or interrupted update can always be run again.

**The catch:** every board needs **one ISP session** to get the bootloader and one fuse change.
There is no way round that: the ATtiny85 can't write its own flash until the SELFPRGEN fuse is
set, and only ISP sets fuses. The SWD Programmer's ISP mode will do it in one action
(`swd_hexpansion/plans/AVR_ISP.md`, step 4b); the Atmel-ICE also works. New boards get it when they are first programmed.

## 1. How the ATtiny85 makes this harder

*Check each point against the datasheet before coding.*

- **No boot section.** Unlike the ATmega parts there is no BOOTRST fuse and no protected boot area:
  the chip always starts at address 0, the application's reset vector. So the bootloader lives at the
  top of flash and makes itself the reset target ("virtual boot", as micronucleus and TinySafeBoot
  do): when it writes page 0, it changes the application's reset vector into a jump to itself and
  keeps the application's own reset target in a spare word.
- **Self-programming needs SELFPRGEN**, the extended fuse's bit 0: EFUSE `FF` → `FE`.
- **Flash pages are 64 bytes** (32 words), 128 pages. Erase and write each halt the CPU for about
  4.5 ms.
- **2-byte vectors with `rjmp`**, which reaches all 8 KB, so one jump is enough.

## 2. Memory layout

| Range | What |
|-------|------|
| `0x0000–0x1BFF` (7 KB) | Application (firmware 3.0 is 4.2 KB). The linker gets `--section-start` / a size check so it can never grow into the bootloader. |
| `0x1BFC–0x1BFF` | Application length and CRC-16 (written by the bootloader after an update, checked before every start) |
| `0x1C00–0x1FFF` (1 KB) | Bootloader. Never written over I²C: the bootloader refuses any page at or above its start. |

The bootloader's target size is under 1 KB, in C with `-Os`: a polled USI I²C slave, page writes,
CRC, the reset-vector patch. Measure; if it fits in 512 B, give the application the extra space.

## 3. When the bootloader runs, and when it hands over

At every reset the bootloader runs first:

1. **Stay in the bootloader** if any of these is true; otherwise jump to the application:
   - the application asked for it (below);
   - the application's CRC doesn't match (empty, or an update was cut off);
   - **the Space Unicorn's button (PB4) is held at power-on**: the rescue path if an application
     can't be talked to at all.
2. In the bootloader the heartbeat LED blinks fast, so it is visible.
3. **The application asks** with a new register: write `0xB0` then `0x07` to `REG_BOOT` (0x1D) in one
   write. The firmware puts a magic value in a `.noinit` RAM byte, lets the watchdog reset the chip,
   and the bootloader finds the magic (and `WDRF` in MCUSR). Two bytes so a stray write can't do it.

The bootloader uses **no interrupts** (USI polled), so the application's vectors stay its own.

## 4. Protocol

The bootloader answers at **0x41**, not 0x40, so nothing that expects the normal firmware (an old
app, the register tests) can write to it by mistake, and the app can tell the two apart at once.
The M24C16 EEPROM is at 0x50–0x57, so 0x41 is free in the slot.

| Register | Read / write | Meaning |
|----------|--------------|---------|
| `0x00` ID | R | `'S' 'U' 'B' v` : "Space Unicorn Bootloader", protocol version |
| `0x04` STATUS | R | bit 0 busy (erasing/writing), bit 1 last write failed, bit 2 application CRC good |
| `0x05` APP_MAX | R | largest application in pages (112) |
| `0x08` ADDR | W | page number for the next page write or read |
| `0x10` PAGE | R/W | 64-byte page buffer |
| `0x60` CMD | W | `0x57` + `0xA5` write the buffer to page ADDR; `0x43` + length + CRC finish (store length/CRC, check them); `0x52` + `0x55` run the application |

**An update:**

1. App writes `REG_BOOT` on 0x40; waits for 0x41 to answer and checks ID.
2. For each page of the new application, **page 0 last**:
   1. write `ADDR`, then the 64 bytes to `PAGE` (one I²C write of 66 bytes);
   2. write the CMD; poll STATUS until not busy (about 10 ms; the bootloader clock-stretches or
      NACKs while the CPU is halted for the flash write, so the app retries);
   3. read the page back and compare.
3. Finish: send length + CRC; the bootloader checks the whole application and sets bit 2.
4. Run the application; the app sees 0x40 again and checks `FW_MAJOR/FW_MINOR`.

Page 0 goes last so the reset vector only points at a complete application, and the CRC catches
anything else. A power cut anywhere leaves the bootloader in charge (bad CRC) and the app can start
again: the board can't be bricked over I²C.

About 66 pages × (66-byte write ≈ 4.5 ms + 10 ms flash + read back ≈ 4.5 ms) ≈ **1.3 s** for
firmware 3.0 (*estimate*).

## 5. Firmware changes (application side)

- `REG_BOOT` (0x1D), the two-byte request, the watchdog reset.
- `CAPS` bit 2: "bootloader fitted" (the application can't tell otherwise; the bootloader build
  sets a word the application reads, or the bootloader leaves a mark in EEPROM).
- Link with a size limit of 7 KB (0x1BFC).
- `build.sh` makes three files: `main.hex` (application only, as today, for ISP without the
  bootloader), `boot.hex` (bootloader), and `full.hex` (both, plus the reset vector already pointing
  at the bootloader, for first-time ISP); plus `app.bin` for I²C updates.

## 6. The Space Unicorn app

- Firmware tile: shows "update to x.y" when the app carries newer firmware than the chip and the
  chip has a bootloader (CAPS bit 2). OK asks first, then a progress ring; never automatic.
- Old chips (no bootloader): the tile says the update needs a programmer once, and points to the
  README.
- **Where the firmware file comes from:** the EEPROM app is 27.4 KB with 6 blocks (3 KB) free,
  and the firmware is 4.2 KB, so it doesn't fit beside it. Options:
  - **A.** The app-store copy (`/apps`, on the badge's flash, plenty of room) carries `app.bin`;
    the EEPROM copy looks for it there and on the SD card.
  - **B.** Download it from the Space Unicorn repo's GitHub release over Wi-Fi, as the badge's
    Hexpansions menu does for EEPROM apps.
  - **C.** Compress it (the badge has `gzip.decompress`); firmware compresses to maybe 2.5–3 KB,
    tight but possible.

  **Brian, 2026-12-17: the SD card when one is fitted, otherwise a folder in the app** (the same rule
  as the SWD Programmer's ISP mode). So the EEPROM app looks for `/sd/firmware/space-unicorn-*.bin`
  first, then in the app-store copy's `firmware/` folder (option A). B and C are not needed.
- After the update: read the version, run a quick register check, show the result.

## 7. Tests

- **PC:** the bootloader's logic (page range check, reset-vector patch and restore, CRC, the
  two-byte command checks) in a header built for the PC too, as `led_type.h` and `fb.h` are, with
  `tests/test_boot.c`. The app's update loop against a fake bootloader in `tests/test_neopixels.py`'s
  fake I²C, including a cut-off halfway (the next run must succeed).
- **Badge, dev board:**
  1. Install with the Atmel-ICE: `full.hex`, EFUSE FE; firmware still passes the 164 register tests.
  2. Update 3.0 → 3.0 (same file) over I²C; register tests again.
  3. Pull the Space Unicorn out halfway through an update; put it back: the bootloader is in charge,
     the update runs again and succeeds.
  4. Button held at power-on: bootloader; release and run: application.
  5. `avrdude` read of the whole flash afterwards: bootloader pages unchanged.

## 8. Work order

| Step | Repo | Work | Done when |
|------|------|------|-----------|
| 1 | hexpansion | Bootloader: polled USI slave at 0x41, ID/STATUS, page buffer, page write with the range check; `boot.hex`; PC tests | pages written and read back over I²C on the dev chip (flashed by ISP) |
| 2 | hexpansion | Virtual boot: reset-vector patch, CRC, stay/jump rules, button rescue, fast blink | power-cut test passes |
| 3 | hexpansion | Application: `REG_BOOT`, CAPS bit 2, 7 KB limit, `full.hex` / `app.bin` | firmware 3.1 enters the bootloader on request |
| 4 | app | Update flow in the Firmware tile, firmware file source (A/B/C) | dev board updated from the badge |
| 5 | both | README: one-time install (fuses FE), the update, the rescue button | — |

## 9. Open questions

- ~~Firmware file source~~: SD card, else the app's folder (§6).
- Bootloader address 0x41 (recommended) or the same 0x40 with a different ID.
- Version numbering: the first firmware with `REG_BOOT` is 3.1.
- ~~Should the SWD Programmer's ISP mode install the bootloader?~~ **Yes** (Brian, 2026-12-17): its
  step 4b, fuse preset + `full.hex`, so a board is converted with a badge, the proto board and the
  ISP lead; the Atmel-ICE stays the fallback.
