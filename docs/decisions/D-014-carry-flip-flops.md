# D-014 — Phase 4 step 3b: the carry flag leaves `pcm`

**Status:** accepted by the owner, 2026-12-03, as "C in 4 flip-flops" (proposed by Claude
from a timing probe). Built 2026-12-07 with **one** flip-flop instead: the proofs showed
that 4 are not needed (below). The exception to "state belongs in BRAM" is smaller than
the one accepted.
**Builds on:** D-006 (F1, 4 threads), D-012 (the skip flag K beside C in `pcm`), D-010 / T1
(the timing-isolation proof), `docs/phase4/plan.md` step 3, `docs/phase4/alu.md` ("Step 3b").

## Context
Each thread's carry flag C lived in its `pcm` word, beside its PC and K. S2 wrote it: the
adder's carry out → one LUT → `pcm`'s write data. The BRAM's data input is far from the
logic: 1.6 ns of routing. After step 3a this was the slowest path in 10 of 16 seeds.

CLAUDE.md says state belongs in BRAM: outside it, every bit costs a cell. Moving C out is a
small exception, so it is the owner's decision (plan step 3).

## Options
1. **Keep C in `pcm`** (as it was).
2. **C in 4 flip-flops, one per thread, written in S3** (accepted 2026-12-03, built and
   measured, then replaced by 3). S2 registers the new C (`cf3`); S3 writes it into the
   thread's own bit; the thread's next S0 reads it.
3. **One flip-flop for all threads (chosen).** First rejected as a leak: "one thread's
   carry would reach another's branch". That was wrong. Every instruction passes C on (the
   new carry, or the old C unchanged), so a thread's C is always in the pipeline with it.
   S3 hands it to the flip-flop, and the thread's next S0 takes it one clock later; no
   other thread's S3 comes in between. The planted leak meant to show the danger (L2: "S3
   writes every thread's bit") was **not caught**, on any thread, and that is what showed
   the 4 bits were redundant.

## Decision
Option 3 (`rtl/core/f1_core.sv`: `cfx`, `cf3`). With N threads a thread's next S0 comes
N − 3 clocks after its S3, so `cfx` is a line of N − 3 flip-flops: 1 at N = 4. The
architecture is unchanged: same ISA, same clocks per instruction (the lockstep check
against the C ISS counts them).

## Evidence
OSS CAD Suite 2026-11-01 (Yosys 0.70+286, nextpnr 0.11.1-85-ga2c64799), linux-aarch64,
16 seeds.

| `f1_core` | cells | Fmax median / worst | score |
|---|---:|---|---:|
| step 3a | 274 | 111.5 / 106.2 MHz | 73,600 |
| timing probe, 4 flip-flops (not simulated) | 283 | 121.9 / 109.0 MHz | — |
| option 2, 4 flip-flops | 283 | 117.5 / 114.3 MHz | 75,102 (+2.0%) |
| **option 3, 1 flip-flop (adopted)** | **274** | **121.8 / 106.3 MHz** | **80,467 (+9.3%)** |

- One flip-flop costs no cells over step 3a: it replaces C's bit in `pcm`'s write data, and
  the 4:1 read choice and the write enables of option 2 are gone.
- The slowest path is now the add itself, ending at the result register (12 seeds), or the
  harness's LED decode (4 seeds, among them the worst).
- Board design: 372 (3a) → 384 (option 2) → **374** cells; nextpnr 99.9 / 91.4 →
  108.6 / 96.1 → **107.1 / 98.4 MHz**.
- On the chip (T5's method, 16 placements, 3 rounds): option 2's limit median was
  157.5 MHz (3a: 154.5; the difference is within the noise, p = 0.6;
  `docs/phase4/step3b_4ff_limits.csv`). Option 3: see `alu.md`, "On the board (after step
  3b)".

## Consequences
- One flip-flop of thread state sits in logic (N − 3 with N threads). The rule "state
  belongs in BRAM" has this one exception, recorded here.
- T1: Theorem 3's wrapper adds a helper, proven like the others: on thread J's S0 clock
  `cfx` holds thread J's C, equal in both copies. Its vacuity cover needs `cfx` to differ
  on thread J + 3's S0 clock, so another thread's C differs. Leak L2 is now "S0 reads C a
  clock early", which hands it the C of the thread in S3. L1, L6 and L8 only changed
  their text for the narrower `pcm` word.
- Lesson for the planted leaks: a leak that the proof does not catch is either a gap in the
  proof or not a leak. Here it was not a leak, and the design got smaller.
