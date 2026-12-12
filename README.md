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
| The core, as scored (score **82,811**: iterations/s per 1000 cells, D-002 kernels) | 278 | 127.2 / 113.6 MHz |
| The whole CPU on the board: core, 4 KB ROM, 2 KB RAM, UART, LEDs, PLL (runs at 90 MHz) | 407 of 1,280 | 117.6 / 109.0 MHz |

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/progress-core-dark.svg">
  <img alt="The scored core, every change since Phase 3: score 33,264 to 82,811, clock 74.0 to 127.2 MHz, cells 330 to 278, with dashed lines at the ISA and measurement changes" src="docs/progress-core-light.svg">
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
  <img alt="The whole CPU on the board: measured clock limit 114 to 175.5 MHz, cells 461 to 407" src="docs/progress-board-light.svg">
</picture>

The clock is measured on the chip with the PLL ([data](docs/progress_board.csv)). Until
step 2b it is the highest clock that all 3 builds pass. From **T5 method** on, it is the
median over 16 placements, each run up to its own limit. From **PLL 90 MHz** (D-016) the
board design includes the PLL and runs from it by default (20 cells more). Both charts are
redrawn by `make progress`.

**Phase 4 is done** ([summary](docs/phase4/summary.md)): the core went from 374 cells and a
score of 46,175 to **278 cells and 82,811** (1.79×), with the ISA unchanged. Each step's
gain holds on Linux x86, Linux ARM and macOS ([table](docs/process.md#platforms); the
workflow `core-platforms` reruns it on demand).

- **On the board** it prints a banner and echoes bytes over the UART. With the PLL it runs
  a self-checking stress test correctly up to 175.5 MHz (median over 16 placements;
  153–189) ([step 3c](docs/phase4/alu.md), method from [T5](docs/research/t5_timing.md)).
- **Verification:** a C instruction-set simulator checks every instruction the RTL
  finishes, in lockstep, on test programs and random ones.
- **Proven timing isolation** ([T1](docs/research/t1_theorem.md)): on the RTL, by
  k-induction, every thread finishes one instruction every 4 clocks, and nothing one thread
  does can change what another thread sees or when. Eight planted leaks are all caught.
- **For scale,** the smallest existing cores measured the same way are SERV (336 cells,
  but about 36 clocks per instruction) and Leros (343 cells, 84 MHz)
  ([baselines](docs/phase0/baselines.md)).

**Latest:**
- T2, I2C from a thread: thread 0 is an I2C master at 100 kHz and 400 kHz, within every
  timing limit of the I2C specification, with clock stretching, for 9 cells and no I2C
  hardware. The devices (an EEPROM and a sensor) are modelled on a Teensy 4.1 that also
  times the wires; 21 of 21 board runs right, also at about 0.85 MHz
  ([experiment 4](docs/research/t2_soft_io.md#experiment-4-i2c-against-devices-on-a-teensy-2026-12-12)).
- T2, SPI from a thread: thread 0 reads the iCEstick's own flash at 522 KB/s with 9 cells
  of pins and no SPI hardware; 5 of 5 runs read 32 KB right, and the board matched the
  ISS's predicted rate ([experiment 3](docs/research/t2_soft_io.md#experiment-3-spi-to-the-boards-flash-2026-12-11)).
- T4, datapath width: an 8-bit version of the CPU (same instructions, same programs) is
  15% smaller but needs twice the clocks, so it does 41% less work per cell. About 216
  cells don't shrink with width, so 16 bits stays ([T4](docs/research/t4_width.md)).
- CI no longer fails when its nextpnr speed differs from the one recorded here: the same
  design places up to 5% differently on another platform, and the check had failed four
  times on that alone. Cell counts stay exact ([D-018](docs/decisions/D-018-ci-fmax-information.md)).
- T2, the whole UART as threads: the demo runs with **no UART hardware**, 301 cells
  instead of 407. Banner and echo pass on the board up to 4 Mbaud at 90 MHz, with all four
  threads busy, but the UART takes two of them. The board keeps the hardware UART by
  default; the software one is a setting ([decision](docs/research/t2_soft_io.md#decision)).
- T2, I/O done by threads: a UART transmitter written as a thread, with one flip-flop
  instead of the 36-cell hardware. On the board it sends correctly at every rate from
  115,200 baud to 12 Mbaud, 98.7 million bytes without an error
  ([details](docs/research/t2_soft_io.md), [D-017](docs/decisions/D-017-research-t2.md)).
- The board now runs at 90 MHz from the PLL by default (was 12 MHz), and a new program is
  loaded in 0.3 s with icebram instead of a 27 s rebuild: `make prog D=sloputron P=stress`
  ([D-016](docs/decisions/D-016-board-pll-icebram.md)).
- Phase 4 step 3c: the ALU's result LUT moved into the next pipeline stage, off the add's
  path. 4 cells more, clock +4.4%, score **82,811** (+2.9%; +2.2–2.8% on the other
  platforms). On the chip, 171 → 175.5 MHz, within the noise ([details](docs/phase4/alu.md)).
- Where the cells go now: every block left is one of ISA 1.0's functions at one or two
  LUTs per bit ([breakdown](docs/phase4/breakdown.md)).
- D-015: step 3d (8 threads, a 5th stage) is dropped, and the score keeps nextpnr's clock,
  with the chip's beside it ([record](docs/decisions/D-015-phase4-close.md)).
- Research: T1 (timing isolation) and T5 (nextpnr against the chip) are done; T7 found no
  faster ISA in its space ([threads](docs/research/threads.md)).

**Next:** another research thread (T3 or T6, [threads](docs/research/threads.md)) or more T2 protocols.

## Quick start (Debian or macOS)
```
scripts/setup_debian.sh        # or scripts/setup_macos.sh; installs the pinned toolchain
make sim lint                  # all simulations, the ISS and the lockstep check
make formal                    # the T1 proofs (SymbiYosys)
make prog D=sloputron          # build and flash the CPU at 90 MHz (board on this machine)
make prog D=sloputron P=stress # another program: icebram swaps it in, no rebuild (D-016)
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
| Phase 4: optimise cells and clock | [`docs/phase4/summary.md`](docs/phase4/summary.md) |
| Research threads (T1–T7) | [`docs/research/threads.md`](docs/research/threads.md) |
| Measurement and CI rules | [`docs/process.md`](docs/process.md) |
