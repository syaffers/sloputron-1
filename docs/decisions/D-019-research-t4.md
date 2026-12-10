# D-019 — Take up research thread T4 at W = 8: an 8-bit datapath

**Status:** accepted by the owner, 2026-12-10 (T4 proposed in `docs/research/threads.md`).
**Builds on:** D-001 (the shortlist), D-006 (F1 with 4 threads), Phase 2's skeletons
(`docs/phase2/skeletons.md`).

## Context
Since D-006 every design has had a 16-bit datapath. T4 asks whether a narrower one does
more work per cell: fewer cells, but more clocks per instruction. Claude estimated before
the experiment that 16 bits wins, and that W = 8 is the closest case, so if 8 bits loses
clearly, 4 and 1 bits lose too.

## Decision
- T4 is taken up as research, at W = 8 only, on the Phase 2 skeleton harness
  (`skel/`): the same instruction set, the same programs and the same harness as the
  16-bit F1 skeleton, so the width is the only difference.
- The new skeleton is `skel/rtl/skel_f1w8.sv` (harness `CORE = 6`). The scored core and the
  board design do not change.
- Results and conclusion: `docs/research/t4_width.md`.

## Consequences
- No change to the score, the core or the board.
- If 8 bits had won, building an 8-bit `f1_core` would have been a separate decision.
