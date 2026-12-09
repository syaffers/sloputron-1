# D-016 — The board runs from the PLL at 90 MHz; programs are loaded with icebram

**Status:** accepted by the owner, 2026-12-09 (proposed by Claude in `docs/phase4/plan.md`,
"Alongside").
**Builds on:** D-007 (the UART), D-013 (the start-up hold), D-015 (the score keeps
nextpnr's clock), `docs/phase3/board.md`.

## Context
Two small things slowed every board experiment.

1. **The board ran at 12 MHz.** `make prog D=sloputron` built the design on the board's
   oscillator. The PLL was used only by the sweep scripts. So the demo ran about 10× slower
   than the chip allows, and so would any new program, such as T2's software I/O.
2. **A new program meant a full rebuild.** The ROM's contents were part of synthesis, so
   changing one instruction took synthesis and placement again (27 s on the board machine,
   longer on CI), and gave a new placement each time.

## Options
1. The clock: 12 MHz, as before; **90 MHz from the PLL (chosen)**; or nearer the chip's
   limit (175.5 MHz median, T5).
2. Loading: rebuild per program, as before; **icebram (chosen)**: build once with a random
   placeholder in the ROM, then replace it with the program inside the placed bitstream.

## Decision
- **The board runs at 90 MHz by default** (`icepll -i 12 -o 90`: DIVR 0, DIVF 59, DIVQ 3,
  FILTER 1; exact). That is below nextpnr's estimate for every seed (16 seeds: median
  117.6, worst 109.0 MHz), so it keeps the margin the score assumes (D-015). The chip's
  limit is not needed for it. The UART divides 90 MHz by 781 for 115,200 baud (0.03% off);
  the start-up hold is 512 clocks (5.7 µs, D-013's rule).
- **Programs are loaded by icebram.** The board design is built with
  `build/programs/rom_seed.hex` (`icebram -g -s 1 16 2048`: random, fixed seed, so icebram
  can find the ROM's 8 blocks). `make prog D=sloputron P=<program>` writes
  `programs/<program>.s` into the placed design and flashes it. `make bits` still gives
  `build/sloputron.bin` with the demo in it.
- The parameters are set in the Makefile, not in `rtl/board/sloputron.sv`: the RTL's
  default stays 12 MHz, without the PLL, so the simulations and the sweep scripts
  (`board_sweep.py`, `t5_limits.py`, `hold_test.py`, which set their own clocks) are
  unchanged.

## Measured (2026-12-09, OSS CAD Suite 2026-11-01, linux-aarch64)
| | Before | After |
|---|---:|---:|
| Board design, cells (16 seeds) | 387 | 407 |
| nextpnr, median / worst | 118.3 / 107.5 MHz | 117.6 / 109.0 MHz |
| Loading a new program | 27 s rebuild | 0.3 s (icebram + icepack) |

The 20 cells are the PLL's lock synchroniser and wider counters for 90 MHz (UART bit timing,
start-up hold). The score is not affected: it measures the core alone (D-009).

On the board at 90 MHz: the banner is right on 10 of 10 restarts; `make uart-test` passes 3
times (4,096 bytes, 0 bad chunks); `programs/stress.s`, loaded by icebram, passes 5 of 5
four-second runs, with the clock measured from its pass counts at 90.1 MHz.

## Consequences
- results.csv's `sloputron` rows from now on are the 90 MHz design with the PLL. The board
  chart marks the change.
- The demo's LED counter runs 7.5× faster; the lower LEDs flicker.
- Phase 1's open item, an icebram round trip, is done (`docs/phase1/bringup.md`).
