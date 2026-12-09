# Phase 4 steps 2a–2c and 3a–3c — The ALU result path, its operand, the skip flag, the sum through one LUT, C out of `pcm`, the result LUT in S3 (and the board's I/O registered)

**Measured 2026-11-27 (2a, 2b), 2026-12-02 (2c), 2026-12-03 (3a) and 2026-12-07 (3b, 3c)** on linux-aarch64 with OSS CAD Suite 2026-11-01: Yosys 0.70+286
(slang) and nextpnr-ice40 0.11.1-85-ga2c64799. Standard harness, score sizes, the board's
1,024-clock start-up hold (64 from step 2d, D-013) (`bench/run.py core`, `bench/score.py`).

## Result

| `f1_core` | Cells | Fmax median / worst | Score |
|---|---:|---|---:|
| before (D-009 baseline) | 374 | 95.4 / 90.7 MHz (16 seeds) | 46,175 |
| step 2a: the ALU result path | 312 | 93.5 / 91.4 MHz (16 seeds) | 54,208 |
| the same build, 32 seeds | 312 | 92.3 / 86.7 MHz | — |
| **step 2b: the operand** | **301** | **101.8 / 97.4 MHz (16 seeds)** | **61,215** |
| the same build, 32 seeds | 301 | 101.8 / 95.2 MHz | — |
| step 2b, unrolled kernels (x15) | 301 | same build | 94,116 |
| **step 2c: the skip flag (D-012)** | **276** | **105.8 / 101.9 MHz (16 seeds)** | **69,356** |
| step 2c, unrolled kernels (x15) | 276 | same build | 106,633 |
| step 2d: the start-up hold (D-013, `hold.md`) | 271 | 105.4 / 101.4 MHz (16 seeds) | 70,375 |
| **step 3a: the sum through one LUT** | **274** | **111.5 / 106.2 MHz (16 seeds)** | **73,600** |
| step 3a, unrolled kernels (x15) | 274 | same build | 113,158 |
| **step 3b: C out of `pcm`, one flip-flop (D-014)** | **274** | **121.8 / 106.3 MHz (16 seeds)** | **80,467** |
| step 3b, unrolled kernels (x15) | 274 | same build | 123,717 |
| **step 3c: the result LUT in S3** | **278** | **127.2 / 113.6 MHz (16 seeds)** | **82,811** |
| step 3c, unrolled kernels (x15) | 278 | same build | 127,321 |

Steps 2a and 2b together: 73 cells fewer (−20%), the clock 6.7% higher, and the score
+32.6% against the baseline (+25.5% against the Phase 3 figure, 48,768). In the fit
harness the core went 454 → 378 → 367 cells. The kernel cycles do not change.

Step 2c adds 25 cells fewer and +3.9% on nextpnr's clock: score **69,356**, +13.3% on step
2b and +50.2% on the D-009 baseline. Fit harness 367 → 340 cells. On the board, 16
placements run to their own limits: median **138 → 147 MHz** (see "On the board (after
step 2c)").

## Step 2a — The ALU result path

- **Cells:** 62 fewer (−17%).
- **Clock:** 2% lower at the median. See "Critical path after step 2a" below; step 2b
  fixes it.
- **Score:** +17.4% against the baseline, and +11.2% against the Phase 3 figure (48,768).
- **Cycles:** the same in every kernel.
- **Checks:** `make sim` passes, including the lockstep check against the C ISS. That is
  1.99 million instructions with 0 mismatches, over random ROMs that use the reserved shift
  encodings as well.

### What changed

**Before.** Yosys built the result as an 8-way choice for each of the 16 bits: sum, and,
or, xor, pass, shift left, shift right. The breakdown (`breakdown.md`) measured it at
102 cells.

**After.** Three logic cells per bit, two of which were there already:

1. **The adder cell.** On iCE40, each bit of an adder is one logic cell: a 4-input LUT that
   makes the sum, and the carry logic beside it. The sum uses 3 of the LUT's inputs (x, s
   and the carry in). The fourth input was unused. It now takes a mode bit `m`, and the
   LUT outputs either the sum (`m` = 0) or the operand s (`m` = 1). The choice is free.
2. **The logic LUT** (one per bit) takes that output `a` and x. A 2-bit code `k` picks
   `a`, `x & a`, `x | a` or `x ^ a`. With `a` = s, that gives and, or and xor; with
   `a` = the sum, it passes the sum through.
3. **The shift LUT** (one per bit) gives `x >> 1` for shr, and otherwise the logic LUT's
   output.

**Shift left uses the adder:** rd + rd = rd << 1. For that, the second register port
reads rd instead of rs on a `shl` (`rcl` adds C as the carry in). The carry out is then the
old bit 15, which is what C must get. The decode in S1 grows by a few LUTs for this.

| op | m | k | invert s | carry in | result |
|---|---:|---:|---:|---|---|
| add | 0 | 0 | 0 | 0 | x + s, C = carry out |
| sub | 0 | 0 | 1 | 1 | x − s, C = no borrow |
| shl, rcl | 0 | 0 | 0 | 0, or C for rcl | rd + rd, C = old bit 15 |
| and / or / xor | 1 | 1 / 2 / 3 | 0 | — | x op s |
| pass (`li`, `mov`, `ldhi`, `jal` link) | 1 | 0 | 0 | — | s |
| shr, rcr | — | — | — | 0, or C for rcr | {carry in, x >> 1}, C = old bit 0 |

**Why the LUTs are instantiated.** Yosys builds the adder from its own cells, and it does
not put other logic into the sum's LUT. So the adder bit (`f1_addcell`: one `SB_LUT4` and
one `SB_CARRY`) is written out by hand, and nextpnr packs each pair into one cell. The two
LUTs after it are written out too (`f1_lut4`). When Yosys mapped them from behavioural
code, it used 18 cells more (330 against 312, one seed). Under Verilator the same truth
tables run as plain logic, so the simulations test them.

### Critical path after step 2a

The slowest path moved. Before, it ran from a register read through the adder to the
carry flag and into the `pcm` write. In the median seed it now runs:

> register read (rfa) → **3 LUTs of the operand multiplexer** → carry chain from bit 5 →
> sum of bit 15 → logic LUT → shift LUT, which feeds the result register y3. 10.85 ns.

The two LUTs after the sum replace a deeper choice, so they are not new delay. The 3 LUT
levels of the operand multiplexer in front of the adder are what to shorten. That is step
2's next item, and it also saves cells:
- in S1, put sext(imm), {imm, 0} for `ldhi` and PC+1 for `jal` into one 16-bit register;
- in S2, the operand is then a 2:1 choice (rs or that register) with the subtract
  inversion, one LUT level;
- `ldhi`'s low byte uses `x | a` with a zero operand, through a separate `k` for each byte.

The estimate was 10–15 cells fewer and two LUT levels off this path.

## Step 2b — The operand

**Before.** The operand s was a 4-way choice in S2, made separately for each of 16 bits:
rs, the sign-extended immediate, {imm, rd's low byte} for `ldhi`, or PC+1 for `jal`. That
is 3 LUT levels, and it sat right in front of the adder.

**After.** Three of the four inputs are constants that the instruction already knows in S1.
So S1 now puts the right one into a single 16-bit register, `im2`:

| instruction | `im2` |
|---|---|
| ALU immediate form | sext(imm) |
| `ldhi` | {imm, 0} |
| `jal` | PC+1, the return address |
| `jmp`, `bcc`, `bcs` | the jump target in bits 10..0, so the old 11-bit target register goes |

In S2 the operand is then just "rs or `im2`", and the subtract inversion fits into the same
LUT. That is one LUT per bit and one level.

**`ldhi`** wrote {imm, rd's low byte}, which needed rd as a fourth input. Now its operand is
{imm, 0}, and the ALU's logic LUT gets its code `k` per byte. The high byte passes the
operand (k = 0); the low byte computes rd | 0 = rd (k = 2).

**Result:** 312 → 301 cells (the estimate was 10–15 fewer), and the median clock is
93.5 → 101.8 MHz. Flip-flops go up from 124 to 136 (the 16-bit `im2` against the 11-bit
target register it replaces, plus the per-byte `k`), but each flip-flop shares a cell with
the LUT that feeds it.

**Checks:** `make sim lint` pass; the lockstep check against the C ISS has 0 mismatches.

### Critical path after step 2b

In the median seed it now runs:

> register read (rfa) → **skip test** (is the 16-bit value zero: 4 LUT levels) →
> next-PC choice (2 levels) → `pcm` write. 9.45 ns.

The skip test is plan step 3's second item. The adder is off the critical path.

## On the board (after step 2b)

Run 2026-11-27 on the iCEstick, the same board as in Phase 3.

- **12 MHz:** `make prog D=sloputron` then `make uart-test`. Flash verify OK, and the
  4,096-byte echo passes with 0 bad chunks.
- **PLL clock sweep:** `scripts/board_sweep.py` with `programs/stress.s` (results in
  `board_sweep.csv`). Each point is its own build and placement. It passes when every
  reply is well formed, no worker counts a failure, and the clock measured from the pass
  rate matches the PLL setting.

| seed | 12–108 | 114 | 120 | 126 | 132 | 138 | 144 MHz |
|---|---|---|---|---|---|---|---|
| 1 | P (12, 60, 90, 102, 108) | P | P | P | P | F | F |
| 2 | | P | P | P | P | F | F |
| 3 | | P | P | P | P | F | F |

- **Every build runs correctly up to 132 MHz**, against 126 MHz for the Phase 3 core
  (`docs/phase3/board.md`). The measured clock was within 0.3% of the setting at every
  passing point.
- nextpnr predicted 81–103 MHz for these builds (one seed each). So the margin found in
  Phase 3 still holds: the board runs at least 28% faster than nextpnr's figure.
- At 138 MHz, one build gave a few wrong answers and the others stopped answering.
- These builds hold the PLL and the stress program and use 419–429 cells; the 12 MHz build
  uses 401.
- Caveats as in Phase 3: one board, room temperature, a few seconds per point.

## Step 2c — The skip flag (D-012)

**Before.** S0 computed PC+1 and PC+2; both went through S1, and S2 chose PC+2 when a skip
was taken. That is an adder and 22 pipeline flip-flops (`breakdown.md`: 40 cells), and it
put the skip test (is rd zero: 4 LUT levels) in front of the next-PC choice, on the
slowest path.

**After.** A taken skip writes PC+1 into `pcm` with a new bit **K = 1** beside C. On the
thread's next turn, S0 fetches from PC + K and computes PC + K + 1. So:
- the skip test only feeds one `pcm` data bit, and the next-PC choice loses an input;
- the add moves to S0, which has a whole clock for it;
- `pcm` is 13 bits wide instead of 12, in the same BRAM.

K is per-thread state, like C. A skipped instruction still takes no clock: the lockstep
check against the C ISS counts every clock (0 mismatches on all 10 programs). The
retirement port reports the PC the thread really runs (PC + K), so the checks see the
same architecture as before.

**Result** (16 seeds, `bench/run.py core fit_core`, `bench/score.py`):

| `f1_core` | Cells | LUT / carry / FF | Fmax median / worst | Score |
|---|---:|---|---|---:|
| step 2b | 301 | 232 / 48 / 136 | 101.8 / 97.4 MHz | 61,215 |
| **step 2c** | **276** | 222 / 51 / 114 | **105.8 / 101.9 MHz** | **69,356** |

The estimate was 20–25 cells (`threads.md`); 25 came out. The slowest paths are now spread
over three kinds in the 16 seeds: the skip test into `pcm` (K), the ALU's output, and the
harness's LED register behind the ALU. No single path dominates any more.

**Proofs** (`make formal`, `make formal-leaks`, T1; same toolchain):
- Theorems 1–3 are proven by k-induction for every thread, with start-up holds of 16 and
  1,024 clocks. Every cover is reached for every thread, including a taken and a
  not-taken skip.
- All 8 planted leaks are still caught. Leak L1 is now this design done wrongly: K in one
  flip-flop shared by all threads. Theorem 3 catches it for every thread, at thread j's
  next fetch (`C2_iaddr`, clocks 20–23).
- The leak patches in `formal/run.py` were rewritten for the new RTL; the theorems and
  wrappers did not change.

## On the board (after step 2c)

Run 2026-12-02 on the same iCEstick.
- **12 MHz:** `make prog D=sloputron`, `make uart-test`: 4,096 bytes, 0 bad chunks.
- **Board design:** 401 → 375 cells (16 seeds; nextpnr 97.2 / 93.5 MHz, was 97.7 / 94.6).
- **Clock limits, T5's method** (`scripts/t5_limits.py --dir build/t5_2c`, results in
  `step2c_limits.csv`): 16 placements built at 132 MHz, each run up the PLL grid until two
  clocks in a row fail, 3 rounds in random order. A placement's limit is the median of its
  3 rounds. Compared with T5's 16 placements of the step 2b design
  (`docs/research/t5_limits.csv`, same board, the same day: 05:41–07:00 against 13:06–14:54):

| | cells (with PLL) | nextpnr median | limit median | limit range | limit mean |
|---|---:|---:|---:|---|---:|
| step 2b (T5) | 427 | 91.8 MHz | 138 MHz | 127.5–150 | 138.5 MHz |
| **step 2c** | **403** | 93.9 MHz | **147 MHz** | 126–162 | **145.9 MHz** |

- The mean limit rises by 7.4 MHz (+5.4%); 95% bootstrap interval +1.7 to +13.2 MHz;
  permutation test p = 0.02. The placements of the two designs are unrelated, so the
  comparison is between two groups of 16, not seed by seed.
- 14 of 16 placements of step 2c run at 138 MHz or more; 2 are lower (126 and 135).
- **Isolated failures:** in the first half hour of round 1, three placements failed at
  150 MHz and passed above it. None repeated in rounds 2 and 3; the median of 3 rounds
  removes them. In 99 failing points: 90 wrong answers, 4 silent, 5 hangs.
- Caveats as in T5: one board, room temperature, 4 s per point.

## Step 3a — The sum through one LUT

**Measured 2026-12-03**, same toolchain, the board's 64-clock start-up hold (D-013).

**What limited the clock.** Plan step 3 assumed the slowest path ran from the adder through
C into `pcm`. Steps 2b and 2c changed that. In the step 2d core (271 cells, 105.4 MHz),
nextpnr's slowest path in 14 of 16 seeds was the add itself, ending at the result register:

> register read (2.15 ns, then 1.59 ns of routing) → operand LUT → 16-bit carry chain →
> sum LUT → **logic LUT → shift LUT** → result register. 9.49 ns in the median seed.

The other 2 seeds ended at the harness's LED register (see below). C → `pcm` was the
slowest in none.

**The change.** After step 2a, every result bit passed two LUTs after the adder: the logic
LUT (a, x & a, x | a, x ^ a) and then the shift LUT (shr ? x >> 1 : that). Now:
- the shift LUT comes first and reads only the register: v = shr ? x >> 1 : x. It is ready
  long before the sum;
- the logic LUT is last: y = a, v & a, v | a or v ^ a. The sum passes one LUT, not two;
- `shr` becomes "v and all ones". For a shift both register ports now read rd (`shl` already
  did), so the adder makes rd + ~rd = 0xFFFF, and v & 0xFFFF = rd >> 1;
- the bit that `rcr` shifts into bit 15 gets its own flip-flop (`sin2`), because the adder's
  carry-in must now be 0.

The LUT count per bit is unchanged (3). A first try made `shr` "v | 0" by clearing `im2`;
that put an instruction decode in front of `im2`'s reset and became the slowest path in 10
seeds (275 cells, 109.4 / 102.1 MHz), so it was dropped. The kernels' cycles do not change.

**Result** (16 seeds, `bench/run.py core fit_core`, `bench/score.py`):

| `f1_core` | Cells | LUT / carry / FF | Fmax median / worst | Score |
|---|---:|---|---|---:|
| step 2d | 271 | 217 / 47 / 110 | 105.4 / 101.4 MHz | 70,375 |
| **step 3a** | **274** | 218 / 47 / 111 | **111.5 / 106.2 MHz** | **73,600** |

+5.7% on the clock for 3 cells: **+4.6% on the score**. Fit harness 334 → 336 cells. Board
design 370 → 372 cells (nextpnr 99.9 / 91.4 MHz, was 98.9 / 93.2).

**Checks:** `make sim lint` pass; lockstep against the C ISS, 0 mismatches on all 10
programs (the random ROMs include the reserved immediate shifts, which must still shift).

### What limits the clock after step 3a
Two paths share the limit, within 0.3 ns of each other:

| Path | Seeds (of 16) | Delay |
|---|---:|---|
| register read → adder → **C → `pcm` write** (1 LUT, then 1.59 ns of routing into the BRAM) | 10 | 8.78–9.41 ns |
| register read → **load/store offset adder → the harness's LED decode** (`&dwa`, 8 bits) → LED enable | 6 | 8.97–9.23 ns |

On the board design the second kind is the slowest in the worst seeds too: the store
address → the UART and LED register enables.

**Probes** (copies of the RTL, not adopted, not simulated: they measure timing only; score
harness, 16 seeds, same toolchain):

| Probe | Cells | Fmax median / worst | Slowest path, most seeds |
|---|---:|---|---|
| step 3a (as adopted) | 274 | 111.5 / 106.2 MHz | C → `pcm` (10) |
| P1: C in 4 flip-flops, written in S3; `pcm` holds {K, PC} | 283 | **121.9** / 109.0 MHz | the ALU result (9), LED decode (3+) |
| P2: the harness registers its LED write (a harness change) | 288 | 111.5 / 107.7 MHz | C → `pcm` (15) |
| P1 + P2 | 297 | 121.3 / 114.9 MHz | the ALU result (11) |

- **P1 is plan step 3b (was 3a):** +9.3% on the median clock for 9 cells, about **+5.8% on
  the score** (estimate). It keeps 4 bits of thread state in flip-flops, an exception to
  "state belongs in BRAM", so it is the owner's decision.
- P2 alone gains nothing: C → `pcm` stays. With P1 it raises only the worst seed, for 14
  cells. Not worth it now.

## On the board (after step 3a)

Run 2026-12-03 on the same iCEstick.
- **12 MHz:** `make prog D=sloputron`, `make uart-test`: 4,096 bytes, 0 bad chunks. The
  banner is correct after 5 restarts (`iceprog -t`).
- **Board design:** 370 → 372 cells (16 seeds; nextpnr 99.9 / 91.4 MHz, was 98.9 / 93.2).
- **Clock limits, T5's method** (`scripts/t5_limits.py --dir build/t5_3a`, results in
  `step3a_limits.csv`, 05:30–07:28): 16 placements built at 132 MHz, each run up the PLL
  grid, 3 rounds. A placement's limit is the median of its 3 rounds.

| | cells (with PLL) | nextpnr median | limit median | limit range | limit mean |
|---|---:|---:|---:|---|---:|
| step 2c | 403 | 93.9 MHz | 147 MHz | 126–162 | 145.9 MHz |
| **step 3a** | 398 | 93.4 MHz | **154.5 MHz** | 132–171 | **154.1 MHz** |

- The mean limit rises by 8.2 MHz (+5.6%); 95% bootstrap interval +1.5 to +14.8 MHz;
  permutation test p = 0.03. As for step 2c, the placements of the two designs are
  unrelated, so this compares two groups of 16.
- 12 of 16 placements gave the same limit in all 3 rounds; the other 4 differ by one grid
  step (3 MHz). None of step 2c's isolated first-round failures appeared.
- nextpnr's board figure barely moved (its board limit is the store address → I/O decode
  path), but the chip did: the limit moved with the core's own paths.
- Caveats as in T5: one board, room temperature, 4 s per point.

**Proofs** (`formal/run.py --startup 64`, then `--leaks`; same toolchain): Theorems 1–3
proven for every thread, every cover reached; all 8 planted leaks caught (L1–L5 by Theorem
3 for every thread, L4 and L7 by Theorem 1, L6 and L8 by Theorem 2). The proofs and leak
patches did not change.

## Step 3b — The carry flag out of `pcm` (D-014)

**Measured 2026-12-07**, same toolchain, the board's 64-clock start-up hold.

**The change.** C no longer goes into `pcm` in S2, which was the slowest path after step 3a
(the adder's carry → one LUT → 1.6 ns of routing into the BRAM). S2 registers the new C
(`cf3`), and from S3 one flip-flop (`cfx`) holds it until the thread's next S0, one clock
later. `pcm` holds {K, PC}.

**How it became one flip-flop.** The owner accepted 4 flip-flops, one per thread, and that
was built first. Its planted leak L2 ("S3 writes every thread's bit") was meant to show that
a shared flip-flop would leak, but the proof did not catch it, on any thread. The reason:
every instruction passes C on (the new carry, or the old C unchanged), so C travels with
its thread through the pipeline. Between a thread's S3 and its next S0 there is one clock
and no other thread's S3. One flip-flop is enough: like a relay baton handed straight to
the next runner, not left in one locker per runner. With N threads the gap is N − 3
clocks, so `cfx` is a line of N − 3 flip-flops.

**Result** (16 seeds, `bench/run.py core fit_core`, `bench/score.py`):

| `f1_core` | Cells | LUT / carry / FF | Fmax median / worst | Score |
|---|---:|---|---|---:|
| step 3a | 274 | 218 / 47 / 111 | 111.5 / 106.2 MHz | 73,600 |
| 4 flip-flops (built, replaced) | 283 | 224 / 47 / 116 | 117.5 / 114.3 MHz | 75,102 |
| **step 3b, 1 flip-flop** | **274** | 217 / 47 / 113 | **121.8 / 106.3 MHz** | **80,467** |

+9.3% on the median clock for no cells: **+9.3% on the score**. The timing probe had
estimated +5.8% for 9 cells; one flip-flop gets the clock without the cells. The worst seed
barely moves (106.2 → 106.3 MHz); see below. Fit harness 336 → 338 cells. Board design
372 → 374 cells (nextpnr 107.1 / 98.4 MHz, was 99.9 / 91.4).

**Checks:** `make sim lint` pass; lockstep against the C ISS, 0 mismatches on all 10
programs.

### What limits the clock after step 3b
C → `pcm` is gone from every seed.

| Path | Seeds (of 16) | Delay |
|---|---:|---|
| register read → operand LUT → 16-bit carry chain → result LUT (bit 15) | 12 | 8.08–8.58 ns |
| register read → load/store offset adder → the harness's LED decode → LED enable | 4, among them the worst (seed 1) | 8.19–9.41 ns |

The first is the add itself: what is left is the carry chain. The second is the score
harness's LED port, not the core; it sets the worst seed (106.3 MHz); without it the worst
seed would be 114.7 MHz.

## On the board (after step 3b)

Run 2026-12-07 on the same iCEstick.
- **12 MHz:** `make prog D=sloputron`, `make uart-test`: 4,096 bytes, 0 bad chunks. The
  banner is correct after 5 restarts (`iceprog -t`).
- **Board design:** 372 → 374 cells (16 seeds; nextpnr 107.1 / 98.4 MHz, was 99.9 / 91.4).
- **Clock limits, T5's method** (`scripts/t5_limits.py --dir build/t5_3b1`, results in
  `step3b_limits.csv`, 09:57–11:40): 16 placements built at 132 MHz, 3 rounds each, as for
  step 3a. The 4-flip-flop version was swept first, the same way
  (`step3b_4ff_limits.csv`, 03:48 onwards).

| | cells (with PLL) | nextpnr median | limit median | limit range | limit mean |
|---|---:|---:|---:|---|---:|
| step 3a | 398 | 93.4 MHz | 154.5 MHz | 132–171 | 154.1 MHz |
| 4 flip-flops (replaced) | 409 | 102.9 MHz | 157.5 MHz | 135–171 | 156.2 MHz |
| **step 3b, 1 flip-flop** | 400 | 98.2 MHz | **150 MHz** | 138–165 | **150.4 MHz** |

- **The chip does not follow the core's gain.** Against step 3a the mean limit is
  3.8 MHz lower, 95% bootstrap interval −9.9 to +2.6 MHz, permutation test p = 0.29: no
  change that this method can tell from placement. Against the 4-flip-flop version, −5.8
  MHz, interval −12.0 to +0.6, p = 0.11: also not a clear difference.
- **Why, most likely:** on the board, nextpnr's slowest path in 13 of 16 placements is
  not the adder but the store address → the board's I/O decode → the UART's enables
  (`uart_tx`, `rx_full`); the other 3 are the UART receiver's counter. That decode is
  board logic outside the scored core, so the board's limit sits on it whatever the core
  does. T5 found nextpnr ranks placements only weakly, so this is a likely reading, not a
  measured one.
- 10 of 16 placements gave the same limit in all 3 rounds; the other 6 differ by one grid
  step (3 MHz).
- Caveats as in T5: one board, room temperature, 4 s per point.

**Proofs** (`formal/run.py --startup 64`, then `--leaks`; same toolchain): Theorems 1–3
proven for every thread, every cover reached; all 8 planted leaks caught. Leak L2 was
rewritten twice in this step (D-014): as "S3 writes every thread's bit" for the
4-flip-flop version, where it was not caught because it is not a leak, and then as "S0
reads C a clock early" for one flip-flop, which is caught for every thread (`C1_record`,
clocks 5–8, in the start-up hold's records; a version that leaks only after the hold is
caught at clocks 20–23). L5's patch text changed with the declaration of `cf3`.

## The board's I/O registered (after step 3b)

Run 2026-12-07 on the same iCEstick, same toolchain. A board change, outside the scored
core: the core and its score are unchanged.

**The change** (`rtl/board/sloputron.sv`). The board design decodes the core's I/O
accesses (D-007): a store to 0xFFC starts the UART transmitter, a store to 0xFFF sets the
LEDs, a load of 0xFFE clears "byte waiting". Until now the decode acted in the same clock
as the access, so one path ran from a register read, through the core's load/store
offset adder, through the decode and into the UART's and LEDs' enables. Now the decode
result and the store data go into flip-flops (11 bits), and the side effect happens one
clock later.
- A thread's next instruction comes 4 clocks after its access, so a thread cannot see
  the delay. Another thread reading the UART status on the very next clock would see the
  change one clock late (noted in D-007). The programs use one thread for the UART.
- A byte that arrives in the clock of the clearing read still wins over the read, as
  before: the clear is not registered when a byte arrives in that clock.
- `make sim lint`: all simulations pass; the lockstep check against the C ISS finds 0
  mismatches.

**Board design** (16 seeds): 374 → **383 cells**; nextpnr 107.1 / 98.4 → **114.2 /
108.5 MHz**. The I/O decode is gone from every seed's slowest path. At 100 MHz nextpnr's
slowest path is now the store address → the data RAM's write enable: the core's own store
path into memory, which any CPU here needs.

**On the board:**
- **12 MHz:** the banner is correct after 5 restarts. `make uart-test`: 4,096 bytes,
  0 bad chunks, in 18 runs in a row, 8 of them straight after flashing. One run failed
  before them (160 bytes, 5 bad chunks): the first run after the clock sweep, right after
  flashing. It did not repeat; leftover bytes from the sweep's last failing clock in the
  USB serial adapter are the likely cause (not shown).
- **Clock limits, T5's method** (`scripts/t5_limits.py --dir build/t5_io`, results in
  `board_io_limits.csv`, 13:52–16:21): 16 placements built at 132 MHz, 3 rounds each, as
  for steps 3a and 3b.

| | cells (with PLL) | nextpnr median | limit median | limit range | limit mean |
|---|---:|---:|---:|---|---:|
| step 3a | 398 | 93.4 MHz | 154.5 MHz | 132–171 | 154.1 MHz |
| step 3b | 400 | 98.2 MHz | 150 MHz | 138–165 | 150.4 MHz |
| **step 3b, I/O registered** | 409 | 103.1 MHz | **171 MHz** | 162–183 | **171.0 MHz** |

- **The chip now follows the core.** Against step 3b the mean limit is **20.6 MHz
  higher** (+14%), 95% bootstrap interval +15.4 to +25.9 MHz, permutation test p < 0.001.
  The worst placement (162) is near step 3b's best (165). The core's nextpnr clock went
  111.5 → 121.8 MHz (+9.3%) at step 3b; the board kept none of that until the I/O decode
  was registered.
- **What nextpnr now reports:** in all 16 placements its slowest path is the UART
  receiver's bit counter (9.7–10.2 ns, about 103 MHz), not the CPU. T5 found the same
  in 14 of 34 earlier builds. So nextpnr's figure no longer describes this design, and the
  chip's limit is 1.57–1.78× it.
- 12 of 16 placements gave the same limit in all 3 rounds; the other 4 differ by one grid
  step (3 MHz).
- Caveats as in T5: one board, room temperature, 4 s per point.

## Step 3c — The ALU's result LUT moves into S3

**Measured 2026-12-07**, same toolchain, the 64-clock start-up hold.

**The change.** After step 3b the slowest path was the add itself (12 of 16 seeds): a
register read, the operand LUT, the 16-bit carry chain, the adder cell's LUT (a), then the
result LUT (y = a, v & a, v | a or v ^ a, by k) into the result register. Now a and the
shift LUT's output v are registered at the end of S2, and the result LUT runs in S3,
before the write-back choice (`rtl/core/f1_core.sv`, `g_y`). The add path loses a LUT and
its routing.
- It is nearly free in cells: a and v are LUT outputs, so each one's flip-flop sits in
  its LUT's own cell. Only the 4 bits of k need cells of their own.
- S3 now has two LUTs (result, then write-back) before the register file's write data.
  That path is short: it starts at flip-flops, not at a BRAM read and a carry chain.
- The ISA and the clocks per instruction do not change.

**Result** (16 seeds, `bench/run.py core fit_core`, `bench/score.py`):

| `f1_core` | Cells | LUT / carry / FF | Fmax median / worst | Score |
|---|---:|---|---|---:|
| step 3b | 274 | 217 / 47 / 113 | 121.8 / 106.3 MHz | 80,467 |
| **step 3c** | **278** | 217 / 47 / 133 | **127.2 / 113.6 MHz** | **82,811** |

+4.4% on the median clock and +6.9% on the worst seed, for 4 cells: **+2.9% on the
score**. Fit harness 338 → 341 cells. Board design 383 → 387 cells (nextpnr 118.3 /
107.5 MHz, was 114.2 / 108.5).

**On the other platforms** (workflow `core-platforms` on a throwaway branch, the same
commit): the gain is below 3%, so it was checked there before adopting it
(`docs/process.md`, "Platforms").

| | linux-aarch64 | linux-x86_64 | darwin-arm64 |
|---|---:|---:|---:|
| step 3b | 80,467 | 80,467 | 78,552 |
| step 3c | 82,811 (+2.9%) | 82,258 (+2.2%) | 80,716 (+2.8%) |

**Checks:** `make sim lint` pass; lockstep against the C ISS, 0 mismatches on all 10
programs.

**Proofs** (`formal/run.py --startup 64`, then `--leaks`; same toolchain): Theorems 1–3
proven for every thread, every cover reached; all 8 planted leaks caught (32 runs). Leak
L5's patch now forwards the registered sum `a3` (the RTL has no `y` in S2 any more). One run,
L3 on thread 1, was killed by the board's out-of-memory killer with three solvers running at
once; run again alone, it is caught (step 71, 5.3 h).

### What limits the clock after step 3c
The add is the slowest path in 1 seed of 16.

| Path | Seeds (of 16) | Delay |
|---|---:|---|
| register read → load/store offset adder → the score harness's LED decode → LED enable | 10, among them the worst (seed 10) | 7.66–8.81 ns |
| instruction (ROM read) → decode → the ALU controls' flip-flops (set/reset) or the register file's read address | 4 | 7.84–7.96 ns |
| register read → zero test → skip flag → `pcm` write data | 1 | 7.77 ns |
| the add, into C (`cf3`) | 1 | 7.80 ns |

**The score harness's LED port** is not the core: it is `bench/rtl/bench_top.sv`'s
`if (dwe && &dwa) led <= dwd[4:0]`, the same pattern the board had before its I/O was
registered. A probe registered it (as the board now does): 283 cells, 128.7 / 114.0 MHz,
score **82,301**, lower than without it. Behind it the skip path to `pcm` takes over (7 of
the 8 slowest seeds) at about the same clock, so the 5 extra cells do not pay. Not adopted; the harness
is unchanged.

## On the board (after step 3c)

Run 2026-12-07 on the same iCEstick, with the board's I/O registered.
- **12 MHz:** `make prog D=sloputron`; `make uart-test` 3 times: 4,096 bytes, 0 bad chunks
  each. The banner is correct after 5 restarts.
- **Board design:** 383 → 387 cells (16 seeds; nextpnr 118.3 / 107.5 MHz).
- **Clock limits, T5's method** (`scripts/t5_limits.py --dir build/t5_3c`, results in
  `step3c_limits.csv`, 18:13–20:55): 16 placements built at 132 MHz, 3 rounds each.

| | cells (with PLL) | nextpnr median | limit median | limit range | limit mean |
|---|---:|---:|---:|---|---:|
| step 3b, I/O registered | 409 | 103.1 MHz | 171 MHz | 162–183 | 171.0 MHz |
| **step 3c** | 413 | 103.1 MHz | **175.5 MHz** | 153–189 | **172.3 MHz** |

- **No change the method can see.** The mean limit is 1.3 MHz higher, 95% bootstrap
  interval −4.9 to +7.5 MHz, permutation test p = 0.73. The core's nextpnr clock rose
  4.4%, about 7.5 MHz at this level, which is near the edge of what 16 placements
  resolve; the spread of the placements is wider than before (153–189).
- nextpnr's figure is still the UART receiver's counter in every placement, so it says
  nothing about which path limits the chip.
- 12 of 16 placements gave the same limit in all 3 rounds; the other 4 differ by one grid
  step (3 MHz).
- Caveats as in T5: one board, room temperature, 4 s per point.

