# Process: measurements, results.csv and CI

## The rule
Every commit that changes hardware (`rtl/`, `board/`) also adds a row per design to
`results.csv`. Rows are produced by the flow, never typed by hand.

```
make report NOTE="what changed and why the numbers moved"
git add -A && git commit
```

## Columns
| Column | Meaning |
|---|---|
| date | day of measurement |
| commit | HEAD the measurement was taken on, `+dirty` if uncommitted changes were included. A commit cannot contain its own hash, so a row describes the commit that adds it. |
| design | design name (= top module) |
| cells, cells_avail | nextpnr `ICESTORM_LC` used / available, post-placement |
| brams | nextpnr `ICESTORM_RAM` used |
| fmax_median, fmax_worst | MHz, `clk` domain, over `seeds` nextpnr seeds (1..N), target 100 MHz |
| seeds | number of seeds (≥ 16) |
| toolchain | OSS CAD Suite release; Yosys; nextpnr |
| platform | where the sweep ran, e.g. `linux-x86_64`, `linux-aarch64` |
| bench_cycles, code_size | filled once a CPU runs the benchmarks (Phase 3+) |
| note | required whenever cells go up or median Fmax falls more than 2% |

## What CI checks (`make check`, `scripts/check_results.py`)
1. **Budget:** every design ≤ 1216 LC (95% of 1280) and ≤ 16 BRAMs.
2. **Not stale:** cells and BRAMs match the newest row for the design exactly. They are
   the same on every platform. **Fmax is not checked** (D-018). CI prints its own median
   beside the row's, with the difference, in the log and the job summary, for information.
3. **Present:** every design has at least one row.
4. **No silent regression:** versus the previous row, more cells, or a > 2% Fmax drop
   from the previous row of the same platform, needs a non-empty `note`.
5. **A row per hardware change:** if `rtl/` or `board/` changed since `HEAD^`,
   `results.csv` changed too.

CI also lints, runs the self-checking simulations and uploads the bitstreams.

## Platforms
The pinned toolchain gives bit-identical results run to run on one platform: GitHub's
linux-x86_64 runner reproduced this machine's numbers exactly. Across platforms, cell and
BRAM counts are identical, but nextpnr's placements differ slightly. Measured 2026-11-23 on
`uart_echo`, 16 seeds:

| Platform | Median Fmax | Worst Fmax |
|---|---|---|
| linux-x86_64 | 172.83 MHz | 158.28 MHz |
| linux-aarch64 (Debian board machine) | 172.83 MHz | 158.28 MHz |
| darwin-arm64 (Apple Silicon) | 172.00 MHz | 163.91 MHz |

linux-aarch64 matches linux-x86_64 exactly (blinky too). Between Linux and macOS, medians
differ by 0.5% and worst seeds by 3.5%. (Since D-020, 2026-12-10, the project runs on
Linux only; the darwin-arm64 rows and tables here stay as measured.) Tables
that compare designs (Phase 3 and 7) use **linux-x86_64** numbers, which is what CI runs,
so every design is compared on one platform.

**The CPU design does differ between linux-aarch64 and linux-x86_64** (2026-12-07). The
small designs above match exactly, but `sloputron` does not: its 16-seed median differs by
up to 5% between platforms, either way, with identical cells.

| `sloputron` | linux-aarch64 (here) | linux-x86_64 (CI) | darwin-arm64 (CI) |
|---|---:|---:|---:|
| 401 cells (step 2b) | 97.74 | 96.60 | 98.22 |
| 375 cells (step 2c) | 97.18 | 98.22 | 96.59 |
| 370 cells (step 2d) | 98.90 | 97.12 | 97.62 |
| 372 cells (step 3a) | 99.90 | 94.61 | 95.97 |

Until 2026-12-09 CI also failed when its Fmax median was more than 3% from the row made
here, and each time the fix was to copy CI's own figures into results.csv as rows for its
platforms. That happened four times (commits 89b70c2, 4200f83, 22d4953, f0d9134), never
for a real problem. Those rows stay. Since D-018 CI does not fail on Fmax, so no such rows
are needed: speed is compared between rows made on one platform (rule 4, and the score),
where the offset is the same for every row.

**Every Phase 4 step, on three platforms** (2026-12-07, workflow `core-platforms`, run
47832100058; [`docs/phase4/core_platforms.csv`](phase4/core_platforms.csv)). The scored core
(`bench/run.py core`, 16 seeds, same toolchain) measured at each step's own commit. It runs
only when started by hand (`gh workflow run core-platforms.yml`); add a step to its matrix
to measure it.

| step | linux-aarch64 | linux-x86_64 | darwin-arm64 |
|---|---:|---:|---:|
| base | 46,175 | 45,720 | 46,388 |
| 2a | 54,208 (+17.4%) | 53,471 (+17.0%) | 53,471 (+15.3%) |
| 2b | 61,215 (+12.9%) | 61,744 (+15.5%) | 61,215 (+14.5%) |
| 2c | 69,356 (+13.3%) | 69,382 (+12.4%) | 69,854 (+14.1%) |
| 2d | 70,375 (+1.5%) | 71,590 (+3.2%) | 70,949 (+1.6%) |
| 3a | 73,600 (+4.6%) | 73,600 (+2.8%) | 72,576 (+2.3%) |
| 3b | 80,467 (+9.3%) | 80,467 (+9.3%) | 78,552 (+8.2%) |
| base → 3b | ×1.74 | ×1.76 | ×1.69 |

- GitHub's linux-aarch64 runner reproduced `docs/progress.csv` exactly at every step:
  cells, median and worst Fmax, score. The measurements are repeatable on another machine.
- Every step gains on every platform. Cells are identical; only Fmax moves, by at most
  2.4% for one step's median (3b, darwin-arm64), so a step's gain can differ by a few
  points between platforms. The smallest step, 2d (+1.5–3.2%), is mostly its 5 cells.
- Only gains well above that spread are firm on one platform's figure. Below about 3%,
  check the other platforms before calling it a gain.

The linux-arm64 OSS CAD Suite build has no GHDL plugin, so the Leros baseline (VHDL) can't be
rebuilt on linux-aarch64. Every other baseline builds there.

## Adding a design
Add it to the registry at the top of the `Makefile`:
```
DESIGNS += foo
foo_SRC := rtl/.../foo.sv ...
foo_TB  := sim/foo_tb.sv          # optional, self-checking, prints PASS / $fatal
```
The top module must be named after the design and use the port names in
`board/icestick.pcf`.

## Hardware Fmax confirmation
nextpnr's Fmax is an estimate until it has been confirmed on the board with a PLL sweep.
The harness for that (self-checking design + PLL configurations generated by `icepll`)
arrives with the first CPU skeleton; until then, nextpnr Fmax is labelled as such.
