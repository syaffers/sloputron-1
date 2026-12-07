# sloputron-1

An original 16-bit CPU for the Lattice iCE40HX1K (iCEstick). The goal is the most benchmark
work per logic cell. Every design choice rests on numbers measured on this chip with a
pinned open-source toolchain (OSS CAD Suite 2026-11-01).

## What it is
- **A 4-thread barrel CPU** (D-006). Four programs take turns, one instruction each per
  clock. Each instruction has four clocks to finish, so there are no pipeline hazards and
  no forwarding logic.
- **State lives in block RAM.** Registers (16 × 16 bits per thread) and the PCs sit in
  BRAMs, so the core itself stays small. The carry flag travels with its thread through the
  pipeline: one flip-flop serves all four (D-014).
- **ISA 1.0** (D-008): 16-bit instructions, two-operand ALU, skips and conditional
  branches on carry, carry shifts, loads and stores with a 4-bit offset. One TOML file,
  [`isa/isa.toml`](isa/isa.toml), generates the [spec](docs/isa/isa.md), the RTL decode
  and the simulator's decode, and drives the assembler.

## Where it stands
| | Cells | Clock (nextpnr, 16 seeds, median / worst) |
|---|---:|---|
| The core, as scored (score **80,467**: iterations/s per 1000 cells, D-002 kernels) | 274 | 121.8 / 106.3 MHz |
| The whole CPU on the board: core, 4 KB ROM, 2 KB RAM, UART, LEDs | 383 of 1,280 | 114.2 / 108.5 MHz |

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/progress-core-dark.svg">
  <img alt="The scored core, every change since Phase 3: score 33,264 to 80,467, clock 74.0 to 121.8 MHz, cells 330 to 274, with dashed lines at the ISA and measurement changes" src="docs/progress-core-light.svg">
</picture>

Every change that moved the scored core, in commit order ([data](docs/progress.csv)). A
dashed line means the points on either side are not like for like:
- **ISA v3:** a carry flag replaced the register compare that steered the next PC.
- **ISA 1.0 (D-008):** branch on carry, carry shifts, a load/store offset.
- **Real core scored (D-009):** until then the score was measured on a benchmark copy of
  the CPU. From then on it is the board's core itself, with its start-up hold. That change
  alone took the score from 48,768 to 46,175.

"v3 again" is the same design measured again: the difference is placement noise.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/progress-board-dark.svg">
  <img alt="The whole CPU on the board: measured clock limit 114 to 171 MHz, cells 461 to 383" src="docs/progress-board-light.svg">
</picture>

The clock is measured on the chip with the PLL ([data](docs/progress_board.csv)). Until
step 2b it is the highest clock that all 3 builds pass. From **T5 method** on, it is the
median over 16 placements, each run up to its own limit. Both charts are redrawn by
`make progress`.

Phase 4 (in progress) took the core from 374 cells and a score of 46,175
(`docs/phase4/alu.md`).

- **On the board** it prints a banner and echoes bytes over the UART. With the PLL it runs
  a self-checking stress test correctly up to 171 MHz (median over 16 placements;
  162–183) ([board I/O registered](docs/phase4/alu.md), method from [T5](docs/research/t5_timing.md)).
- **Verification:** a C instruction-set simulator checks every instruction the RTL
  finishes, in lockstep, on test programs and random ones.
- **Proven timing isolation** ([T1](docs/research/t1_theorem.md)): on the RTL, by
  k-induction, every thread finishes one instruction every 4 clocks, and nothing one thread
  does can change what another thread sees or when. Eight planted leaks are all caught.
- **For scale,** the smallest existing cores measured the same way are SERV (336 cells,
  but about 36 clocks per instruction) and Leros (343 cells, 84 MHz)
  ([baselines](docs/phase0/baselines.md)).

**Now:** research threads ([list](docs/research/threads.md)), a breadth-first look before
more Phase 4 tuning ([plan](docs/phase4/plan.md)).
- Phase 4 step 2c, a per-thread skip flag instead of PC+2 (D-012): 25 cells fewer, score
  +13.3%, board limit median 138 → 147 MHz. Parked until T1 could prove it leaks nothing
  between threads; it passes the proofs unchanged ([details](docs/phase4/alu.md)).
- Phase 4 step 2d (D-013): measured on the board, the block RAMs read wrong for 1.33–2.67 µs
  after configuration. The start-up hold went from 85 to 5.3 µs: 5 cells fewer, score
  70,375 ([details](docs/phase4/hold.md)).
- Phase 4 step 2e: the load/store offset is kept. It costs 7 cells, but without it sort is
  12% slower; net about −0.7% (estimate, [D-008](docs/decisions/D-008-isa-1.0.md)).
- Phase 4 step 3a: the ALU's sum now passes one LUT instead of two before its register.
  3 cells more, clock +5.7%, score 73,600 (+4.6%); board limit median 147 → 154.5 MHz
  ([details](docs/phase4/alu.md)).
- Phase 4 step 3b (D-014): the carry flag left the PC's BRAM word. Planned as 4 flip-flops,
  one per thread; a planted leak the proof did not catch showed that one is enough, because
  C travels with its thread. Same 274 cells, clock +9.3%, score **80,467** (+9.3%). On the
  chip the limit did not follow (150 MHz, 3a 154.5, within noise): the board's I/O decode
  most likely limits it ([details](docs/phase4/alu.md)).
- The board's I/O decode registered: UART and LED writes act one clock later (D-007
  amendment). 9 cells more on the board; the chip's limit median 150 → **171 MHz**, so the
  chip follows the core again. The score is unchanged ([details](docs/phase4/alu.md)).
- T1, timing isolation: done.
- T5, does nextpnr's clock predict the chip: done. 16 placements of one design run up to
  127.5–150 MHz on the board, 1.35–1.62× nextpnr's figure. nextpnr ranks them only weakly
  ([findings](docs/research/t5_timing.md)).
- T7, a search that designs the ISA: no instruction set in its space makes the kernels
  faster, but it found a sort loop 11.3% shorter on ISA 1.0. Not adopted: the scored
  kernels stay fixed so scores stay comparable ([first results](docs/research/t7_isa_search.md)).
- Cross-platform check: every Phase 4 step, rebuilt on Linux x86, Linux ARM and macOS
  ARM, gains on all three (base → 3b: ×1.69–1.76). Linux ARM reproduces this machine's
  numbers exactly ([table](docs/process.md#platforms); the workflow `core-platforms` reruns it on
  demand).

## Quick start (Debian or macOS)
```
scripts/setup_debian.sh        # or scripts/setup_macos.sh; installs the pinned toolchain
make sim lint                  # all simulations, the ISS and the lockstep check
make formal                    # the T1 proofs (SymbiYosys)
make prog D=sloputron          # build and flash the CPU (board on this machine)
make uart-test                 # echo test through the board's UART
make help                      # everything else
```

## Where to read more
| | |
|---|---|
| Project brief, rules, status | [`CLAUDE.md`](CLAUDE.md) |
| Decisions, one record each | [`docs/decisions/`](docs/decisions/README.md) |
| Phase 0: survey, baselines, shortlist | [`docs/phase0/`](docs/phase0/) |
| Phase 1: board bring-up | [`docs/phase1/bringup.md`](docs/phase1/bringup.md) |
| Phase 2: primitive costs, datapath skeletons | [`docs/phase2/`](docs/phase2/) |
| Phase 3: benchmarks, the chosen CPU, the board, verification | [`docs/phase3/summary.md`](docs/phase3/summary.md) |
| Phase 4: optimise cells and clock | [`docs/phase4/plan.md`](docs/phase4/plan.md) |
| Research threads (T1–T7) | [`docs/research/threads.md`](docs/research/threads.md) |
| Measurement and CI rules | [`docs/process.md`](docs/process.md) |
