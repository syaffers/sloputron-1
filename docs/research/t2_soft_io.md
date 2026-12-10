# T2 — I/O done by threads instead of hardware

**Status:** taken up (D-017, 2026-12-09). Both halves of the UART done as threads
(experiments 1 and 2, 2026-12-09/10): the board runs the demo with no UART hardware.
The owner decided (2026-12-10): the board keeps the hardware UART by default; the software
UART stays a parameter (see "Decision").
All figures: OSS CAD Suite 2026-11-01 (Yosys 0.70+286, nextpnr-ice40 0.11.1-85-ga2c64799),
linux-aarch64, one iCEstick.

## The idea
A UART transmitter is a small machine that holds a pin high, then low for one bit time
(the start bit), then the byte's 8 bits one at a time, then high again (the stop bit). On
the board it is hardware: `rtl/lib/uart_tx.sv`, a bit counter and a clock divider.

A thread can do the same by writing the pin itself at the right moments ("bit-banging").
On most CPUs that is fragile: an interrupt, a cache miss or another task moves the moments.
On this CPU it is exact. Every thread finishes one instruction every 4 clocks, whatever the
others do, and T1 proves it on the RTL (Theorem 1). So the time of every pin change follows
from the program alone, and the ISS can check it before the program ever runs.

## Experiment 1: the transmitter (2026-12-09)

**Hardware.** `rtl/board/sloputron.sv` has a parameter `SOFT_TX`. With 1, the transmitter
is removed and a store to `UART_TX` (0xFFC) copies bit 0 of the data to the TX pin: one
flip-flop. The receiver stays.

**Software.** Thread 0 keeps a word x = start bit, 8 data bits, stop bit:
(byte << 1) | 0x200. Each bit is two instructions and a pause:

```
st  x, [p]      ; the pin takes bit 0 of x
shr x           ; the next bit moves into bit 0
<pause>         ; a counted loop, to the next bit's moment
```

Nothing in it depends on the byte's value (no skip and no branch on data), so every byte
takes the same time. `scripts/t2_softtx.py gen --baud B` writes the program for any rate.
At 90 MHz a thread runs 22.5 million instructions per second, so one bit at 115,200 baud is
195.3 instructions. A rate that is not a whole number of instructions per bit is handled by
placing bit k at round(k × 195.3) instructions after the start bit, so no bit is ever more
than half an instruction (2 clocks) away from its ideal moment. The next byte is prepared
during the stop bit. Threads 1–3 idle in this test.

**The timing contract, checked before running.** `scripts/t2_softtx.py iss` runs the
program in the Python ISS, records the clock of every store to the pin, and decodes the
line as an ideal receiver would. For every rate from 9,600 baud to 8 Mbaud the worst edge
is 2.0 clocks from its ideal moment, and every byte decodes. 12 Mbaud at 90 MHz is refused:
it needs 1.875 instructions per bit, and a bit takes at least 2 (`st` and `shr`).

**On the board.** One build (seed 1), the program for each rate swapped in by icebram
(D-016), then flashed. The host (the FT2232H's second channel, pyserial) reads for 10 s and
checks that every byte is the previous one plus 1 (mod 256), after the first half second,
which holds the restart and the FT2232H's own buffer. The rates are the ones the FT2232H
really makes (12 MHz ÷ a divisor in eighths). 3 rounds per rate; data in
[`t2_softtx.csv`](t2_softtx.csv).

| Clock | Baud | Instructions per bit | Bytes per second, expected / measured (3 rounds) | Bad bytes | Result |
|---|---:|---:|---|---:|---|
| 90 MHz | 115,246 | 195.2 | 11,527 / 11,522–11,526 | 0 | 3 of 3 pass |
| 90 MHz | 230,216 | 97.7 | 23,030 / 23,011–23,020 | 0 | 3 of 3 |
| 90 MHz | 461,538 | 48.8 | 46,107 / 46,094–46,105 | 0 | 3 of 3 |
| 90 MHz | 923,077 | 24.4 | 92,213 / 92,232–92,244 | 0 | 3 of 3 |
| 90 MHz | 1,000,000 | 22.5 | 100,000 / 99,984–100,003 | 0 | 3 of 3 |
| 90 MHz | 2,000,000 | 11.25 | 200,893 / 200,882–200,908 | 0 | 3 of 3 |
| 90 MHz | 3,000,000 | 7.5 | 300,000 / 299,998–300,011 | 0 | 3 of 3 |
| 90 MHz | 4,000,000 | 5.6 | 394,737 / 394,740–394,783 | 0 | 3 of 3 |
| 90 MHz | 6,000,000 | 3.75 | 562,500 / 562,493–562,522 | 0 | 3 of 3 |
| 90 MHz | 8,000,000 | 2.8 | 725,806 / 725,804–725,847 | 0 | 3 of 3 |
| 96 MHz | 12,000,000 | 2.0 | 1,000,000 / 999,993–1,000,068 | 0 | 3 of 3 |

All 33 runs pass: 98.7 million bytes, none wrong. 12 Mbaud is the FT2232H's highest rate;
it needs exactly 2 instructions per bit, so a 96 MHz clock (still below nextpnr's figure
for that build, 115.3 MHz on seed 1). The measured byte rates match the ISS's prediction to
within 0.05%, timed by the host. Where a rate is not a whole number of instructions per
byte the frame is rounded, so the expected rate is not exactly baud ÷ 10.

**Cells** (16 seeds, 90 MHz board design):

| | Cells | nextpnr median / worst |
|---|---:|---|
| Board design, hardware transmitter | 407 | 115.0 / 108.3 MHz |
| Board design, `SOFT_TX` | 371 | 114.3 / 107.7 MHz |

**The transmitter is 36 cells; a thread does its job with one flip-flop.** The hardware
one sends at a fixed 115,200 baud; the thread sends at any rate up to 11.25 Mbaud at
90 MHz.

## Experiment 2: the receiver, and the whole demo on threads (2026-12-10)

**Hardware.** A second parameter, `SOFT_RX`. With 1, the receiver is removed and a load from
`UART_RX` (0xFFE) returns the RX pin in bit 0, after two flip-flops against metastability
(the hardware receiver had the same two). With `SOFT_TX` and `SOFT_RX` both 1 the board has
no UART hardware at all.

**Software.** `scripts/t2_softuart.py gen --baud B` writes the demo for one rate, with every
thread busy:

| Thread | Job |
|---|---|
| 0 | transmitter: sends each byte of a ring buffer in RAM, with experiment 1's timing |
| 1 | receiver: finds each start bit, samples the 8 data bits, puts the byte in the ring |
| 2 | CRC-16 of "123456789", then the banner `sloputron-1 crc16=29B1` into the ring |
| 3 | counts on the LEDs |

So the board does what the hardware-UART demo does: prints the banner and echoes every
byte. In experiment 1 threads 1-3 were idle; here all four run.

The receiver waits in a 3-instruction loop:

```
poll: ld   r4, [r3]     ; the RX pin
      skip z, r4        ; low: a start bit; skip the jump
      jmp  poll
```

It sees the line every 3 instructions (12 clocks), so the start edge lies somewhere in the
3 slots before the load that saw it low; the receiver assumes the middle. Bit k is then
sampled at round((k + 1.5) N - 1.5) instructions after that load (N = instructions per bit),
which aims at the middle of the bit. Each sample is three instructions, `ld` (the pin),
`shr` (pin into the carry flag) and `rcr` (carry into the byte), so N must be at least 3.
The ring pointer's update fills the spare slots between samples. After the last sample the
receiver stores the byte and polls again from the middle of the stop bit. That must happen
before the next start bit can begin; at 90 MHz this is what limits the rate.

A ring word holds the byte in bits 15..8 and a nonzero low byte, so 0 means empty, and the
transmitter clears each word it takes. The transmitter's timing within a byte depends on
nothing but the program; the gap between bytes waits for the ring.

**Checked before running.** `scripts/t2_softuart.py iss` runs the demo in the Python ISS
with a modelled host: 300 random bytes sent back to back (enough to wrap the ring), at a
random start phase, with the host's clock exact or 2% fast or slow. It decodes the TX pin
as an ideal receiver would and requires the banner and then every byte, in order. It also
records each receiver sample's distance from the middle of its bit. At 90 MHz:

| Baud | Instructions per bit | Worst sample, host clock exact (8 runs) | Worst sample, host ±2% (24 runs) | Echo |
|---:|---:|---:|---:|---|
| 115,246 | 195.2 | 1.0% of a bit | 18.1% (6 runs) | right |
| 1,000,000 | 22.5 | 7.8% | 25.3% | right |
| 2,000,000 | 11.25 | 16.7% | 30.8% | right |
| 3,000,000 | 7.5 | 23.3% | 39.5% | right |
| 4,000,000 | 5.6 | 34.4% | 48.3% | right |

A sample 50% from the middle is on the bit's edge. The receiver's own error is at most 6
clocks (the poll window) plus 2 (rounding); a host clock 2% off adds 2% per bit, up to 19%
at the last bit. 6 Mbaud at 90 MHz is refused: the receiver would poll again half an
instruction after the next start bit can begin. At 120 MHz 6 Mbaud gives 48.0% (24 runs,
right). At 135 MHz 8 Mbaud gives 47.0% with an exact host clock, and goes wrong with the
host 2% off: it has no margin. 12 Mbaud would need about 192 MHz.

**On the board.** One build at 90 MHz (seed 1; 120 and 135 MHz builds for the fast rates),
the program for each rate swapped in by icebram. Each round restarts the FPGA, checks the
banner, then sends 16,000-16,384 random bytes in chunks and checks every echoed byte
(chunks of 32 bytes, as `make uart-test`, and of 200 bytes, back to back). Data in
[`t2_softuart.csv`](t2_softuart.csv).

| Clock | Baud | Instructions per bit | Chunk | Rounds | Result |
|---|---:|---:|---:|---:|---|
| 90 MHz | 115,246 | 195.2 | 32 / 200 | 3 / 3 | all pass |
| 90 MHz | 230,216 | 97.7 | 32 | 3 | all pass |
| 90 MHz | 461,538 | 48.8 | 32 | 3 | all pass |
| 90 MHz | 923,077 | 24.4 | 32 | 3 | all pass |
| 90 MHz | 1,000,000 | 22.5 | 32 / 200 | 3 / 3 | all pass |
| 90 MHz | 2,000,000 | 11.25 | 32 | 3 | all pass |
| 90 MHz | 3,000,000 | 7.5 | 32 | 3 | all pass |
| 90 MHz | 4,000,000 | 5.6 | 32 / 200 | 3 / 3 | all pass |
| 120 MHz | 6,000,000 | 5.0 | 32 | 3 | all pass |
| 135 MHz | 6,000,000 | 5.6 | 32 | 3 | all pass |
| 135 MHz | 8,000,000 | 4.2 | 32 | 3 | all pass (no margin in the ISS) |

All 42 rounds pass: 681,216 bytes received and sent back, none wrong, and the banner right
every time (so thread 2's CRC ran correctly beside the UART threads). The 120 and 135 MHz
clocks are above nextpnr's figure for the build (124.6 MHz, seed 1) and below the chip's
measured limit (Phase 4, median 175.5 MHz over 16 placements). A clock more than a few
percent off would garble the echo, since the program's timing is computed for it.

**A bug the board found and the ISS did not.** The first board sweep failed once in 3
rounds at 115,200 and 230,400 baud, always at byte 264. The ring was at 0x100-0x1FF and
wrapped with `and 0x1FF`, which takes 0x1FF + 1 to 0x000, not 0x100. Both threads wrapped
alike, but at 0x020 the transmitter met the start-up variable `WR` and sent it as a byte.
At fast rates the receiver had already overwritten it, which is why only slow rates failed.
The ISS sent 24 bytes, too few to wrap. Fixed (ring at 0x000-0x0FF, mask 0xFF, `WR` at
0x200), and the ISS now sends 300 bytes. The results above are all after the fix.

**Cells** (16 seeds each, 90 MHz board design, the same RTL):

| Board design | Cells | nextpnr median / worst |
|---|---:|---|
| Hardware UART (default) | 407 | 120.5 / 107.7 MHz |
| `SOFT_TX` (experiment 1) | 371 | 114.3 / 107.7 MHz |
| `SOFT_RX` | 337 | 120.7 / 107.7 MHz |
| Both: no UART hardware | **301** | 120.2 / 109.4 MHz |

The receiver is 70 cells, the transmitter 36: the UART is **106 cells, 26% of the board
design**. nextpnr's clock does not change: the default design's own median moved from 115.0
to 120.5 MHz only because the parameter renamed its cells (same logic, new placement), and
all four sit within that spread. The `SOFT_TX` row is experiment 1's, before the rename.

## What it costs
- **Two threads of four, permanently.** The receiver must always be polling, so thread 1
  does nothing else. The transmitter spends its time in delay loops; at 115,200 baud that
  is about 193 of every 195 instructions. Those slots could do other work only if that work
  is timed exactly and checked, which no program here does yet. With the hardware UART
  one thread polls a status bit between its own work.
- **A program per baud rate and clock.** The timing is compiled into the program, so a
  different rate or PLL clock means a regenerated program (0.3 s to load with icebram).
  The hardware UART is fixed at 115,200 baud.
- **Nothing for the other threads' timing.** T1 proves that no thread's timing depends on
  another's (Theorems 1 and 3). On the board thread 2 computed the CRC and thread 3 counted
  while threads 0 and 1 ran the UART, with no wrong byte.
- **No score change.** The UART is not scored (D-004).

## What it means
A thread can be a whole UART on this CPU, with only three flip-flops of hardware (the TX
pin and the RX pin's two), and with its timing checked in the ISS before it runs. It is
faster than the hardware UART was (4 Mbaud each way at the board's 90 MHz, 8 Mbaud at
135 MHz) and frees 106 cells.

The cost is threads, and on this board threads are scarcer than cells: the board design
uses 407 of 1,280 cells, but the UART would take two of four threads. So the answer to T2's
question for the UART is "yes, and it is cheap in cells, but not free".

## Decision
**Option 1, chosen by the owner on 2026-12-10.** The board keeps the hardware UART by
default; `SOFT_TX` and `SOFT_RX` stay as parameters, default 0. Nothing on the board
changes. The options were:

1. **Keep the hardware UART as the default; the software UART stays a parameter.** The demo,
   the stress test and `make uart-test` stay as they are, and all four threads are free for
   programs. (Claude's recommendation: the board has plenty of free cells, and threads
   are what the project measures.)
2. **Make the software UART the default.** The board design drops to 301 cells and talks at
   up to 4 Mbaud, but every program has to include the UART threads, and `demo.s`,
   `stress.s` and the host scripts move to the generated programs.
3. **Software transmitter only.** Keeps the receiver (70 cells), saves 36 cells, and
   costs one thread only while sending.

## Next
- If a cell budget ever gets tight (a bigger core, more threads), the software UART is the
  first 106 cells to take back.
- Other protocols from the thread list (SPI, WS2812 LEDs, a VGA test signal) remain open.
  They are output-only and timed like the transmitter, so experiment 1's method applies.

## How to run it
```
scripts/t2_softtx.py iss --baud 115200,3000000            # timing check, no board
scripts/t2_softtx.py build                                # SOFT_TX board design, once
sg dialout -c "scripts/t2_softtx.py run --baud 115200,3000000 --secs 10"
scripts/t2_softtx.py build --mhz 96 && sg dialout -c "scripts/t2_softtx.py run --mhz 96 --baud 12000000"

scripts/t2_softuart.py iss --baud 115200,4000000             # the whole UART, modelled host
scripts/t2_softuart.py build                                  # no UART hardware, once
scripts/t2_softuart.py run --baud 115200,4000000 --chunk 200  # banner + echo on the board
scripts/t2_softuart.py build --mhz 135 && scripts/t2_softuart.py run --mhz 135 --baud 8000000
```
