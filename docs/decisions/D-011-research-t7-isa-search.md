# D-011 — Take up research thread T7: let a search design the ISA

**Status:** accepted by the owner, 2026-12-02 (proposed by Claude).
**Builds on:** `docs/research/threads.md` (T7), D-008 (ISA 1.0 and its hand study), D-009
(score the real core). T1 and T5 (D-010) are done.

## Context
D-008 chose ISA 1.0's extensions from a short hand study: three candidates, each a bit
`X` in the benchmark copy of the core, with the kernels rewritten by hand for each. T7 asks
whether an automated search, with the real toolchain measuring every candidate, finds
instructions we would not think of.

**What the Phase 4 ALU already computes.** Step 2a mapped the ALU by hand
(`rtl/core/f1_alu`): per bit, an adder cell, a logic LUT and a shift LUT, driven by five
control signals (m, k, inv, cin, shr). Checked by enumerating every control word against
the reference functions:
- the ISA uses 8 of the operations they give: add, sub, and, or, xor, pass, shl, shr
  (plus rcl/rcr);
- **6 more come out of the same hardware**, with only decode changes:
  - `andn` (x & ~s), `orn` (x | ~s), `xnor` and `not`: the logic LUT, with inv = 1;
  - `adc` (x + s + C) and `sbc` (x − s − 1 + C): the adder, with C as its carry in, as
    `rcl` already does.

So the first search space costs no datapath change. Each candidate differs only in decode
logic, which is exactly what the toolchain can measure and a cost table cannot predict
(the Phase 2 table under-predicted whole cores by 21–44%).

**The hard part** (threads.md) is the kernels. They are hand-written assembly, so every
candidate ISA needs them rewritten.

## Options
1. **A small search on the existing datapath (proposed).** Candidates = which 8 operations
   each ALU format has (immediate and register forms may differ), drawn from the 14 the ALU
   computes, plus the load/store offset width (0–4 bits). No new datapath hardware.
2. **A wider search with new hardware.** Also new ALU functions, skip conditions or
   formats, each needing generated RTL. Much larger, and a poor first step until the
   method is shown to work.
3. **Hand study again,** as in D-008. Cheap, but answers T7's question with "no".

## Proposed method (option 1)
1. **Table-driven decode.** `f1_core`'s ALU decode becomes a table: opcode → control word.
   A candidate ISA is then a table, and Yosys builds its decode. The unchanged 1.0 table
   must give the same cell count as today's core, so the refactor costs nothing.
2. **Kernels written once, lowered per ISA.** The four D-002 kernels are written once in a
   small intermediate form (abstract operations: and-not, add with carry, …). For each
   candidate, the lowering picks the cheapest available instruction sequence for each
   abstract operation. Those sequences come from a **superoptimiser**: an exhaustive
   search over sequences of up to 3 instructions, each checked against the operation (by
   SMT, or exhaustively on 16-bit inputs). The lowered kernels are checked against the
   reference interpreter and the D-002 check values, as now.
3. **Score with the real toolchain, in two stages.**
   - Screening: cycles from the reference interpreter (exact, seconds per candidate) and
     cells from one nextpnr seed. That is enough to rank, not to report.
   - Finalists: the full rules, 16 seeds (median and worst), RTL simulation, and the
     lockstep check against the C ISS.
4. **Controls.** ISA 1.0 is a candidate, and must come out at its known score (61,215).
   D-008's hand-chosen variants must also be found, ranked where their measurements put
   them.
5. **Report.** Which instructions each kernel actually used, so that a win is explained
   rather than only measured.

**New if:** the search ranks candidates on measured cells and clocks from the toolchain, not
on a cost model, and it finds an ISA that beats the hand design on the D-002 score.

## Decision (owner, 2026-12-02)
1. **Option 1:** the existing ALU only. The search covers the operation sets of the two ALU
   formats, drawn from the 14 operations, plus the load/store offset width.
2. **Research only.** ISA 1.0 stays the scored ISA. Adopting a winner as ISA 1.1 would be
   a separate decision.
3. **Automatic kernels.** The kernels are written once and lowered per candidate by a
   superoptimiser. It is written in Python, inside `isa/` and `bench/`, with no new tools.
   The finalists' kernels are checked by hand.

**Amended by the owner the same day (decision 1).** A count of the instructions the four
kernels actually execute (ISA 1.0, thread 0) showed a problem with decision 1:

| kernel | instructions | most-run classes |
|---|---:|---|
| crc16 | 10,723 | add-imm 2,561, jump/branch 2,304, shl 2,056, skip 2,048, xor 1,232 |
| sort | 7,604 | jump/branch 2,750, compare 1,895, add-imm 984, load 981, store 919 |
| mul16 | 7,368 | rcr 2,048, add-imm 1,217, jump/branch 1,088, shr 1,024, skip 1,024, add 569 |
| memcpy | 1,552 | add-imm 769, store 257, load 256, jump 256 |

- The kernels never run `and` or `or`.
- None of the six extra operations shortens any of their loops.
- So a search over the ALU alone cannot reduce cycles. Its only lever would be dropping
  operations the kernels do not use, for perhaps 0–3 decode cells: under 1%, below the
  clock's placement noise, and over-fitted to four kernels.
- Control flow (jumps, branches, skips) is the most-run class in crc16 and sort.

Decision 1 now reads:
1. **The existing ALU plus the conditions.** The search covers:
   - the operation sets of the two ALU formats, from the 14 operations;
   - the skip conditions: which 8 predicates on rd and C the condition unit tests;
   - the branch conditions, including the jump format's reserved code 3;
   - the load/store offset width.

   Only small new logic is allowed: decode and the condition unit. **Guard against
   over-fitting:** a candidate may drop an operation or condition of ISA 1.0 only if it
   stays expressible in at most 2 instructions. The superoptimiser checks this.

## Consequences
- The table-driven decode is an `rtl/` change, so it needs `make report` rows and must not
  change the core's cells or clock.
- No change to the scored ISA unless the owner decides it separately.
