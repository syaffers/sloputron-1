# D-018 — CI does not fail on nextpnr's Fmax; cells stay exact

**Status:** accepted by the owner, 2026-12-09 (proposed by Claude after PR #43).
**Builds on:** `docs/process.md` (the CI rules), D-009 and D-015 (how the score is measured).

## Context
CI (`scripts/check_results.py`) checked that results.csv describes the committed design.
For speed it compared its own 16-seed Fmax median with the newest row: within 1% of a row
from its own platform, or within 3% of a row from another one.

nextpnr's Fmax is a calculation, not a measurement, and it is exactly repeatable on one
platform. Across platforms the same design places differently: for `sloputron` the
median differs by up to 5% either way, with identical cells (`docs/process.md`,
"Platforms"). The offset is fixed for one design and changes unpredictably with every
design change, so neither more runs nor CI's own earlier figures can remove it.

The 3% check failed four times (step 3a, the registered I/O twice, the board design with
`SOFT_TX`). Each time the design was right, and the fix was a commit copying CI's numbers
into results.csv. It never caught a real problem: a stale row is caught by the exact cell
count and by rule 5 (rtl/ or board/ changed, so results.csv must change).

## Decision
- CI no longer fails on Fmax. It prints its median beside the row's, with the
  difference, in the job log and the GitHub job summary, for information.
- Unchanged: cells and BRAMs must match exactly, the cell budget, a row for every hardware
  change, and a note for any cell increase.
- The "no silent regression" rule compares a row's Fmax with the previous row **of the
  same platform** (it compared with the previous row of any platform).
- Speed comparisons that matter are made between rows of one platform: results.csv rows
  from `make report` on the board machine, and the score (`bench/`).

## Consequences
- No more results.csv commits that only copy CI's numbers. The four existing ones stay
  (rows are never dropped).
- Lost: CI would not notice a change of Fmax on a pull request that changes neither
  rtl/ nor board/ nor the cell count, which needs a toolchain or flag change. The toolchain
  is pinned.
