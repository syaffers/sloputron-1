# T2 — I/O done by threads instead of hardware

**Status:** taken up (D-017, 2026-12-09). First experiment done: the UART transmitter.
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

## What it costs
- **One thread of four, while it sends.** The thread spends its time in pause loops. At
  115,200 baud that is about 193 of every 195 instructions. They could be used for work whose
  timing does not depend on data, but the program would then have to be written and
  checked for that. The hardware UART lets thread 0 do anything between bytes.
- **Nothing for the other three threads.** Their timing does not depend on what thread 0
  does (T1, Theorems 1 and 3, proven on the RTL). Not measured on the board in this
  experiment; threads 1–3 were idle.
- **No score change.** The UART is not scored (D-004). The board saves 36 cells.

## What it means
The transmitter was the easy half. The receiver, `rtl/lib/uart_rx.sv`, must notice a start
bit that comes at any moment. A thread polling the pin sees it once every 4 clocks (44 ns
at 90 MHz), far finer than one bit at 115,200 baud (8.7 µs), so a software receiver looks
possible too. With both, the board would need no UART hardware at all.

## Next
1. A receiver thread: poll the RX pin (one new read-only I/O bit), find the start bit,
   sample each bit in its middle. Check in the ISS with a modelled line, then on the board
   with the echo test at several rates.
2. If both work: the demo and the echo test running on software UART, the cells of both
   halves measured, and the owner decides whether the board keeps the hardware.
3. Other protocols from the thread list (SPI, WS2812 LEDs) only after that.

## How to run it
```
scripts/t2_softtx.py iss --baud 115200,3000000            # timing check, no board
scripts/t2_softtx.py build                                # SOFT_TX board design, once
sg dialout -c "scripts/t2_softtx.py run --baud 115200,3000000 --secs 10"
scripts/t2_softtx.py build --mhz 96 && sg dialout -c "scripts/t2_softtx.py run --mhz 96 --baud 12000000"
```
