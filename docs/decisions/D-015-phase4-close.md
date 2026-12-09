# D-015 — Phase 4 closes: step 3d dropped, the score keeps nextpnr's clock

**Status:** accepted by the owner, 2026-12-08 (both proposed by Claude).
**Builds on:** D-002 and D-004 (the figure of merit), D-009 (the scored core), D-010 / T5
(nextpnr against the chip), `docs/phase4/plan.md` step 3, `docs/phase4/summary.md`.

## Context
After step 3c (`alu.md`) the scored core is 278 cells at 127.2 / 113.6 MHz, score 82,811.
Two questions were open before Phase 4 could close.

1. **Step 3d, 8 threads and a 5th pipeline stage.** It was planned only in case steps 3b
   and 3c left the 16-bit add as the limit: a 5th stage would split it over two clocks.
   After 3c the add is the slowest path in 1 seed of 16. The others are the score
   harness's LED port (10), the instruction decode (4) and the skip path (1). A 5th stage
   needs a new pipeline and new kernels, and one program would run at an eighth of the
   clock instead of a quarter.
2. **Which clock the score uses.** The score uses nextpnr's estimate (median over 16
   seeds). On the chip, T5's method measures the whole board design at about 1.5–1.8×
   that figure (175.5 MHz median after step 3c).

## Options
1. 3d: **drop it (chosen)**; build it as a probe first (1–2 days, gain unknown); or park
   it as a research idea.
2. The clock: **nextpnr's, with the chip's limit reported beside it (chosen)**; or the
   chip's measured limit.

## Decision
- **3d is dropped.** Its reason is gone, and no single path is left for it to split.
- **The score keeps nextpnr's clock.** It is repeatable (CI reproduces it, on three
  platforms; `docs/process.md`), it costs minutes, and the baselines are scored the same
  way. The chip's clock comes from one board, takes about 2.5 hours per design, and is
  measured on the board design, not the scored harness. It stays in the reports, beside
  the score, as now.

## Consequences
- Phase 4's steps are all measured and adopted or rejected (`plan.md`); the summary is
  `docs/phase4/summary.md`.
- "Measured Fmax" in the figure of merit (CLAUDE.md) means nextpnr's 16-seed median, as
  until now. The chip's figure confirms it is conservative; it does not replace it.
