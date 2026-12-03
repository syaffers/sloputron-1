# D-013 — Phase 4 step 2d: a start-up hold of 5.33 µs, measured

**Status:** accepted by the owner, 2026-12-03 (proposed by Claude; the owner asked for the
step, Claude chose the margin).
**Builds on:** Phase 3's start-up hold (`docs/phase3/board.md`), D-009 (the scored core
includes the board's hold), `docs/phase4/plan.md` step 2d.

## Context
iCE40 block RAMs read back wrong for a short time after configuration. Phase 3 found it on
the board (every thread read r15 as 0) and fixed it with a hold: `f1_core` commits nothing
for its first `STARTUP` clocks. The board used 1,024 clocks at 12 MHz (85 µs), scaled with
the clock. How long the RAMs really need was never measured. The hold's counter costs
about 1–1.5 cells per bit.

## The measurement (`docs/phase4/hold.md`)
`programs/startup.s` makes every thread record the r15 it reads on its first instruction.
`scripts/hold_test.py` builds the board design for each hold, then restarts the FPGA from
flash 100 times (`iceprog -t`) and checks every report.

| hold at 12 MHz | 2, 4, 8, 16 clocks (0.17–1.33 µs) | 32 clocks (2.67 µs) | 64–1,024 clocks (5.33–85 µs) |
|---|---|---|---|
| restarts that read correctly | 0 of 100 each | all | all |

The edge is sharp: the RAMs need between 1.33 and 2.67 µs. With the PLL (132 MHz), even a
2-clock hold passes 100 of 100, because the core also waits for the PLL to lock.

## Options
1. **Keep 1,024 clocks** (85 µs, 32× the shortest hold that passed).
2. **32 clocks** (2.67 µs): passes every restart, but no margin over the measurement.
3. **64 clocks at 12 MHz, at least 5.33 µs at any clock (chosen).** 2× the shortest hold
   that passed, 4× the longest that failed.
4. **No time margin with the PLL,** relying on lock time. Not chosen: the lock time was not
   measured, and it depends on the PLL settings.

## Decision
Option 3. `rtl/board/sloputron.sv`: `STARTUP = 1 << $clog2(ceil(CLK_HZ / 187.5 kHz))`, the
smallest power of 2 that lasts at least 5.33 µs: 64 clocks at 12 MHz, 1,024 at 132 MHz
(16,384 before). `f1_core`'s default and the scored core (`bench/run.py`) use 64.

## Evidence
OSS CAD Suite 2026-11-01 (Yosys 0.70+286, nextpnr 0.11.1-85-ga2c64799), linux-aarch64,
16 seeds.

| | core cells | Fmax median / worst | score | board cells |
|---|---:|---:|---:|---:|
| step 2c (1,024 clocks) | 276 | 105.8 / 101.9 MHz | 69,356 | 375 |
| **step 2d (64 clocks)** | **271** | **105.4 / 101.4 MHz** | **70,375** | **370** |

T1's proofs pass with a 64-clock hold (and still with 16 and 1,024).

## Risks
- One board, room temperature. Restarts were through the configuration reset (CRESET),
  as when Phase 3 found the fault, not by removing power.
- If a board or a temperature needs more than 2× the measured time, the symptom is the
  Phase 3 one: threads start with the wrong thread number. `scripts/hold_test.py` checks
  a board in a few minutes.
