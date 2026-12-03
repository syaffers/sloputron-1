# D-012 — Phase 4 step 2c: a per-thread skip flag instead of PC+2

**Status:** accepted by the owner, 2026-12-02 (proposed by Claude).
**Builds on:** D-006 (F1, 4 threads), D-009 (score the real core), D-010 / T1 (the timing
isolation proof), `docs/phase4/breakdown.md` (PC+2 costs 40 cells).

## Context
A skip instruction tests rd (or C). If the test holds, the next instruction is skipped: the
thread continues at PC+2 instead of PC+1, and the skipped instruction takes no clock.

Until now the core computed PC+1 and PC+2 in S0, carried both through S1, and chose
between them in S2, after the skip test. That cost an adder and 22 pipeline flip-flops
(`breakdown.md`: 40 cells for PC+2). It also put the skip test (is a 16-bit register zero:
4 LUT levels) in front of the next-PC choice, on the core's slowest path into the `pcm`
write (`docs/phase4/alu.md`, after step 2b).

The idea was parked in November (`docs/research/threads.md`): the owner wanted to know first
whether a flag that remembers "skip the next instruction" could let one thread learn
something about another. T1 now answers such questions with a proof.

## Options
1. **Keep PC+2** (as is).
2. **PC+1 plus a carry-in of "skip taken" in S2** (`breakdown.md` item 2). Saves the
   registers, but puts an 11-bit carry chain after the skip test, on the slowest path.
3. **A per-thread skip flag K (proposed).** A taken skip writes PC+1 with K = 1 into the
   thread's `pcm` word, beside C. The thread's next fetch, a turn later, reads from
   PC + K. The add moves to S0, where it has a whole clock; the skip test then only feeds one
   BRAM data bit.
4. **One shared skip flag.** Wrong: the flag would carry one thread's skip result into
   another thread's fetch. This is planted leak L1 in `formal/run.py`, kept so the proof
   shows it would be caught.

## Decision
Option 3. K lives in the thread's own `pcm` word (13 bits instead of 12, in the same BRAM),
so it is per-thread state like C: no new flip-flops hold thread state.

It is not prediction or speculation: nothing is run and then undone. The architecture is
unchanged: same ISA, same clocks per instruction (the lockstep check against the C ISS
counts them).

## Evidence
Toolchain: OSS CAD Suite 2026-11-01 (Yosys 0.70+286, nextpnr 0.11.1-85-ga2c64799),
linux-aarch64, 16 seeds.

| | core cells | Fmax median / worst | score |
|---|---:|---:|---:|
| step 2b (before) | 301 | 101.8 / 97.4 MHz | 61,215 |
| **step 2c** | **276** | **105.8 / 101.9 MHz** | **69,356** |

- **Proofs (T1):** Theorems 1–3 proven for every thread (start-up holds of 16 and 1,024
  clocks), every cover reached, all 8 planted leaks caught. L1, K shared by all threads, is
  caught at the victim thread's next fetch.
- **Board:** 401 → 375 cells. 16 placements each run to their own limit (T5's method, 3
  rounds): median 138 → 147 MHz, mean +7.4 MHz (95% interval +1.7 to +13.2, p = 0.02).

Details: `docs/phase4/alu.md`, "Step 2c".

## Consequences
- `formal/run.py`: the planted leaks are rewritten for the new RTL; L1 is now "K in one
  flip-flop shared by all threads".
- The retirement port reports the PC the thread actually runs (PC + K), so the lockstep
  check and the proofs see the same architecture as before.
- The next slowest paths are now spread between the skip test (into K) and the ALU.
