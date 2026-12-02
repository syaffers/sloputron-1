# T5 — Does nextpnr's clock predict the chip?

**Status: done (2026-12-02).** First analysis from data already in the repo (2026-11-27),
then the designed experiment: 16 placements, each run to its own limit, 3 times. Decision:
D-010.

**In short:**
- the same design, placed 16 ways, runs up to 127.5–150 MHz on the board. That is 1.35–1.62×
  nextpnr's figure for each placement;
- nextpnr's figure ranks the placements only weakly: Spearman's ρ = 0.39, 95% interval
  −0.19 to 0.81. With 16 placements that cannot be told apart from no ranking at all;
- a placement's own limit is repeatable to within one clock step (3 MHz).

**Toolchain:** OSS CAD Suite 2026-11-01 (Yosys 0.70+286, nextpnr-ice40 0.11.1-85-ga2c64799),
linux-aarch64. One iCEstick, at room temperature.

## The data we have
There are 74 board builds in `docs/phase3/board_sweep.csv` (ISA 0.3 and 1.0) and
`docs/phase4/board_sweep.csv` (step 2b). `scripts/board_sweep.py` makes one build per clock
setting, because the PLL setting is part of the design. So each row is a different placement,
tested at one clock only:
- nextpnr's figure for each build is recorded;
- whether that build passed the stress test at its clock is recorded;
- the build's own limit, the clock at which it would start to fail, is **not** recorded.

## Finding 1 — the board's clock figure is often not the CPU's
nextpnr reports the slowest path in the whole design. Of the build folders still in
`build/board_sweep/`, 34 can be matched to a row in the CSVs (same seed, clock and nextpnr
figure). Those are all 23 Phase 4 builds, plus 11 Phase 3 ISA 1.0 builds at 108–129 MHz.
Their slowest paths:

| slowest path | Phase 4 | Phase 3, ISA 1.0 | nextpnr figure |
|---|---:|---:|---|
| starts in the CPU (a register read), ends at `pcm`, `y3`, the LEDs or the UART transmit register | 16 | 4 | 87.9–103.4 MHz |
| **inside the UART receiver's bit counter** (`u_rx.count`) | 7 | 7 | 75.3–89.9 MHz |

In those 14 builds, the reported clock says nothing about the CPU. They include:
- all three Phase 3 builds at 123 MHz (75.3, 77.8 and 79.7 MHz), which are the "77.8 MHz
  build ran at 123 MHz" example in `threads.md`;
- at 129 MHz, two builds whose slowest path had the same nextpnr figure (89.9 MHz). One
  passed and one failed. Those builds passed, but the stress test checks the CPU's
answers. It only weakly checks the receiver: it sends one byte at a time, and the reply comes
whatever byte arrives.

**Consequence.** Comparing board results against the board's nextpnr figure mixes two
circuits. The core's own score (`bench/run.py core`) has no UART, so it is not affected.

## Finding 2 — the figure does not separate passes from failures
Ratio = the clock the build was run at ÷ nextpnr's figure for that build:

| design | builds | highest ratio that passed | ratios that failed | lowest failing clock |
|---|---:|---:|---|---:|
| Phase 3, ISA 0.3 | 26 | 1.54 | 1.41–1.56 | 117 MHz |
| Phase 3, ISA 1.0 | 25 | 1.63 | 1.43 | 129 MHz |
| Phase 4, step 2b | 23 | 1.50 | 1.50–1.59 | 138 MHz |

- The ranges overlap: builds failed at ratios lower than other builds passed at. So no
  single safety margin over nextpnr's figure predicts pass or fail.
- One sign that placement matters more than the figure: Phase 3 ISA 0.3, seed 3, failed at
  117, passed at 120, then failed at 123 and 126. Each of those clocks is a different
  placement.
- In the band where passes and failures overlap, nextpnr's figure ranks them only weakly:
  - ISA 0.3, 117–123 MHz, 7 builds: area under the ROC curve 0.79 (1.0 would be a perfect
    ranking, 0.5 chance);
  - ISA 1.0 at 129 MHz, 3 builds: 0.25.

  These samples are tiny, and they still include the UART-receiver figures from finding 1.

**What could be said then:** no build failed below 1.41× its nextpnr figure, and none passed
above 1.63×. (The designed experiment below then found a placement failing at 1.38×.) Whether nextpnr *ranks* builds correctly cannot be
answered from these data, because no build's own limit was measured.

## The designed experiment
**Method** (`scripts/t5_limits.py`; data in `t5_limits.csv`):
- **One placement, many clocks.** Each seed (1–16) of the board design (`sloputron`, the
  Phase 4 step 2b core, 427 cells) is built once, for 132 MHz. Then only the PLL's divider
  bits in the `.asc` file are rewritten (Project IceStorm's bit database), so every clock
  of a seed runs the same placement and routing.
  - Checked: decoding the PLL bits of 7 earlier builds gives `icepll`'s settings for their
    clocks. A patched file differs from the original in exactly the changed bits.
  - The UART divider stays the one built for 132 MHz, so the baud rate scales with the
    clock. The host follows it.
- **Clocks:** 120 to 132 MHz in 1.5 MHz steps, then 3 MHz steps. These are all the PLL can
  make from the 12 MHz oscillator: its comparison frequency must be at least 10 MHz, so the
  input cannot be divided.
- **Test:** the stress test from the board sweeps. Replies must be well formed, the
  failure counts 0, every worker's count must rise, and the clock measured from the pass
  rate must be within 1% of the PLL setting (526 passes, largest deviation 0.32%). Each
  point is flashed and run for 4 s.
- **Limit** = the highest clock that passes below the first failure. Each seed goes up
  until two clocks in a row fail.
- **3 rounds**, each visiting the seeds in a new random order, so slow drift such as room
  temperature is not mixed up with the seed. 622 points, 1 h 20 min. One board, room
  temperature, not controlled or measured.
- **The CPU's own figure** (step 2 of the plan) could not be had. nextpnr reads
  `set_false_path` but ignores it ("does not do anything (yet)"), so the UART receiver
  cannot be left out of its analysis. Instead, each build's slowest path is labelled: the
  CPU in 14, the UART receiver in 2.

**Results**, by nextpnr's figure (limit = median of the 3 rounds):

| seed | nextpnr (MHz) | slowest path | limits, rounds 1–3 | limit | limit ÷ nextpnr |
|---:|---:|---|---|---:|---:|
| 15 | 87.64 | CPU | 127.5, 127.5, 129 | 127.5 | 1.45 |
| 3 | 87.86 | CPU | 135, 135, 132 | 135 | 1.54 |
| 1 | 88.40 | CPU | 141, 141, 141 | 141 | 1.60 |
| 16 | 88.84 | CPU | 135, 132, 135 | 135 | 1.52 |
| 6 | 89.12 | CPU | 129, 129, 129 | 129 | 1.45 |
| 12 | 89.12 | CPU | 144, 144, 144 | 144 | 1.62 |
| 9 | 90.36 | CPU | 144, 144, 144 | 144 | 1.59 |
| 13 | 91.33 | CPU | 135, 135, 138 | 135 | 1.48 |
| 2 | 92.17 | CPU | 132, 132, 132 | 132 | 1.43 |
| 7 | 92.17 | CPU | 144, 141, 144 | 144 | 1.56 |
| 11 | 92.46 | UART receiver | 141, 141, 141 | 141 | 1.52 |
| 5 | 95.94 | CPU | 138, 138, 138 | 138 | 1.44 |
| 8 | 96.59 | CPU | 150, 147, 150 | 150 | 1.55 |
| 10 | 96.59 | CPU | 138, 141, 138 | 138 | 1.43 |
| 4 | 97.64 | UART receiver | 132, 130.5, 132 | 132 | 1.35 |
| 14 | 99.62 | CPU | 150, 150, 150 | 150 | 1.51 |

- **Spread.** nextpnr's figures span 87.6–99.6 MHz (14%). The limits span 127.5–150 MHz
  (18%). Median limit 138 MHz, 1.51× the median figure.
- **Ranking.** Spearman's ρ = 0.39. The 95% bootstrap interval is −0.19 to 0.81, and a
  permutation test gives p = 0.06 against no ranking. The 14 CPU-critical builds alone give
  ρ = 0.56. Examples:
  - seeds 1 and 12 are among the lowest figures (88–89 MHz) and among the best limits
    (141–144);
  - seed 4 has the third-highest figure (97.6) and one of the lowest limits (132).
- **Margin.** Limit ÷ figure ranges from 1.35 to 1.62. Seed 4 failed at 1.38× in two rounds
  and at 1.35× in one, below the 1.41× of the first analysis.
- **Repeatability.** 8 of 16 seeds moved between rounds, always by one clock step (1.5 or
  3 MHz), never more. Because the rounds visit the seeds in random order, this is run-to-run
  noise, not drift.
- **How builds fail.** Of the 96 failing points:
  - in 56 the board sent no reply at all;
  - in 19 (seeds 4, 5, 6, 10, 11, 12 and 14) the CPU kept replying but counted wrong
    answers, which is a timing failure inside the CPU itself;
  - the rest sent malformed replies.

  In 5 failing points the board left the test waiting on the serial port. The test has a
  34 s limit for this, and those points count as failures.

**What it means for the project:**
1. **A single nextpnr figure says little about one build.** A change that moves the 16-seed
   median by 2% (Phase 4 step 2a) is well inside the 18% spread of limits between
   placements of one design. Whether such a change made the chip faster cannot be told from
   nextpnr. It needs a board sweep over many placements.
2. **Medians are still the right summary.** The score's 16-seed median compares designs, not
   placements. These data do not show that comparing medians is wrong. They show the
   per-placement scatter that the median averages over.
3. **A safe clock.** On this board, every placement passed at 1.35× its nextpnr figure or
   less (and 127.5 MHz in absolute terms). That is one board at one temperature, so it is
   not a guarantee.
4. **Not changed:** the scoring rule. Scoring on a measured clock would be a separate owner
   decision (D-010).

**Possible follow-ups (not planned):**
- the same experiment on a second design, to see whether medians of limits rank designs
  as nextpnr's medians do;
- temperature control;
- a CPU-only figure, if nextpnr's false paths start to work.

**What would be new.** A per-placement calibration of nextpnr against one iCE40: limits
measured on fixed placements by patching only the PLL bits. Whether this is new waits for a
literature check (D-010).
