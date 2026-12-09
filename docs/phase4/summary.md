# Phase 4 — Summary (done, 2026-11-27 to 2026-12-08)

**Goal of the phase** (`plan.md`): fewer cells and a faster clock for the CPU chosen in
Phase 3, with the ISA kept at 1.0. Every step was measured with the pinned toolchain (OSS
CAD Suite 2026-11-01: Yosys 0.70+286, nextpnr-ice40 0.11.1-85-ga2c64799), 16 seeds, on
linux-aarch64, and checked on the board.

The exit conditions are met:
- every idea in steps 2 and 3 has been measured and adopted or rejected;
- the adopted ones are in `rtl/core/f1_core.sv`;
- the board passes its tests: the banner, a 4,096-byte echo, and a clock sweep of 16
  placements (T5's method);
- this page records the result.

## Where it ended

**The core, as scored** (`bench/run.py core`, `bench/score.py`; score = iterations/s per
1000 cells, geometric mean over the four D-002 kernels):

| | Cells | Fmax median / worst | Score |
|---|---:|---|---:|
| Phase 3 figure (benchmark copy `r_f1`, D-008) | 354 | 95.4 / 91.8 MHz | 48,768 |
| Phase 4 baseline: `f1_core` itself, with the board's hold (D-009) | 374 | 95.4 / 90.7 MHz | 46,175 |
| **End of Phase 4 (step 3c)** | **278** | **127.2 / 113.6 MHz** | **82,811** |
| the same, unrolled kernels (x15) | 278 | same build | 127,321 |

**1.79× the Phase 4 baseline, 1.70× the Phase 3 figure:** 96 cells fewer (−26%) and a
clock 33% higher. The kernels' cycle counts did not change (ISA 1.0, the same programs).

**The board** (`sloputron`: core, 4 KB ROM, 2 KB RAM, UART, LEDs): 482 → **387 cells** of
1,280. On the chip, T5's method (16 placements, each run up to its own limit): limit
median **175.5 MHz** (153–189), 1.5–1.8× nextpnr's figure. The Phase 3 sweep (126 MHz,
"every build passes") used a different method, so the two do not compare directly.

## Step by step

| Step | What | Cells | Fmax median | Score | Gain | Record |
|---|---|---:|---:|---:|---:|---|
| 0 | Score `f1_core` itself | 374 | 95.4 | 46,175 | — | D-009 |
| 1 | Where the cells go (ablation) | — | — | — | — | `breakdown.md` |
| 2a | The ALU result path mapped by hand | 312 | 93.5 | 54,208 | +17.4% | `alu.md` |
| 2b | The operand: rs or one constant register | 301 | 101.8 | 61,215 | +12.9% | `alu.md` |
| 2c | A per-thread skip flag instead of PC+2 | 276 | 105.8 | 69,356 | +13.3% | D-012 |
| 2d | The start-up hold, measured: 64 clocks | 271 | 105.4 | 70,375 | +1.5% | D-013, `hold.md` |
| 2e | The load/store offset rechecked: kept | — | — | — | — | D-008 |
| 3a | The sum through one LUT | 274 | 111.5 | 73,600 | +4.6% | `alu.md` |
| 3b | C out of `pcm`, one flip-flop | 274 | 121.8 | 80,467 | +9.3% | D-014 |
| 3c | The result LUT moves into S3 | 278 | 127.2 | 82,811 | +2.9% | `alu.md` |
| 3d | 8 threads and a 5th stage | — | — | — | dropped | D-015 |

Every step's gain holds on linux-x86_64 and darwin-arm64 too (workflow `core-platforms`,
`docs/process.md`, "Platforms"); base → 3c is ×1.80 on linux-x86_64 and ×1.74 on
darwin-arm64.

**Beside the core:** the board's I/O decode is registered (D-007 amendment): its slowest
path had kept the chip from following the core (150 → 171 MHz limit median).

**Proofs** (T1, `make formal`): Theorems 1–3 hold for every thread after every step, and
every planted leak is caught. **Verification:** after every step the lockstep check against
the C ISS finds 0 mismatches on all programs.

## Where the cells go now

`breakdown.md`, "After step 3c". The largest blocks are the ALU's logic and shift LUTs (44
cells), the write-back choice (24), the next-PC choice (23), the constant register (19)
and the start-up hold (17). Each is one of ISA 1.0's functions at one or two LUTs per bit;
no idea with an estimate is left for them without changing the ISA.

**What limits the clock now** (`alu.md`, "Step 3c"): the score harness's LED port (10 seeds
of 16), the instruction decode (4), the skip path into `pcm` (1), the add (1). Registering
the harness's LED write did not pay.

## Decisions

| Record | Decision |
|---|---|
| [D-009](../decisions/D-009-score-the-real-core.md) | Score `f1_core` itself, with its start-up hold, not the benchmark copy. |
| [D-012](../decisions/D-012-skip-flag.md) | A taken skip sets a per-thread flag K; the next fetch adds it. PC+2 goes. |
| [D-013](../decisions/D-013-startup-hold.md) | The start-up hold is 64 clocks at 12 MHz (5.33 µs), measured on the board. |
| [D-014](../decisions/D-014-carry-flip-flops.md) | C leaves `pcm`; one flip-flop carries it from a thread's S3 to its next S0. |
| [D-007](../decisions/D-007-hardware-uart.md) (amended) | The board's I/O side effects act one clock after the access. |
| [D-015](../decisions/D-015-phase4-close.md) | Step 3d is dropped; the score keeps nextpnr's clock, with the chip's beside it. |

## What we learned

1. **Hand mapping beats inference where Yosys does not see the structure.** The ALU's
   result path went from about 103 LUTs to 3 cells per bit (2a), and in 3a the shift
   choice moved off the sum's path.
2. **A bit that travels with its thread can replace logic.** The skip flag (2c) replaced
   PC+2 and its registers; the one carry flip-flop (3b) replaced a BRAM write on the
   slowest path. Pipeline registers are almost free on iCE40 when they sit behind a LUT in the
   same cell (3c).
3. **The slowest path moves.** After each step the limit went somewhere new, often outside
   the core (the harness's LED port, the board's I/O decode). Look at every seed's
   slowest path before planning the next step; the plan was reordered on that basis (2026-12-03).
4. **The chip follows the core only when the board lets it.** After 3b the core gained
   9.3% and the chip nothing, until the board's I/O decode was registered (+14% on the
   chip). nextpnr's board figure was a UART counter all along (T5).
5. **A planted leak that is not caught is either a gap in the proof or not a leak.** In 3b
   it was not a leak, and the design got 9 cells smaller (D-014).
6. **Below about 3%, check the other platforms.** Placement differs by platform; 3c's
   +2.9% was confirmed on three (+2.2% to +2.9%) before it was adopted.
7. **Measure what the board needs.** The start-up hold was 85 µs, set without a measurement;
   the chip needs 1.33–2.67 µs (2d).

## What carries over
- The core (`f1_core`, ISA 1.0) at 278 cells and score 82,811 is the design for the next
  phase.
- Open research threads (`docs/research/threads.md`): T2 (I/O as software threads), T3
  (code out of flash), T4 (width × threads), T6 (redundant threads).
- Alongside (`plan.md`): program loading with `icebram` and the board clock from the PLL
  by default were done after the phase closed (D-016, 2026-12-09).
