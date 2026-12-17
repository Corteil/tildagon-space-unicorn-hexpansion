"""
Space Unicorn — ATtiny85 I2C Register Test Tool

Runs on MicroPython (Pi Pico / Pico W) and CPython on Linux (Raspberry Pi).
Platform is detected automatically at import time.

MicroPython wiring (adjust MP_PIN_SDA / MP_PIN_SCL):
  ATtiny85 PB0 (pin 5, SDA) --> Pico GP4
  ATtiny85 PB2 (pin 7, SCL) --> Pico GP5
  2.2 kOhm pull-ups to 3.3 V on both lines, shared GND.

Raspberry Pi wiring (I2C1, /dev/i2c-1):
  ATtiny85 PB0 (pin 5, SDA) --> RPi GPIO 2 (pin 3)
  ATtiny85 PB2 (pin 7, SCL) --> RPi GPIO 3 (pin 5)
  2.2 kOhm pull-ups to 3.3 V on both lines, shared GND.
  Enable I2C: sudo raspi-config > Interface Options > I2C
  Install:    sudo apt install python3-smbus2
"""

import time

# ── Platform detection ────────────────────────────────────────────────────────

try:
    from machine import I2C as _MachineI2C, Pin as _Pin
    _PLATFORM = 'micropython'
    try:
        import tildagonos as _tildagonos   # noqa: F401  Tildagon badge firmware
        _PLATFORM = 'tildagon'
    except ImportError:
        pass
except ImportError:
    _PLATFORM = 'linux'

# ── Configuration ─────────────────────────────────────────────────────────────

# MicroPython (Pi Pico) — adjust pins to match your wiring
MP_I2C_BUS = 0
MP_PIN_SDA  = 4       # GP4
MP_PIN_SCL  = 5       # GP5
MP_I2C_FREQ = 100_000 # 100 kHz

# Linux (Raspberry Pi) — /dev/i2c-<LINUX_I2C_BUS>
LINUX_I2C_BUS = 1     # i2c-1 = GPIO 2/3 on all Pi models

# Tildagon badge — the Space Unicorn in a hexpansion port. 0 = scan ports 1-6.
# On a badge the tool runs every test and a register dump without the menu
# (mpremote run can't answer input()), then puts back the settings it found.
#   mpremote run test_registers.py
BADGE_PORT = 0

# Shared
ADDR = 0x40

# ── sleep_ms abstraction ──────────────────────────────────────────────────────

if _PLATFORM == 'micropython':
    def sleep_ms(ms):
        time.sleep_ms(ms)
else:
    def sleep_ms(ms):
        time.sleep(ms / 1000.0)

# ── I2C adapters ──────────────────────────────────────────────────────────────

class _MicroPythonAdapter:
    def __init__(self):
        self._bus = _MachineI2C(
            MP_I2C_BUS,
            scl=_Pin(MP_PIN_SCL),
            sda=_Pin(MP_PIN_SDA),
            freq=MP_I2C_FREQ,
        )
        self.description = "I2C{} SCL=GP{} SDA=GP{} {}kHz (MicroPython)".format(
            MP_I2C_BUS, MP_PIN_SCL, MP_PIN_SDA, MP_I2C_FREQ // 1000)

    def scan(self):
        return self._bus.scan()

    def write_reg(self, reg, val):
        self._bus.writeto_mem(ADDR, reg, bytes([val & 0xFF]))

    def read_reg(self, reg):
        return self._bus.readfrom_mem(ADDR, reg, 1)[0]

    def write_block(self, reg, data):
        self._bus.writeto_mem(ADDR, reg, bytes(data))

    def read_block(self, reg, n):
        return list(self._bus.readfrom_mem(ADDR, reg, n))


class _TildagonAdapter(_MicroPythonAdapter):
    """The badge's own I2C bus for a hexpansion port (I2C(port))."""

    def __init__(self):
        ports = [BADGE_PORT] if BADGE_PORT else range(1, 7)
        self._bus = None
        for port in ports:
            try:
                bus = _MachineI2C(port)
                # Another board can answer at the same address (the SD hexpansion does) and then fail
                # every read: only a port whose firmware version register reads back will do
                if ADDR in bus.scan() and len(bus.readfrom_mem(ADDR, REG_FW_MAJOR, 1)) == 1:
                    self._bus = bus
                    self.port = port
                    break
            except Exception:
                pass
        if self._bus is None:
            raise OSError("no Space Unicorn (0x{:02X}) on hexpansion ports {}".format(
                ADDR, list(ports)))
        self.description = "Tildagon badge, hexpansion port {} (I2C({}))".format(
            self.port, self.port)


class _LinuxAdapter:
    def __init__(self):
        try:
            import smbus2 as _smbus2
        except ImportError:
            raise ImportError(
                "smbus2 not found. Install with: sudo apt install python3-smbus2")
        self._bus = _smbus2.SMBus(LINUX_I2C_BUS)
        self.description = "/dev/i2c-{} (Linux / smbus2)".format(LINUX_I2C_BUS)

    def scan(self):
        found = []
        for a in range(0x03, 0x78):
            try:
                self._bus.read_byte(a)
                found.append(a)
            except OSError:
                pass
        return found

    def write_reg(self, reg, val):
        self._bus.write_byte_data(ADDR, reg, val & 0xFF)

    def read_reg(self, reg):
        return self._bus.read_byte_data(ADDR, reg)

    def write_block(self, reg, data):
        self._bus.write_i2c_block_data(ADDR, reg, list(data))

    def read_block(self, reg, n):
        return self._bus.read_i2c_block_data(ADDR, reg, n)


_adapter = None

def _init():
    global _adapter
    if _PLATFORM == 'tildagon':
        _adapter = _TildagonAdapter()
    elif _PLATFORM == 'micropython':
        _adapter = _MicroPythonAdapter()
    else:
        _adapter = _LinuxAdapter()

# ── Register addresses (firmware v2 — buffer-free streaming) ─────────────────

REG_CTRL       = 0x00
REG_PATTERN    = 0x01
REG_SPEED      = 0x02
REG_FALLBACK   = 0x03
REG_N_LEDS_LO  = 0x04
REG_N_LEDS_HI  = 0x05
REG_N_COLS     = 0x06
REG_IDLE_TO    = 0x07
REG_PARAM1     = 0x08
REG_PARAM2     = 0x09
REG_PAL_SEL    = 0x0A
REG_LED_TYPE   = 0x0B   # colour order (bits 0-2) + RGBW (bit 3), 2.2+
REG_CAPS       = 0x0D   # read-only, 3.0+: bit0 LED_TYPE, bit1 frame buffer
REG_FB_FMT     = 0x16   # 3.0+: 0 RGB888, 1 RGB565, 2 RGB444
REG_FB_PTR_LO  = 0x17
REG_FB_PTR_HI  = 0x18
REG_FB_DATA    = 0x19   # data port: fb[ptr++], the address doesn't move
REG_FB_SIZE_LO = 0x1A   # read-only
REG_FB_SIZE_HI = 0x1B
REG_STACK_FREE = 0x1C   # read-only: least free stack the firmware has seen
FB_SIZE        = 352
CTRL_FB_EN     = 0x20
CTRL_SHOW      = 0x40
REG_FW_MAJOR   = 0x0E   # read-only firmware version (2.1+; older reads 0)
REG_FW_MINOR   = 0x0F

FW_EXPECTED    = (3, 1)

REG_GLB_G      = 0x10
REG_GLB_R      = 0x11
REG_GLB_B      = 0x12
REG_SEC_G      = 0x13
REG_SEC_R      = 0x14
REG_SEC_B      = 0x15

PAL_BASE       = 0x20   # 16 entries x (G,R,B), 0x20-0x4F
PAL_ENTRIES    = 16
IDX_BASE       = 0x50   # packed 4-bit indices, 2 LEDs/byte, 0x50-0xFF
IDX_BYTES      = 176

CTRL_RST     = 0x01
CTRL_GLB     = 0x02
CTRL_PAT_EN  = 0x04
CTRL_IDX_EN  = 0x08
CTRL_SAVE    = 0x10

PATTERNS = {
    0: "OFF",         1: "SOLID",     2: "CHASE",
    3: "BLINK",       4: "ALTERNATE", 5: "WIPE",
    6: "TWINKLE",     7: "RAINBOW",   8: "RAINBOW_MTX",
    9: "RETRO_BLINK", 10: "LARSON",
}

PALETTES = {
    0: "USER",   1: "FIRE",    2: "OCEAN",
    3: "FOREST", 4: "PARTY",   5: "MONO_W",
    6: "RAINBOW",7: "HEAT",
}

REG_NAMES = {
    REG_CTRL: "CTRL", REG_PATTERN: "PATTERN", REG_SPEED: "SPEED",
    REG_FALLBACK: "FALLBACK", REG_N_LEDS_LO: "N_LEDS_LO",
    REG_N_LEDS_HI: "N_LEDS_HI", REG_N_COLS: "N_COLS",
    REG_IDLE_TO: "IDLE_TO", REG_PARAM1: "PARAM1", REG_PARAM2: "PARAM2",
    REG_PAL_SEL: "PAL_SEL", REG_LED_TYPE: "LED_TYPE", REG_GLB_G: "GLB_G", REG_GLB_R: "GLB_R",
    REG_GLB_B: "GLB_B", REG_SEC_G: "SEC_G", REG_SEC_R: "SEC_R",
    REG_SEC_B: "SEC_B", REG_FW_MAJOR: "FW_MAJOR", REG_FW_MINOR: "FW_MINOR",
}

# Expected values after CTRL_RST — init_color={0x00,0xFF,0x00} => pure red on WS2812.
# The firmware runs do_reset() and then apply_fallback(), so it comes back running
# the fallback pattern: CTRL = PAT_EN and PATTERN = FALLBACK (7, Rainbow), not
# do_reset()'s own CTRL 0x00 / PATTERN 0x01 (SOLID).
RESET_DEFAULTS = {
    REG_CTRL: 0x04, REG_PATTERN: 0x07, REG_SPEED: 0x0A, REG_FALLBACK: 0x07,
    REG_N_LEDS_LO: 0x40, REG_N_LEDS_HI: 0x00, REG_N_COLS: 0x08,
    REG_IDLE_TO: 0x00, REG_PARAM1: 0x01, REG_PARAM2: 0x05, REG_PAL_SEL: 0x00,
    REG_GLB_G: 0x00, REG_GLB_R: 0xFF, REG_GLB_B: 0x00,
    REG_SEC_G: 0x00, REG_SEC_R: 0x00, REG_SEC_B: 0x00,
}

# Predefined palette colours from patterns.c PROGMEM: {GLB_G,GLB_R,GLB_B,SEC_G,SEC_R,SEC_B}
PALETTE_COLOURS = {
    1: (100, 255,   0,   0, 128,   0),  # FIRE
    2: (255,   0, 255,   0,   0,  64),  # OCEAN
    3: (200,  50,   0,  48,  10,   0),  # FOREST
    4: (  0, 255,   0,   0,   0, 255),  # PARTY
    5: (255, 255, 255,  32,  32,  32),  # MONO_W
    6: (  0, 255,   0,   0,   0, 255),  # RAINBOW
    7: (  0, 255,   0, 200, 255,   0),  # HEAT
}

# ── I2C helpers ───────────────────────────────────────────────────────────────

def wr(reg, val):       _adapter.write_reg(reg, val)
def rd(reg):            return _adapter.read_reg(reg)
def wr_block(reg, d):   _adapter.write_block(reg, d)
def rd_block(reg, n):   return _adapter.read_block(reg, n)

def wait_ctrl_clear(bit, timeout_ms=1000):
    """Poll CTRL until `bit` clears; returns the ms it took, or None on timeout.
    A save writes up to 64 EEPROM bytes at ~3.4 ms each (213 ms measured when
    every byte changed), and the firmware handles nothing else meanwhile."""
    waited = 0
    while rd(REG_CTRL) & bit:
        if waited >= timeout_ms:
            return None
        sleep_ms(5)
        waited += 5
    return waited

def device_reset():
    wr(REG_CTRL, CTRL_RST)
    sleep_ms(5)
    wait_ctrl_clear(CTRL_RST)

# ── Test framework ────────────────────────────────────────────────────────────

_pass = 0
_fail = 0

def _reset_counts():
    global _pass, _fail
    _pass = 0
    _fail = 0

def _ok(msg):
    global _pass
    _pass += 1
    print("  [PASS] " + msg)

def _fail_msg(msg):
    global _fail
    _fail += 1
    print("  [FAIL] " + msg)

def _fmt(v):
    if isinstance(v, list):
        return "[" + ", ".join("0x{:02X}".format(x) for x in v) + "]"
    return "0x{:02X}".format(v)

def _check(label, got, expected):
    if got == expected:
        _ok("{}: {}".format(label, _fmt(got)))
    else:
        _fail_msg("{}: expected {}, got {}".format(label, _fmt(expected), _fmt(got)))

# ── Automated tests ───────────────────────────────────────────────────────────

def test_scan():
    print("\n--- I2C Bus Scan ---")
    found = _adapter.scan()
    if not found:
        print("  No devices found on bus.")
        return False
    print("  Devices: " + str([hex(d) for d in found]))
    if ADDR in found:
        _ok("Device present at 0x{:02X}".format(ADDR))
        return True
    _fail_msg("Device NOT found at 0x{:02X}".format(ADDR))
    return False

def fw_version():
    """(major, minor) from the firmware; (0, 0) means 2.0 or older (no marker)."""
    d = rd_block(REG_FW_MAJOR, 2)
    return d[0], d[1]

def test_fw_version():
    print("\n--- Firmware Version ---")
    major, minor = fw_version()
    if (major, minor) == (0, 0):
        _fail_msg("No version marker: firmware 2.0 or older")
        return
    print("  Firmware {}.{}".format(major, minor))
    _check("FW_MAJOR", major, FW_EXPECTED[0])
    _check("FW_MINOR", minor, FW_EXPECTED[1])
    wr(REG_FW_MAJOR, 0x55)
    wr(REG_FW_MINOR, 0xAA)
    sleep_ms(20)
    _check("FW_MAJOR after write (read-only)", rd(REG_FW_MAJOR), major)
    _check("FW_MINOR after write (read-only)", rd(REG_FW_MINOR), minor)

LED_ORDERS = ("GRB", "RGB", "BRG", "RBG", "GBR", "BGR")   # REG_LED_TYPE bits 0-2
LED_RGBW   = 0x08

def led_type_name(t):
    return LED_ORDERS[t & 7] + ("W" if t & LED_RGBW else "") if (t & 7) < 6 else "?"

def test_led_type():
    print("\n--- LED Type (colour order, RGBW) ---")
    if fw_version() < (2, 2):
        print("  skipped: firmware older than 2.2")
        return
    keep = rd(REG_LED_TYPE)
    print("  Strip set to {}".format(led_type_name(keep)))
    try:
        for t in list(range(6)) + [LED_RGBW | o for o in range(6)]:
            wr(REG_LED_TYPE, t)
            sleep_ms(10)            # the firmware stores it in EEPROM straight away
            _check("LED_TYPE " + led_type_name(t), rd(REG_LED_TYPE), t)
        for bad, want, why in ((6, 0, "order 6"), (7, 0, "order 7"), (LED_RGBW | 6, LED_RGBW, "RGBW order 6"),
                               (0x10, 0, "high bit"), (0xFF, 0, "0xFF")):
            wr(REG_LED_TYPE, bad)
            sleep_ms(10)
            _check("LED_TYPE {} made safe".format(why), rd(REG_LED_TYPE), want)
        wr(REG_LED_TYPE, LED_RGBW | 5)
        sleep_ms(10)
        device_reset()
        _check("LED_TYPE kept by RST", rd(REG_LED_TYPE), LED_RGBW | 5)
        wr(REG_CTRL, rd(REG_CTRL) | CTRL_SAVE)
        sleep_ms(5)
        wait_ctrl_clear(CTRL_SAVE)
        _check("LED_TYPE kept by SAVE", rd(REG_LED_TYPE), LED_RGBW | 5)
    finally:
        wr(REG_LED_TYPE, keep)
        sleep_ms(10)
    _check("LED_TYPE put back", rd(REG_LED_TYPE), keep)

def test_frame_buffer():
    print("\n--- Frame Buffer (3.0) ---")
    if fw_version() < (3, 0):
        print("  skipped: firmware older than 3.0")
        return
    _check("CAPS", rd(REG_CAPS), 0x03)
    size = rd(REG_FB_SIZE_LO) | (rd(REG_FB_SIZE_HI) << 8)
    _check("FB_SIZE", size, FB_SIZE)
    wr(REG_CAPS, 0)
    wr_block(REG_FB_SIZE_LO, bytes([1, 2]))
    sleep_ms(10)
    _check("CAPS read-only", rd(REG_CAPS), 0x03)
    _check("FB_SIZE read-only", rd(REG_FB_SIZE_LO) | (rd(REG_FB_SIZE_HI) << 8), FB_SIZE)
    # One write: format, pointer 0, then pixels through the port
    data = bytes((i * 37 + 11) & 0xFF for i in range(FB_SIZE))
    for start in range(0, FB_SIZE, 29):          # 32-byte transfers (smbus limit)
        chunk = data[start:start + 29]
        wr_block(REG_FB_FMT if start == 0 else REG_FB_PTR_LO,
                 (bytes([0]) if start == 0 else b"") + bytes([start & 0xFF, start >> 8]) + chunk)
        sleep_ms(5)
    ptr = rd(REG_FB_PTR_LO) | (rd(REG_FB_PTR_HI) << 8)
    _check("FB pointer after the whole buffer", ptr, FB_SIZE)
    _check("FB_FMT", rd(REG_FB_FMT), 0)
    wr_block(REG_FB_PTR_LO, bytes([0, 0]))
    back = b"".join(bytes(rd_block(REG_FB_DATA, min(32, FB_SIZE - k))) for k in range(0, FB_SIZE, 32))
    _check("FB read back through the port", back == data, True)
    _check("FB overlays the palette (0x20)", rd(0x20), data[0])
    # Past the end: dropped, pointer still moves
    wr_block(REG_FB_PTR_LO, bytes([FB_SIZE & 0xFF, FB_SIZE >> 8, 0xEE, 0xEE]))
    sleep_ms(5)
    _check("FB pointer past the end", rd(REG_FB_PTR_LO) | (rd(REG_FB_PTR_HI) << 8), FB_SIZE + 2)
    wr_block(REG_FB_PTR_LO, bytes([(FB_SIZE - 1) & 0xFF, (FB_SIZE - 1) >> 8]))
    _check("FB last byte kept", rd(REG_FB_DATA), data[-1])
    # Show it in each format: SHOW is cleared, FB_EN stays
    for fmt in (0, 1, 2):
        wr(REG_FB_FMT, fmt)
        wr(REG_CTRL, CTRL_FB_EN | CTRL_SHOW)
        sleep_ms(30)
        _check("SHOW cleared, FB_EN kept (format {})".format(fmt), rd(REG_CTRL), CTRL_FB_EN)
    # Leaving FB mode: patterns run again
    wr(REG_PATTERN, 9)                 # Retro Blink, its map was under the buffer
    wr(REG_CTRL, CTRL_PAT_EN)
    sleep_ms(200)
    _check("pattern after FB", rd(REG_CTRL) & (CTRL_PAT_EN | CTRL_FB_EN), CTRL_PAT_EN)
    free = rd(REG_STACK_FREE)
    print("  Stack: {} bytes never used".format(free))
    _check("stack has room (>= 16 B never used)", free >= 16, True)

def test_reset():
    print("\n--- Reset Test ---")
    device_reset()
    for reg, expected in RESET_DEFAULTS.items():
        _check(REG_NAMES.get(reg, "0x{:02X}".format(reg)), rd(reg), expected)

def test_rw_registers():
    print("\n--- Config Register Read/Write ---")
    cases = [
        (REG_GLB_G,     0xAA, "GLB_G"),
        (REG_GLB_R,     0xBB, "GLB_R"),
        (REG_GLB_B,     0xCC, "GLB_B"),
        (REG_PATTERN,   0x07, "PATTERN"),
        (REG_SPEED,     0x20, "SPEED"),
        (REG_N_LEDS_LO, 0x10, "N_LEDS_LO"),
        (REG_N_LEDS_HI, 0x00, "N_LEDS_HI"),
        (REG_N_COLS,    0x08, "N_COLS"),
        (REG_IDLE_TO,   0x00, "IDLE_TO"),
        (REG_SEC_G,     0x11, "SEC_G"),
        (REG_SEC_R,     0x22, "SEC_R"),
        (REG_SEC_B,     0x33, "SEC_B"),
        (REG_PARAM1,    0x04, "PARAM1"),
        (REG_PARAM2,    0x05, "PARAM2"),
        (REG_PAL_SEL,   0x00, "PAL_SEL"),
    ]
    for reg, val, name in cases:
        wr(reg, val)
        _check(name, rd(reg), val)

def test_user_palette():
    print("\n--- User Palette Read/Write (0x20-0x4F) ---")
    entries = [(0xFF, 0x00, 0x00), (0x00, 0xFF, 0x00), (0x00, 0x00, 0xFF)]
    for i, (g, r, b) in enumerate(entries):
        wr_block(PAL_BASE + i * 3, [g, r, b])
    for i, (g, r, b) in enumerate(entries):
        d = rd_block(PAL_BASE + i * 3, 3)
        _check("PALETTE[{}] G".format(i), d[0], g)
        _check("PALETTE[{}] R".format(i), d[1], r)
        _check("PALETTE[{}] B".format(i), d[2], b)

def test_palette_block_write():
    print("\n--- Palette Block Write (multi-byte) ---")
    data = [
        0x10, 0x20, 0x30,
        0x40, 0x50, 0x60,
        0x70, 0x80, 0x90,
        0xA0, 0xB0, 0xC0,
    ]
    wr_block(PAL_BASE, data)
    back = rd_block(PAL_BASE, 12)
    _check("Block write readback", back, data)

def test_index_buffer():
    print("\n--- Index Buffer Read/Write (0x50-0xFF, 4-bit packed) ---")
    # LED 0 -> index 3 (low nibble), LED 1 -> index 9 (high nibble)
    wr(IDX_BASE, (9 << 4) | 3)
    _check("INDEX byte 0", rd(IDX_BASE), (9 << 4) | 3)
    # Full-range block write/readback
    data = [i & 0xFF for i in range(16)]
    wr_block(IDX_BASE, data)
    back = rd_block(IDX_BASE, len(data))
    _check("Index block write readback", back, data)

def test_ctrl_bits():
    print("\n--- CTRL Bit Fields ---")
    for bit, name in [(CTRL_GLB, "GLB"), (CTRL_PAT_EN, "PAT_EN"), (CTRL_IDX_EN, "IDX_EN")]:
        wr(REG_CTRL, bit)
        _check("{} set".format(name),   rd(REG_CTRL) & bit, bit)
        wr(REG_CTRL, 0x00)
        _check("{} clear".format(name), rd(REG_CTRL) & bit, 0x00)

def test_save_autoclear():
    print("\n--- CTRL_SAVE Auto-clear ---")
    wr(REG_CTRL, CTRL_SAVE)
    sleep_ms(5)
    ms = wait_ctrl_clear(CTRL_SAVE)   # the EEPROM save can take ~200 ms
    if ms is not None:
        print("  SAVE cleared after ~{} ms".format(ms))
    _check("SAVE auto-cleared", rd(REG_CTRL) & CTRL_SAVE, 0x00)

def test_pattern_select():
    print("\n--- Pattern Register ---")
    for pat_id, name in PATTERNS.items():
        wr(REG_PATTERN, pat_id)
        _check(name, rd(REG_PATTERN), pat_id)

def test_speed_boundary():
    print("\n--- Speed Boundary Values ---")
    for val in [1, 128, 255]:
        wr(REG_SPEED, val)
        _check("SPEED={}".format(val), rd(REG_SPEED), val)

def test_palette_load():
    print("\n--- Predefined Palette Load ---")
    for pal_id, (eg, er, eb, sg, sr, sb) in PALETTE_COLOURS.items():
        name = PALETTES[pal_id]
        wr(REG_PAL_SEL, pal_id)
        sleep_ms(10)    # allow ATtiny85 main loop to process stop condition
        _check("{} GLB_G".format(name), rd(REG_GLB_G), eg)
        _check("{} GLB_R".format(name), rd(REG_GLB_R), er)
        _check("{} GLB_B".format(name), rd(REG_GLB_B), eb)
        _check("{} SEC_G".format(name), rd(REG_SEC_G), sg)
        _check("{} SEC_R".format(name), rd(REG_SEC_R), sr)
        _check("{} SEC_B".format(name), rd(REG_SEC_B), sb)

def test_all():
    _reset_counts()
    print("\n" + "=" * 42)
    print(" Running all tests")
    print("=" * 42)
    if not test_scan():
        print("\nDevice not found — aborting.")
        return
    test_fw_version()
    test_led_type()
    test_reset()
    test_rw_registers()
    test_user_palette()
    test_palette_block_write()
    test_index_buffer()
    test_ctrl_bits()
    test_pattern_select()
    test_speed_boundary()
    test_palette_load()
    test_save_autoclear()
    test_frame_buffer()
    test_reset()   # leave device in a clean state
    print("\n" + "=" * 42)
    print(" PASSED: {}   FAILED: {}".format(_pass, _fail))
    print("=" * 42)

# ── Interactive commands ───────────────────────────────────────────────────────

def dump_registers():
    print("\n  Addr  Register     Value  Detail")
    print("  ----  -----------  -----  ------")
    for reg in list(range(REG_LED_TYPE + 1)) + list(range(REG_GLB_G, REG_SEC_B + 1)):
        name   = REG_NAMES.get(reg, "?")
        val    = rd(reg)
        detail = ""
        if reg == REG_CTRL:
            parts = []
            if val & CTRL_RST:    parts.append("RST")
            if val & CTRL_GLB:    parts.append("GLB")
            if val & CTRL_PAT_EN: parts.append("PAT_EN")
            if val & CTRL_IDX_EN: parts.append("IDX_EN")
            if val & CTRL_SAVE:   parts.append("SAVE")
            detail = " | ".join(parts) if parts else "-"
        elif reg == REG_PATTERN:
            detail = PATTERNS.get(val, "?")
        elif reg == REG_FALLBACK:
            detail = PATTERNS.get(val, "?")
        elif reg == REG_PAL_SEL:
            detail = PALETTES.get(val, "?")
        elif reg == REG_LED_TYPE:
            detail = led_type_name(val)
        print("  0x{:02X}  {:<12} 0x{:02X}   {}".format(reg, name, val, detail))
    n_leds = rd(REG_N_LEDS_LO) | (rd(REG_N_LEDS_HI) << 8)
    print("\n  N_LEDS (16-bit) = {}".format(n_leds))
    major, minor = fw_version()
    print("  Firmware       = {}".format(
        "{}.{}".format(major, minor) if (major, minor) != (0, 0)
        else "2.0 or older (no version marker)"))
    print("\n  User palette (first 4 entries):")
    for i in range(4):
        d = rd_block(PAL_BASE + i * 3, 3)
        print("    PALETTE[{}]  G=0x{:02X}  R=0x{:02X}  B=0x{:02X}".format(
            i, d[0], d[1], d[2]))

def _prompt_int(prompt, lo, hi):
    try:
        v = int(input(prompt).strip())
        if lo <= v <= hi:
            return v
        print("  Out of range ({}-{}).".format(lo, hi))
    except ValueError:
        print("  Enter an integer.")
    return None

def cmd_set_pattern():
    print("  Patterns:")
    for k, v in PATTERNS.items():
        print("    {:2d}  {}".format(k, v))
    v = _prompt_int("  Pattern ID: ", 0, 9)
    if v is not None:
        wr(REG_PATTERN, v)
        wr(REG_CTRL, rd(REG_CTRL) | CTRL_PAT_EN)
        print("  Pattern set to {} (PAT_EN enabled)".format(PATTERNS[v]))

def cmd_set_palette():
    print("  Palettes:")
    for k, v in PALETTES.items():
        print("    {:2d}  {}".format(k, v))
    v = _prompt_int("  Palette ID: ", 0, 7)
    if v is not None:
        wr(REG_PAL_SEL, v)
        sleep_ms(10)
        print("  Loaded {}".format(PALETTES[v]))

def cmd_set_colour(label, g_reg, r_reg, b_reg):
    print("  Set {} colour (WS2812 order: G R B, each 0-255)".format(label))
    g = _prompt_int("  G: ", 0, 255)
    r = _prompt_int("  R: ", 0, 255)
    b = _prompt_int("  B: ", 0, 255)
    if None not in (g, r, b):
        wr(g_reg, g); wr(r_reg, r); wr(b_reg, b)
        print("  {} = G:{} R:{} B:{}".format(label, g, r, b))

def cmd_set_palette_entry():
    i = _prompt_int("  Palette entry (0-15): ", 0, PAL_ENTRIES - 1)
    if i is None: return
    g = _prompt_int("  G (0-255): ", 0, 255)
    r = _prompt_int("  R (0-255): ", 0, 255)
    b = _prompt_int("  B (0-255): ", 0, 255)
    if None not in (g, r, b):
        wr_block(PAL_BASE + i * 3, [g, r, b])
        print("  PALETTE[{}] = G:{} R:{} B:{}".format(i, g, r, b))

def cmd_set_index():
    max_led = IDX_BYTES * 2 - 1
    i = _prompt_int("  LED index (0-{}): ".format(max_led), 0, max_led)
    if i is None: return
    idx = _prompt_int("  Palette index (0=off, 1-15): ", 0, 15)
    if idx is None: return
    byte_addr = IDX_BASE + (i >> 1)
    cur = rd(byte_addr)
    if i & 1:
        cur = (cur & 0x0F) | (idx << 4)
    else:
        cur = (cur & 0xF0) | idx
    wr(byte_addr, cur)
    print("  INDEX[{}] = {} (byte 0x{:02X} = 0x{:02X})".format(i, idx, byte_addr, cur))

def cmd_set_speed():
    v = _prompt_int("  Speed (1=fastest, 255=slowest): ", 1, 255)
    if v is not None:
        wr(REG_SPEED, v)
        print("  Speed = {}".format(v))

def cmd_set_nleds():
    max_n = IDX_BYTES * 2
    v = _prompt_int("  N_LEDS (1-{}): ".format(max_n), 1, max_n)
    if v is not None:
        wr(REG_N_LEDS_LO, v & 0xFF)
        wr(REG_N_LEDS_HI, (v >> 8) & 0xFF)
        print("  N_LEDS = {}".format(v))

def cmd_set_param1():
    v = _prompt_int("  PARAM1 (1-255): ", 1, 255)
    if v is not None:
        wr(REG_PARAM1, v)
        print("  PARAM1 = {}".format(v))

def cmd_set_param2():
    v = _prompt_int("  PARAM2 (1-255): ", 1, 255)
    if v is not None:
        wr(REG_PARAM2, v)
        print("  PARAM2 = {}".format(v))

def cmd_set_fallback():
    print("  Patterns:")
    for k, v in PATTERNS.items():
        print("    {:2d}  {}".format(k, v))
    v = _prompt_int("  Fallback pattern ID: ", 0, 10)
    if v is not None:
        wr(REG_FALLBACK, v)
        print("  FALLBACK set to {}".format(PATTERNS[v]))

def cmd_set_idle_timeout():
    v = _prompt_int("  Idle timeout, seconds (0=off): ", 0, 255)
    if v is not None:
        wr(REG_IDLE_TO, v)
        print("  IDLE_TO = {}".format(v))

def cmd_save():
    wr(REG_CTRL, rd(REG_CTRL) | CTRL_SAVE)
    print("  CTRL_SAVE written — configuration persisted to EEPROM.")

def cmd_toggle_pat_en():
    ctrl = rd(REG_CTRL)
    if ctrl & CTRL_PAT_EN:
        wr(REG_CTRL, ctrl & ~CTRL_PAT_EN)
        print("  Pattern engine OFF")
    else:
        wr(REG_CTRL, ctrl | CTRL_PAT_EN)
        print("  Pattern engine ON")

def cmd_toggle_glb():
    ctrl = rd(REG_CTRL)
    if ctrl & CTRL_GLB:
        wr(REG_CTRL, ctrl & ~CTRL_GLB)
        print("  Global colour mode OFF")
    else:
        wr(REG_CTRL, ctrl | CTRL_GLB)
        print("  Global colour mode ON")

def cmd_toggle_idx_en():
    ctrl = rd(REG_CTRL)
    if ctrl & CTRL_IDX_EN:
        wr(REG_CTRL, ctrl & ~CTRL_IDX_EN)
        print("  Index buffer mode OFF")
    else:
        wr(REG_CTRL, ctrl | CTRL_IDX_EN)
        print("  Index buffer mode ON")

def cmd_reset():
    device_reset()
    print("  Device reset complete.")

# ── CLI ───────────────────────────────────────────────────────────────────────

MENU = """
+--------------------------------------+
|  Space Unicorn I2C Register Tester  |
+--------------------------------------+
 Tests
   s  Scan I2C bus
   d  Dump all registers
   r  Run all tests

 Live control
   p  Set pattern
   P  Set palette
   c  Set primary colour  (GLB G/R/B)
   C  Set secondary colour (SEC G/R/B)
   v  Set speed
   n  Set N_LEDS (16-bit)
   a  Set PARAM1
   b  Set PARAM2
   e  Toggle PAT_EN (pattern engine)
   g  Toggle GLB (global colour mode)

 Index buffer / matrix mode
   L  Set palette entry (0-15)
   i  Set one LED's index (index buffer)
   I  Toggle IDX_EN (index buffer mode)

 Persistence
   f  Set FALLBACK pattern
   t  Set IDLE_TO (seconds)
   S  Save current config to EEPROM (CTRL_SAVE)

 Device
   x  Reset device (CTRL_RST)
   q  Quit
"""

# Registers the save test overwrites in the ATtiny's EEPROM (config 0x01-0x0A,
# colours 0x10-0x15, palette 0x20-0x4F), put back after a badge run.
def _snapshot():
    return (rd_block(0x00, 0x0B), rd_block(0x10, 6), rd_block(PAL_BASE, PAL_ENTRIES * 3))

def _restore(snap):
    ctrl, colours, palette = snap
    device_reset()
    wr_block(0x01, ctrl[1:0x0B])
    wr_block(0x10, colours)
    wr_block(PAL_BASE, palette)
    wr(REG_CTRL, ctrl[0] & (CTRL_GLB | CTRL_PAT_EN | CTRL_IDX_EN))
    sleep_ms(10)
    wr(REG_CTRL, rd(REG_CTRL) | CTRL_SAVE)
    sleep_ms(5)
    wait_ctrl_clear(CTRL_SAVE)

def badge_main():
    print("\nSpace Unicorn I2C Register Test Tool")
    print("Platform: Tildagon badge (no menu: all tests, then a dump)")
    _init()
    print(_adapter.description)
    snap = _snapshot()
    n = snap[0][REG_N_LEDS_LO] | (snap[0][REG_N_LEDS_HI] << 8)
    print("Settings found: pattern {}, {} LEDs (put back and saved afterwards)".format(
        PATTERNS.get(snap[0][REG_PATTERN], "?"), n))
    try:
        test_all()
        dump_registers()
    finally:
        _restore(snap)
        print("\nSettings put back and saved: pattern {}, {} LEDs".format(
            PATTERNS.get(rd(REG_PATTERN), "?"), rd(REG_N_LEDS_LO) | (rd(REG_N_LEDS_HI) << 8)))

def main():
    print("\nSpace Unicorn I2C Register Test Tool")
    print("Platform: " + _PLATFORM)
    print("Initialising I2C...")
    _init()
    print(_adapter.description)
    print("Target: 0x{:02X}".format(ADDR))

    while True:
        print(MENU)
        try:
            cmd = input("Command: ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if not cmd:
            continue

        try:
            if   cmd == 'q': break
            elif cmd == 's': test_scan()
            elif cmd == 'd': dump_registers()
            elif cmd == 'r': test_all()
            elif cmd == 'p': cmd_set_pattern()
            elif cmd == 'P': cmd_set_palette()
            elif cmd == 'c': cmd_set_colour("Primary",   REG_GLB_G, REG_GLB_R, REG_GLB_B)
            elif cmd == 'C': cmd_set_colour("Secondary", REG_SEC_G, REG_SEC_R, REG_SEC_B)
            elif cmd == 'v': cmd_set_speed()
            elif cmd == 'n': cmd_set_nleds()
            elif cmd == 'a': cmd_set_param1()
            elif cmd == 'b': cmd_set_param2()
            elif cmd == 'e': cmd_toggle_pat_en()
            elif cmd == 'g': cmd_toggle_glb()
            elif cmd == 'L': cmd_set_palette_entry()
            elif cmd == 'i': cmd_set_index()
            elif cmd == 'I': cmd_toggle_idx_en()
            elif cmd == 'f': cmd_set_fallback()
            elif cmd == 't': cmd_set_idle_timeout()
            elif cmd == 'S': cmd_save()
            elif cmd == 'x': cmd_reset()
            else: print("  Unknown command '{}'. Type q to quit.".format(cmd))
        except OSError as exc:
            print("  I2C error: {}".format(exc))
            print("  Check wiring and that the device is powered.")

    print("Bye.")

if _PLATFORM == 'tildagon':
    badge_main()
else:
    main()
