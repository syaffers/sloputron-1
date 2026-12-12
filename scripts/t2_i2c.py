#!/usr/bin/env python3
"""T2, fourth experiment (docs/research/t2_soft_io.md): an I2C master as a thread.

  scripts/t2_i2c.py gen    [--khz 100] [--bytes 512] [-o FILE.s]   the program
  scripts/t2_i2c.py iss    [--khz 100] [--bytes 128] [--twr 500]   against modelled devices
  scripts/t2_i2c.py build  [--seed 1]                  the board design with I2C = 1, once
  scripts/t2_i2c.py teensy                             compile and load teensy/i2c_dev
  scripts/t2_i2c.py run    [--khz 100] [--bytes 512] [--rounds 3] [--stretch 1] [--csv FILE]

The board design (rtl/board/sloputron.sv, I2C = 1) has no I2C hardware: Pmod J2 pins 1 (SCL)
and 2 (SDA) are open-drain bits, the SPI_FLASH addresses:
  store to 0xFFD: SCL pulled low, SDA = bit 15 (0 pulls, 1 lets go)
  store to 0xFFE: SCL let go,     SDA = bit 15
  load from 0xFFC: bit 0 = SDA, bit 1 = SCL, as the pins read
Thread 0 is the master; threads 1-3 idle. A Teensy 4.1 (teensy/i2c_dev) is the bus's
devices: a 24LC256 EEPROM at 0x50 and a BME280 at 0x76, both modelled in software, with
optional clock stretching. The program

  1. addresses 0x23, where nothing answers, and reports the NACK;
  2. reads the BME280's chip ID (register 0xD0: 0x60) and its 26 calibration registers
     (0x88-0xA1), each a write of the register number, a repeated START and a read;
  3. writes --bytes pseudo-random bytes (a 16-bit LFSR) to the EEPROM in 64-byte pages,
     polling after each page until the chip answers again (it is busy for T_WR);
  4. reads them all back in one sequential read;
  5. sends everything over the hardware UART (115,200 baud): the probe's NACK, the ID, the
     calibration bytes, the read-back bytes, the poll count (2 bytes), the number of
     missing ACKs (1 byte, should be 0) and 'E'.

The host checks the bytes, and the Teensy's own counters and the shortest timings it
measured on the wire against the I2C specification (NXP UM10204) for the chosen speed.

Every phase of the clock is timed in instruction slots (4 clocks, 44.4 ns at 90 MHz). After
letting SCL go, the master reads SCL until it is high, so a device holding SCL low (clock
stretching) or a slow rise only lengthens the high phase's start; the high phase is then
counted from when the master saw SCL high.
"""
import argparse, binascii, csv, datetime, json, math, os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import board_sweep as bs  # noqa: E402  (puts the pinned toolchain on PATH)
from t2_softtx import Asm  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, "isa"))
from iss import Board, read_hex  # noqa: E402

CLK_HZ = 90_000_000
SLOT_NS = 4e9 / CLK_HZ          # one instruction of one thread
BUILD = os.path.join(ROOT, "build", "t2i")
ROM_SEED = "build/programs/rom_seed.hex"
PORT = "/dev/ttyUSB1"           # the iCEstick's UART
TEENSY = "/dev/ttyACM0"
EE, BME, NOBODY = 0x50, 0x76, 0x23
CAL0, NCAL = 0x88, 26
SEED = 0xACE1                   # the LFSR's start
POLLS = 0x07E                   # RAM word: the poll counter
RAM_CAL, RAM_BACK = 0x000, 0x100
ARDUINO = os.path.join(ROOT, "tools", "arduino")

# The I2C specification's minimums (UM10204 rev. 7, table 10), ns, and fSCL's maximum (Hz)
SPEC = {
    100: dict(tlow=4700, thigh=4000, tsu_dat=250, thd_sta=4000, tsu_sta=4700, tsu_sto=4000,
              tbuf=4700, fmax=100_000),
    400: dict(tlow=1300, thigh=600, tsu_dat=100, thd_sta=600, tsu_sta=600, tsu_sto=600,
              tbuf=1300, fmax=400_000),
    # Fast-mode Plus: its 120 ns rise time needs pull-ups of about 1 kOhm, not the 22 kOhm
    # (and the iCE40's) on this bus, so a run here is beyond the specification's wiring
    1000: dict(tlow=500, thigh=260, tsu_dat=50, thd_sta=260, tsu_sta=260, tsu_sto=260,
               tbuf=500, fmax=1_000_000),
}
# What the program aims for, ns: above the minimums, so that a clock (low + high + the
# rise) is at most the mode's rate. hd = SDA's hold after SCL falls (the spec asks 0 of a
# master; devices bridge 300 ns of SCL's fall themselves, and so does this master).
TARGET = {
    100: dict(low=5200, high=4600, hd=300, su_sta=4900, hd_sta=4200, su_sto=4200, buf=5000),
    400: dict(low=1400, high=800, hd=300, su_sta=700, hd_sta=700, su_sto=700, buf=1500),
    1000: dict(low=560, high=300, hd=100, su_sta=300, hd_sta=300, su_sto=300, buf=600),
}


def slots(ns):
    return math.ceil(ns / SLOT_NS - 1e-9)


def gen(khz, nbytes):
    assert nbytes % 64 == 0 and 64 <= nbytes <= 512, nbytes
    t = {k: slots(v) for k, v in TARGET[khz].items()}
    a = Asm()

    def call(label):
        a(f"li    r9, lo({label})")
        a(f"ldhi  r9, hi({label})")
        a("jal   r13, r9")

    def const(r, v):
        v &= 0xFFFF
        a(f"li    {r}, {v & 0xFF}")
        if (v ^ (0xFF00 if v & 0x80 else 0)) >> 8:     # li sign-extends the low byte
            a(f"ldhi  {r}, {v >> 8}")

    def wbyte_const(byte, ack_count=True):            # send a constant byte, count a NACK
        a("li    r4, 0")
        a(f"ldhi  r4, {byte}")
        call("wbyte")
        if ack_count:
            a("add   r15, r6")

    def wait_scl():                                   # until SCL reads high: 4 slots
        a.n += 1
        a.label(f"s{a.n}")
        a("ld    r7, [r1]")
        a("shr   r7")
        a("shr   r7")                                 # C = SCL
        a(f"bcc   s{a.n}")

    def putc(r):
        if r != "r8":
            a(f"mov   r8, {r}")
        a("jal   r13, r12")

    a.lines += [f"; T2: I2C master as a thread, {khz} kHz at {CLK_HZ / 1e6:g} MHz; generated by",
                f"; scripts/t2_i2c.py. {nbytes} EEPROM bytes. Slots of {SLOT_NS:.2f} ns: {t}",
                "; r1 I/O base 0xFFC, r2 0xFFFF (SDA let go), r3 0 (SDA low), r4 bits out (from",
                "; bit 15), r5 delay, r6 byte in / ACK, r7 pins, r8 UART byte, r9 scratch / call,",
                "; r10 pointer, r11 count, r12 putc, r13 link, r14 LFSR, r15 missing ACKs"]
    a.label("start")
    a("skip  z, r15")                                 # thread 0 goes on; 1-3 idle
    a("jmp   idle")
    a("li    r1, 0xfc")
    a("li    r2, -1")
    a("li    r3, 0")
    a("st    r2, [r1+2]")                             # both lines let go
    a("li    r12, lo(putc)")
    a("ldhi  r12, hi(putc)")
    a.delay(round(1e-3 * CLK_HZ / 4))                 # 1 ms for the bus to settle

    # 1. nobody at 0x23: expect a NACK
    call("i2c_start")
    wbyte_const(NOBODY << 1, ack_count=False)
    call("i2c_stop")
    putc("r6")
    # 2. the BME280's ID: write 0xD0, repeated START, read one byte, NACK it
    call("i2c_start")
    wbyte_const(BME << 1)
    wbyte_const(0xD0)
    call("i2c_rstart")
    wbyte_const(BME << 1 | 1)
    a("mov   r4, r2")                                 # NACK: the last byte
    call("rbyte")
    call("i2c_stop")
    putc("r6")
    # 3. its calibration registers, into RAM
    call("i2c_start")
    wbyte_const(BME << 1)
    wbyte_const(CAL0)
    call("i2c_rstart")
    wbyte_const(BME << 1 | 1)
    const("r10", RAM_CAL)
    const("r11", -NCAL)
    a.label("cal")
    a("mov   r4, r3")                                 # ACK, but NACK the last one
    a("mov   r9, r11")
    a("add   r9, 1")
    a("skip  nz, r9")
    a("mov   r4, r2")
    call("rbyte")
    a("st    r6, [r10]")
    a("add   r10, 1")
    a("add   r11, 1")                                 # C on the step that reaches 0
    a("bcc   cal")
    call("i2c_stop")
    const("r10", RAM_CAL)
    const("r11", -NCAL)
    a.label("scal")
    a("ld    r8, [r10]")
    putc("r8")
    a("add   r10, 1")
    a("add   r11, 1")
    a("bcc   scal")
    # 4. the EEPROM, a page at a time: address (2 bytes), 64 LFSR bytes, STOP, then poll
    const("r14", SEED)
    a("li    r10, 0")                                 # the EEPROM address
    a.label("page")
    call("i2c_start")
    wbyte_const(EE << 1)
    const("r9", 0xFF00)
    a("mov   r4, r10")
    a("and   r4, r9")                                 # address bits 15..8
    call("wbyte")
    a("add   r15, r6")
    a("mov   r4, r10")
    for _ in range(8):
        a("shl   r4")                                 # address bits 7..0
    call("wbyte")
    a("add   r15, r6")
    a("li    r11, -64")
    a.label("data")
    const("r9", 0xB400)                               # LFSR step; the byte is bits 7..0
    a("shr   r14")
    a("skip  cc")
    a("xor   r14, r9")
    a("mov   r4, r14")
    for _ in range(8):
        a("shl   r4")
    call("wbyte")
    a("add   r15, r6")
    a("add   r11, 1")
    a("bcc   data")
    call("i2c_stop")                                  # the chip writes the page now
    a.label("poll")                                   # until it answers its address again
    call("i2c_start")
    wbyte_const(EE << 1, ack_count=False)
    call("i2c_stop")
    a("skip  nz, r6")
    a("jmp   polled")
    a(f"li    r9, {POLLS}")
    a("ld    r0, [r9]")
    a("add   r0, 1")
    a("st    r0, [r9]")
    a("jmp   poll")
    a.label("polled")
    a("add   r10, 64")
    const("r9", nbytes)
    a("xor   r9, r10")
    a("skip  z, r9")
    a("jmp   page")
    # 5. read them back: address 0, repeated START, nbytes in one read
    call("i2c_start")
    wbyte_const(EE << 1)
    wbyte_const(0)
    wbyte_const(0)
    call("i2c_rstart")
    wbyte_const(EE << 1 | 1)
    const("r10", RAM_BACK)
    const("r11", -nbytes)
    a.label("back")
    a("mov   r4, r3")
    a("mov   r9, r11")
    a("add   r9, 1")
    a("skip  nz, r9")
    a("mov   r4, r2")
    call("rbyte")
    a("st    r6, [r10]")
    a("add   r10, 1")
    a("add   r11, 1")
    a("bcc   back")
    call("i2c_stop")
    const("r10", RAM_BACK)
    const("r11", -nbytes)
    a.label("sback")
    a("ld    r8, [r10]")
    putc("r8")
    a("add   r10, 1")
    a("add   r11, 1")
    a("bcc   sback")
    # 6. the poll count (low byte first), missing ACKs, 'E', all LEDs
    a(f"li    r10, {POLLS}")                          # (putc uses r9)
    a("ld    r8, [r10]")
    putc("r8")
    a("ld    r8, [r10]")
    for _ in range(8):
        a("shr   r8")
    putc("r8")
    putc("r15")
    a("li    r8, 'E'")
    putc("r8")
    a("li    r9, 0x1f")
    a("st    r9, [r1+3]")
    a.label("idle")
    a("jmp   idle")

    # ---- the bus routines (leaves: link r13, return with jal r0, r13) --------------------
    # Positions are counted in slots from the store that started the phase.
    a.label("i2c_start")                              # bus idle (both high) -> SCL low, SDA low
    a("st    r3, [r1+2]")                             # SDA falls while SCL is high: START
    a.delay(t["hd_sta"] - 1)
    a("st    r3, [r1+1]")                             # SCL low
    a("jal   r0, r13")

    a.label("i2c_rstart")                             # after a ninth clock (SCL low, SDA let go)
    a("st    r2, [r1+1]")
    a.delay(t["low"] - 1)
    a("st    r2, [r1+2]")                             # SCL let go
    wait_scl()
    a.delay(max(0, t["su_sta"] - 4))
    a("st    r3, [r1+2]")                             # SDA falls while SCL is high: START
    a.delay(t["hd_sta"] - 1)
    a("st    r3, [r1+1]")                             # SCL low
    a("jal   r0, r13")

    a.label("i2c_stop")                               # after a ninth clock (SCL low)
    a.delay(max(0, t["hd"] - 1))
    a("st    r3, [r1+1]")                             # SDA low while SCL is low
    a.delay(t["low"] - 1)
    a("st    r3, [r1+2]")                             # SCL let go
    wait_scl()
    a.delay(max(0, t["su_sto"] - 4))
    a("st    r2, [r1+2]")                             # SDA rises while SCL is high: STOP
    a.delay(t["buf"])                                 # the bus is free after tBUF
    a("jal   r0, r13")

    # wbyte: r4 = the byte in bits 15..8; out r6 = 0 (ACK) or 1 (NACK). SCL low on entry
    # and exit. Each bit: SDA set hd after SCL fell, SCL let go `low` after it fell, SCL
    # pulled low `high` after the master saw it high. The ninth clock lets SDA go (r2) and
    # reads it.
    a.label("wbyte")
    for bit in range(9):
        v = "r4" if bit < 8 else "r2"
        hd = t["hd"] - (2 if bit else 0)              # after the SCL-low store and shl
        a.delay(max(0, hd))
        a(f"st    {v}, [r1+1]")                       # SDA (SCL low)
        a.delay(max(0, t["low"] - max(hd, 0) - (2 if bit else 0) - 1))
        a(f"st    {v}, [r1+2]")                       # SCL let go
        wait_scl()
        if bit == 8:
            a("ld    r6, [r1]")                       # bit 0: SDA, the device's ACK
        a.delay(max(0, t["high"] - 4 - (bit == 8)))
        a(f"st    {v}, [r1+1]")                       # SCL low, SDA unchanged
        if bit < 8:
            a("shl   r4")
    a("and   r6, 1")
    a("jal   r0, r13")

    # rbyte: out r6 = the byte; bit 15 of r4 is the master's ninth bit (0 ACK, 1 NACK).
    # SCL low and SDA let go on entry and exit.
    a.label("rbyte")
    a("li    r6, 0")
    h1 = max(0, t["high"] // 2 - 4)
    for bit in range(8):
        a.delay(max(0, t["low"] - 1 - (1 if bit == 0 else 0)))
        a("st    r2, [r1+2]")                         # SCL let go
        wait_scl()
        a.delay(h1)
        a("ld    r7, [r1]")                           # bit 0: SDA
        a("shr   r7")
        a("rcl   r6")
        a.delay(max(0, t["high"] - 4 - h1 - 3))
        a("st    r2, [r1+1]")                         # SCL low
    a.delay(max(0, t["hd"] - 1))
    a("st    r4, [r1+1]")                             # the ACK bit
    a.delay(max(0, t["low"] - t["hd"] - 1))
    a("st    r4, [r1+2]")
    wait_scl()
    a.delay(max(0, t["high"] - 4))
    a("st    r4, [r1+1]")                             # SCL low
    a.delay(max(0, t["hd"] - 1))
    a("st    r2, [r1+1]")                             # let SDA go for the device
    a("jal   r0, r13")

    a.label("putc")                                   # send r8's low byte when the UART is free
    a("ld    r9, [r1+1]")
    a("shr   r9")
    a("bcs   putc")
    a("st    r8, [r1]")
    a("jal   r0, r13")
    return "\n".join(a.lines) + "\n"


def assemble(khz, nbytes, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    name = f"i2c_{khz}k_{nbytes}"
    src, hexf = os.path.join(out_dir, name + ".s"), os.path.join(out_dir, name + ".hex")
    open(src, "w").write(gen(khz, nbytes))
    subprocess.run([sys.executable, os.path.join(ROOT, "isa", "asm.py"), src, "-o", hexf],
                   check=True, capture_output=True)
    return hexf


def lfsr(n, x=SEED):
    out = []
    for _ in range(n):
        c, x = x & 1, x >> 1
        if c:
            x ^= 0xB400
        out.append(x & 0xFF)
    return bytes(out)


def bme_reg(r):
    return 0x60 if r == 0xD0 else (r ^ 0x5A) & 0xFF


def expected(nbytes, polls):
    """The UART bytes the program should send, given its poll count."""
    cal = bytes(bme_reg(CAL0 + i) for i in range(NCAL))
    return bytes([1, 0x60]) + cal + lfsr(nbytes) + bytes([polls & 0xFF, polls >> 8, 0]) + b"E"


def expected_counts(nbytes, polls):
    """The Teensy's counters for one run."""
    p = nbytes // 64
    starts = 4 + 2 * p + polls
    return dict(starts=starts, rstarts=3, stops=starts, acks=6 + 2 * p, nacks=1 + polls,
                polls=polls, rx=4 + 66 * p, tx=1 + NCAL + nbytes, writes=p, timeouts=0, missed=0)


class Devices:
    """The Teensy's devices, as a model on the ISS's bus (the same behaviour, written again):
    reacts to every edge of the wired lines at once; stretching and T_WR in clocks."""

    def __init__(self, bus, twr_us, stretch):
        self.bus, self.twr, self.stretch = bus, twr_us * CLK_HZ // 1_000_000, stretch
        self.ee, self.ee_ptr, self.ee_busy_until = bytearray([0xFF] * 32768), 0, -1
        self.bme_ptr, self.rng = 0, 1
        self.c = dict(starts=0, rstarts=0, stops=0, acks=0, nacks=0, polls=0, rx=0, tx=0,
                      writes=0, timeouts=0, missed=0, stretches=0)
        self.mode = "idle"

    def xs(self):
        r = self.rng
        r ^= (r << 13) & 0xFFFFFFFF
        r ^= r >> 17
        r ^= (r << 5) & 0xFFFFFFFF
        self.rng = r
        return r

    def maybe_stretch(self):
        if self.stretch and not self.xs() & 3:
            self.bus.hold_scl(self.bus.clock + (1 + self.xs() % 40) * CLK_HZ // 1_000_000)
            self.c["stretches"] += 1

    def start(self, repeated):
        self.c["rstarts" if repeated else "starts"] += 1
        if repeated and self.mode == "wdata":
            self.latch = {}
        self.mode, self.bits, self.val = "addr", 0, 0

    def stop(self):
        self.c["stops"] += 1
        if self.mode == "wdata" and self.dev == EE and self.latch:
            for i, v in self.latch.items():
                self.ee[self.page + i] = v
            self.ee_busy_until = self.bus.clock + self.twr
            self.c["writes"] += 1
        self.mode = "idle"
        self.bus.s_sda = 1

    def rise(self, sda):
        if self.mode in ("addr", "wdata"):
            self.val, self.bits = (self.val << 1) | sda, self.bits + 1
        elif self.mode == "mack":
            self.master_ack = sda == 0

    def fall(self):
        m = self.mode
        if m in ("addr", "wdata") and self.bits == 8:
            b = self.val
            if m == "addr":
                self.dev, self.reading = b >> 1, b & 1
                ack = (self.dev == EE and self.bus.clock >= self.ee_busy_until) or self.dev == BME
                if self.dev == EE and not ack:
                    self.c["polls"] += 1
                self.c["acks" if ack else "nacks"] += 1
                self.n, self.latch = 0, {}
                self.after = ("read" if self.reading else "write") if ack else "ignore"
            else:
                self.c["rx"] += 1
                if self.dev == EE:
                    if self.n == 0:
                        self.ee_ptr = (b & 0x7F) << 8
                    elif self.n == 1:
                        self.ee_ptr |= b
                        self.page, self.latch = self.ee_ptr & 0x7FC0, {}
                    else:
                        i = self.ee_ptr & 63
                        self.latch[i] = b
                        self.ee_ptr = self.page | ((i + 1) & 63)
                elif self.n == 0:
                    self.bme_ptr = b
                self.n += 1
                ack, self.after = True, "write"
            self.bus.s_sda = 0 if ack else 1
            self.mode = "ack9"
        elif m == "ack9":                              # our ninth clock is over
            self.bus.s_sda = 1
            if self.after == "ignore":
                self.mode = "ignore"
            elif self.after == "write":
                self.maybe_stretch()
                self.mode, self.bits, self.val = "wdata", 0, 0
            else:
                self.maybe_stretch()
                self.send_byte()
        elif m == "tx":
            if self.bits < 8:
                self.bus.s_sda = (self.byte >> (7 - self.bits)) & 1
                self.bits += 1
            else:
                self.bus.s_sda, self.mode, self.master_ack = 1, "mack", False
        elif m == "mack":
            if self.master_ack:
                self.maybe_stretch()
                self.send_byte()
            else:
                self.mode = "ignore"

    def send_byte(self):
        if self.dev == EE:
            self.byte, self.ee_ptr = self.ee[self.ee_ptr], (self.ee_ptr + 1) & 0x7FFF
        else:
            self.byte, self.bme_ptr = bme_reg(self.bme_ptr), (self.bme_ptr + 1) & 0xFF
        self.c["tx"] += 1
        self.mode, self.bits = "tx", 1
        self.bus.s_sda = (self.byte >> 7) & 1


class I2CBoard(Board):
    """The ISS board with the I2C pins: open drain, the wired lines = master AND devices.
    Times every edge (clocks) and keeps the shortest of each I2C interval."""

    def __init__(self, words, twr_us=500, stretch=True):
        super().__init__(words)
        self.m_scl = self.m_sda = self.s_scl = self.s_sda = 1
        self.stretch_until = None
        self.dev = Devices(self, twr_us, stretch)
        self.mins = {}
        self.t = dict(fall=None, rise=None, sda=None, start=None, stop=None)
        self.errors = []

    def lines(self):
        return self.m_scl & self.s_scl, self.m_sda & self.s_sda

    def hold_scl(self, until):
        self.s_scl, self.stretch_until = 0, until

    def _min(self, k, v):
        if v is not None and (k not in self.mins or v < self.mins[k]):
            self.mins[k] = v

    def _settle(self):
        if self.s_scl == 0 and self.clock >= self.stretch_until:
            old = self.lines()
            self.s_scl = 1
            self._edges(old, by_master=False)

    def _edges(self, old, by_master):
        scl0, sda0 = old
        scl, sda = self.lines()
        now, t = self.clock, self.t
        if scl != scl0 and sda != sda0:
            self.errors.append(f"clock {now}: SCL and SDA changed together")
        if sda != sda0:
            if scl:                                    # with SCL high: START or STOP
                if sda == 0:
                    rep = self.dev.mode not in ("idle",)
                    if rep:
                        self._min("tsu_sta", now - t["rise"])
                    elif t["stop"] is not None:
                        self._min("tbuf", now - t["stop"])
                    t["start"] = now
                    self.dev.start(rep)
                else:
                    self._min("tsu_sto", now - t["rise"])
                    t["stop"] = now
                    self.dev.stop()
            elif by_master:
                t["sda"] = now
        if scl != scl0:
            if scl:
                if t["fall"] is not None:
                    self._min("tlow", now - t["fall"])
                if t["sda"] is not None and t["fall"] is not None and t["sda"] >= t["fall"]:
                    self._min("tsu_dat", now - t["sda"])
                t["rise"] = now
                self.dev.rise(sda)
            else:
                if t["rise"] is not None and (t["start"] is None or t["rise"] > t["start"]):
                    self._min("thigh", now - t["rise"])
                if t["start"] is not None and (t["fall"] is None or t["fall"] < t["start"]):
                    self._min("thd_sta", now - t["start"])
                t["fall"] = now
                old2 = self.lines()
                self.dev.fall()                        # the devices may answer on SDA
                if self.lines() != old2:
                    self._edges(old2, by_master=False)

    def store(self, thread, addr, v):
        a = addr & self.da_mask
        if a & 0x800 and a & 3 in (1, 2):
            self._settle()
            old = self.lines()
            self.m_scl, self.m_sda = int(a & 3 == 2), (v >> 15) & 1
            self._edges(old, by_master=True)
            return
        super().store(thread, addr, v)

    def load(self, addr):
        a = addr & self.da_mask
        if a & 0x800 and a & 3 == 0:
            self._settle()
            scl, sda = self.lines()
            return scl << 1 | sda
        return super().load(addr)


def check_timing(mins_ns, khz):
    """[(name, measured ns, minimum ns, ok)] against the specification."""
    s = SPEC[khz]
    return [(k, mins_ns.get(k), s[k], mins_ns.get(k) is not None and mins_ns[k] >= s[k])
            for k in ("tlow", "thigh", "tsu_dat", "thd_sta", "tsu_sta", "tsu_sto", "tbuf")]


def iss_check(khz, nbytes, twr_us, stretch=True):
    b = I2CBoard(read_hex(assemble(khz, nbytes, os.path.join(BUILD, "programs"))), twr_us, stretch)
    while b.led != 0x1F and b.clock < 400_000_000:
        b.run(200_000)
    got = bytes(b.tx)
    polls = got[-4] | got[-3] << 8 if len(got) >= 4 else -1
    mins = {k: v * 1e9 / CLK_HZ for k, v in b.mins.items()}
    want = expected_counts(nbytes, polls)
    counts_ok = all(b.dev.c[k] == v for k, v in want.items())
    timing = check_timing(mins, khz)
    ok = (got == expected(nbytes, polls) and polls > 0 and counts_ok and not b.errors
          and all(x[3] for x in timing))
    return dict(ok=ok, bytes_ok=got == expected(nbytes, polls), polls=polls, counts=b.dev.c,
                counts_ok=counts_ok, timing=timing, errors=b.errors[:5], clocks=b.clock)


def build(seed):
    os.makedirs(BUILD, exist_ok=True)
    subprocess.run(["make", "-s", ROM_SEED], cwd=ROOT, check=True)
    divr, divf, divq, filt, f = bs.pll(CLK_HZ / 1e6)
    assert round(f * 1e6) == CLK_HZ, f"the PLL makes {f} MHz, not {CLK_HZ / 1e6}"
    g = dict(CLK_HZ=CLK_HZ, PLL_DIVR=divr, PLL_DIVF=divf, PLL_DIVQ=divq, PLL_FILTER=filt, I2C=1)
    gs = " ".join(f"-G {k}={v}" for k, v in g.items()) + f' -G ROM="{ROM_SEED}"'
    bs.sh(["yosys", "-q", "-m", "slang", "-l", f"{BUILD}/yosys.log", "-p",
           f"read_slang {' '.join(bs.SRC)} --top sloputron {gs}; synth_ice40 -top sloputron -json {BUILD}/synth.json"])
    bs.sh(["nextpnr-ice40", "--hx1k", "--package", "tq144", "--pcf", "board/icestick.pcf",
           "--freq", "100", "--timing-allow-fail", "--seed", str(seed), "--json",
           f"{BUILD}/synth.json", "--asc", f"{BUILD}/top.asc", "--report", f"{BUILD}/pnr.json",
           "-l", f"{BUILD}/nextpnr.log", "-q"])
    r = json.load(open(f"{BUILD}/pnr.json"))
    fmax = min(v["achieved"] for v in r["fmax"].values())
    print(f"I2C board: {r['utilization']['ICESTORM_LC']['used']} LC, "
          f"{r['utilization']['ICESTORM_RAM']['used']} BRAM, nextpnr {fmax:.1f} MHz (seed {seed})")


def arduino_env():
    e = dict(os.environ)
    e.update(ARDUINO_DIRECTORIES_DATA=f"{ARDUINO}/data", ARDUINO_DIRECTORIES_DOWNLOADS=f"{ARDUINO}/dl",
             ARDUINO_DIRECTORIES_USER=f"{ARDUINO}/user")
    return e


def teensy_load():
    out = os.path.join(BUILD, "teensy")
    subprocess.run([f"{ARDUINO}/arduino-cli", "compile", "-b", "teensy:avr:teensy41", "--warnings", "all",
                    "--output-dir", out, os.path.join(ROOT, "teensy", "i2c_dev")],
                   check=True, env=arduino_env(), capture_output=True)
    subprocess.run(["teensy_loader_cli", "--mcu=TEENSY41", "-w", "-s", f"{out}/i2c_dev.ino.hex"],
                   check=True, capture_output=True)
    time.sleep(3)
    print("teensy/i2c_dev loaded")


class Teensy:
    def __init__(self, port=TEENSY):
        import serial
        self.p = serial.Serial(port, 115200, timeout=2)
        time.sleep(0.2)
        self.p.reset_input_buffer()

    def cmd(self, line):
        self.p.write(line.encode() + b"\n")
        r = self.p.readline().decode().strip()
        if not r:
            raise RuntimeError(f"no answer from the Teensy to {line!r}")
        return r


def session(nbytes, twr_us, stretch):
    """Under sg dialout: set up the devices, restart the FPGA (iceprog -t), read what the
    program sends, then the Teensy's counters."""
    import serial
    want = 1 + 1 + NCAL + nbytes + 4
    te = Teensy()
    for c in ("z", f"w{twr_us}", f"s{stretch}"):
        assert te.cmd(c) == "ok", c
    with serial.Serial(PORT, 115200, timeout=0.5) as p:
        t0 = time.monotonic()
        while p.read(65536) and time.monotonic() - t0 < 30:
            pass
        p.reset_input_buffer()
        te.cmd("z")                                    # nothing from before the restart
        bs.sh(["iceprog", "-t"], group="plugdev", capture_output=True)
        got, t0 = bytearray(), time.monotonic()
        while len(got) < want and time.monotonic() - t0 < 20:
            got += p.read(want - len(got))
    time.sleep(0.05)
    stats = json.loads(te.cmd("r"))
    crc = te.cmd(f"c{nbytes}").split()[1]
    return dict(got=bytes(got).hex(), stats=stats, crc=crc)


def run(khz, nbytes, rounds, stretch, twr_us, csv_path):
    hexf = assemble(khz, nbytes, os.path.join(BUILD, "programs"))
    asc, binf = os.path.join(BUILD, "s.asc"), os.path.join(BUILD, "s.bin")
    with open(os.path.join(BUILD, "top.asc")) as fi, open(asc, "w") as fo:
        subprocess.run(["icebram", os.path.join(ROOT, ROM_SEED), hexf], stdin=fi, stdout=fo, check=True)
    bs.sh(["icepack", asc, binf])
    bs.sh(["iceprog", binf], group="plugdev", capture_output=True)
    rows = []
    for rd in range(rounds):
        q = subprocess.run(["sg", "dialout", "-c", f"{sys.executable} {__file__} _session {nbytes} {twr_us} {stretch}"],
                           capture_output=True, text=True)
        if q.returncode:
            sys.exit(q.stderr)
        r = json.loads(q.stdout.strip().splitlines()[-1])
        got, st = bytes.fromhex(r["got"]), r["stats"]
        polls = got[-4] | got[-3] << 8 if len(got) >= 4 else -1
        bytes_ok = got == expected(nbytes, polls)
        want = expected_counts(nbytes, polls)
        bad_counts = {k: (st[k], v) for k, v in want.items() if st[k] != v}
        crc_ok = r["crc"] == f"{binascii.crc32(lfsr(nbytes)):08x}"
        timing = check_timing(st, khz)
        fscl = 1e9 / st["period"] if st["period"] > 0 else 0
        ok = bytes_ok and crc_ok and not bad_counts and all(x[3] for x in timing) and \
            fscl <= SPEC[khz]["fmax"] and polls > 0
        row = dict(date=datetime.date.today().isoformat(), mhz=CLK_HZ / 1e6, khz=khz, bytes=nbytes,
                   stretch=stretch, twr_us=twr_us, round=rd + 1, uart_bytes=len(got),
                   bytes_ok=bytes_ok, eeprom_crc_ok=crc_ok, polls=polls, stretches=st["stretches"],
                   bad_counts=json.dumps(bad_counts) if bad_counts else "",
                   fscl_khz=round(fscl / 1000, 1),
                   **{k: st[k] for k in ("tlow", "thigh", "tsu_dat", "thd_sta", "tsu_sta", "tsu_sto", "tbuf")},
                   result="PASS" if ok else "FAIL")
        rows.append(row)
        print(" ".join(f"{k} {v}" for k, v in row.items()), flush=True)
    if csv_path:
        new = not os.path.exists(csv_path)
        with open(csv_path, "a", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            if new:
                w.writeheader()
            w.writerows(rows)
    return all(r["result"] == "PASS" for r in rows)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "_session":
        print(json.dumps(session(int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]))))
        return
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["gen", "iss", "build", "teensy", "run"])
    p.add_argument("--khz", type=int, default=100, choices=sorted(SPEC))
    p.add_argument("--bytes", type=int)
    p.add_argument("--twr", type=int, default=5000, help="the EEPROM's write time, us (iss: 500)")
    p.add_argument("--stretch", type=int, default=1, choices=[0, 1])
    p.add_argument("-o", "--out")
    p.add_argument("--seed", type=int, default=1, help="nextpnr seed (build)")
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--csv")
    a = p.parse_args()
    if a.cmd == "gen":
        text = gen(a.khz, a.bytes or 512)
        (open(a.out, "w").write(text) if a.out else sys.stdout.write(text))
    elif a.cmd == "iss":
        twr = a.twr if "--twr" in sys.argv else 500
        r = iss_check(a.khz, a.bytes or 128, twr, bool(a.stretch))
        print(f"{a.khz} kHz, {a.bytes or 128} bytes: UART bytes {'right' if r['bytes_ok'] else 'WRONG'}, "
              f"{r['polls']} polls, device counters {'right' if r['counts_ok'] else 'WRONG ' + str(r['counts'])}, "
              f"{r['counts']['stretches']} stretches, {r['clocks'] / CLK_HZ * 1e3:.1f} ms")
        for k, v, m, ok in r["timing"]:
            print(f"  {k:8s} {v:8.0f} ns  (minimum {m})  {'ok' if ok else 'TOO SHORT'}")
        for e in r["errors"]:
            print("  " + e)
        print("PASS" if r["ok"] else "FAIL")
        sys.exit(0 if r["ok"] else 1)
    elif a.cmd == "build":
        build(a.seed)
    elif a.cmd == "teensy":
        teensy_load()
    else:
        sys.exit(0 if run(a.khz, a.bytes or 512, a.rounds, a.stretch, a.twr, a.csv) else 1)


if __name__ == "__main__":
    main()
