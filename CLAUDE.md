# sloputron-1 — an original 16-bit CPU for the iCE40HX1K (iCEstick)

Read this first. The repo is the single source of truth for the project. The claude.ai
project "iCE40HX1K 16-bit CPU" mirrors `docs/`. When you change a doc here, the mirror is
updated from a claude.ai session, so say in your summary which docs changed.

## Goal and figure of merit
Design an original 16-bit CPU that gets the most useful work per logic cell while fitting
entirely in an iCE40HX1K-TQ144.
- **Figure of merit:** benchmark iterations/s at measured Fmax ÷ logic cells used, per kernel,
  combined by geometric mean. Barrels count N copies. The UART is not scored for any design.
  See D-002 and D-004.
- **Secondary:** code size; program memory is ≤ 8 KB.
- **Benchmarks:** crc16 (CCITT-FALSE, 256 B, bitwise), insertion sort of 64 words, 64×
  16×16→32 multiplies, and memcpy of 256 words. Exact inputs and check values are in
  `docs/decisions/D-002-benchmarks.md`. Assembly only; no C compiler.

## Chip facts that drive every decision
- 1,280 logic cells (LUT4 + DFF + carry). Everything counts: CPU, I/O, debug. Leave ~5%
  free for routing.
- 16 × SB_RAM40_4K (256×16 natural). Each block has 1 read + 1 write port and a
  synchronous read. A 2-read-port register file = 2 blocks with duplicated writes.
- **No LUT RAM on iCE40.** Any state outside BRAM costs one cell per bit. Measured: 512 of
  J1a's 583 DFFs are its stacks, and the 4-thread J4a needs 3,417 cells. State belongs in
  BRAM.
- Mark BRAM memories `(* no_rw_check *)` unless the value of a same-address read during a
  write matters. Without it Yosys adds about 57 LC per read port to guarantee the old value
  (`docs/phase2/primitives.md`).
- 12 MHz oscillator, 1 PLL (`icepll`). J1a runs at 48 MHz on this board.
- I/O: FT2232H (channel A = SPI flash/programming, channel B = UART), 5 LEDs, Pmod,
  16 header pins.

## Rules (non-negotiable)
- Cell and BRAM counts come from **nextpnr post-placement utilisation** (`ICESTORM_LC`,
  `ICESTORM_RAM`, via `--report`), never from Yosys `stat` alone.
- Fmax = **median over ≥ 16 nextpnr seeds**; also report the worst seed. Confirm on hardware
  with a PLL sweep.
- Every number carries its toolchain version and seed count. Label estimates as estimates.
- Published figures from other toolchains are context only; never use them for comparison.
- Prefer removing hardware to adding it: what a thread or a BRAM table can do should not be
  logic.
- Every architectural choice gets a short decision record in `docs/decisions/`.
- Every pull request updates `README.md` with what it found or changed: a line or two,
  linking to the doc that has the detail. Keep the README short.
- When a change moves the scored core (cells, Fmax or score), append its row to
  `docs/progress.csv` (`scripts/progress.py add STEP`, after `bench/run.py core` and
  `bench/score.py`) and redraw the README charts with `make progress`. Board results (cells
  from results.csv, the clock measured on the chip) go in `docs/progress_board.csv` by
  hand. Never edit or drop old rows. When the ISA, the architecture or the measuring method
  changes, give the row a `marker` (`--marker`): the chart draws a dashed line there, and
  the README explains it. Look at it before
  committing: `uv run --with resvg-py scripts/progress.py preview` -> `build/progress-*.png`.
- CI checks cells exactly but does not fail on Fmax, which differs by platform (D-018).
  Do not add CI's figures to results.csv to quiet it.
- (Phase 1 onward) Every commit appends a row to `results.csv`: commit, cells, BRAMs, Fmax
  median/worst, benchmark cycles, code size. CI fails if the design exceeds the cell budget
  or regresses without a note.

## Toolchain (pinned)
- OSS CAD Suite **2026-11-01**: Yosys 0.70+286, nextpnr-ice40 0.11.1-85-ga2c64799,
  Verilator 5. Install with `scripts/fetch_toolchain.sh` (or put the same release on PATH).
- HDL: synthesizable SystemVerilog through the Yosys **slang** front end. Instantiate iCE40
  primitives (SB_RAM40_4K, SB_CARRY, SB_LUT4) directly where inference wastes cells.
- The ISA is one TOML spec (`isa/isa.toml`). It generates the SV decode package, the C
  decode header and the docs, and it drives the assembler (customasm dropped, D-008).
- The C99 cycle-counting ISS (`iss/`) checks the RTL in Verilator lockstep through the
  RVFI-style retirement port of `f1_core` (`docs/phase3/verification.md`).
- SymbiYosys formal proofs (T1, `formal/`, `make formal`). Programs are loaded with icebram
  (D-016): `make prog D=sloputron P=<program>`.
- nextpnr flags: `--hx1k --package tq144 --freq 100 --timing-allow-fail`, seeds 1..16.

## Layout
```
CLAUDE.md                 this file
Makefile                  the flow: bits, prog, sim, lint, sweep, report, check (`make help`)
results.csv               one row per design per hardware commit (docs/process.md)
board/icestick.pcf        every iCEstick pin, by port name (clk, led[4:0], uart_tx/rx, spi_*, pmod[7:0], hdr_j1/j3)
rtl/board/                top-level designs (top module name = design name); sloputron.sv = the CPU on the board
rtl/core/                 the CPU core: f1_core.sv (D-006) and isa_pkg.sv (generated from isa/isa.toml)
rtl/lib/                  shared RTL (uart_rx, uart_tx, stack_bram; sb_pll40_core, sb_io = iCE40 black boxes for slang)
isa/                      the ISA: isa.toml (single source), isa.py/asm.py (assembler), gen.py (spec doc + isa_pkg.sv + iss/isa_gen.h), iss.py (Python ISS of the board), test_isa.py
iss/                      C99 ISS (iss.c, slp-iss CLI in main.c), DPI glue for lockstep (dpi.c), random_rom.py, test_iss.py
programs/                 assembly programs: demo.s (banner + echo), stress.s (clock-sweep test), startup.s (start-up hold probe); make assembles them to build/programs/*.hex
docs/isa/isa.md           the written ISA spec (generated; edit isa/isa.toml, then `make isa`)
formal/                   T1 proofs (SymbiYosys): run.py (proofs, covers, planted leaks), t1_*.sv wrappers, f1_pair.svh (two copies), ice40_prims.v (from Yosys, gen_prims.py)
sim/                      self-checking Verilator testbenches (print PASS or $fatal); lockstep_tb.sv = CPU vs ISS
docs/process.md           results.csv protocol and CI rules
docs/phase0/              baselines.md, bibliography.md, tricks.md, shortlist.md (decision D-001)
docs/phase1/bringup.md    board bring-up steps and checklist
docs/phase2/              Phase 2 experiments (j1a_bram.md, primitives.md, skeletons.md)
docs/phase3/              Phase 3: summary.md (outcome, lessons), benchmarks.md (D-002 kernels, ISA 1.0 study), board.md (the CPU on the iCEstick, PLL sweep), board_sweep.csv, verification.md (C ISS, lockstep)
docs/phase4/              Phase 4: plan.md (optimise cells and clock), breakdown.md (step 0 score of the real core, step 1 ablation, the ablation after step 3c), alu.md (steps 2a-2c and 3a-3c, board sweeps), hold.md (step 2d), summary.md (outcome, lessons), board_sweep.csv, step2c_limits.csv, step3a_limits.csv, step3b_limits.csv (step3b_4ff_limits.csv: the replaced 4-flip-flop version), board_io_limits.csv (I/O registered), step3c_limits.csv, hold_tests.csv
docs/research/threads.md  open research threads (T1-T7), breadth-first; owner picks
docs/research/t5_timing.md  T5: nextpnr's clock against the board (D-010); t5_limits.csv = the per-placement limits
docs/research/t1_theorem.md T1: the timing-isolation theorem, premises and proof plan (D-010)
docs/research/t2_soft_io.md   T2: I/O done by threads (D-017); t2_softtx.csv = the transmitter's board runs, t2_softuart.csv = the whole UART's, t2_spiflash*.csv = SPI to the flash, t2_i2c.csv = I2C
docs/research/t4_width.md    T4: datapath width, the 8-bit F1 skeleton against the 16-bit one (D-019)
docs/research/t7_isa_search.md  T7: the ISA search (D-011); bench/t7/ = superoptimiser, sort loop variants
docs/decisions/           decision record index
baselines/                uniform harnesses for third-party cores + build.sh + results CSVs
prims/                    primitive cost table: prims.sv, run.py (harness + 16-seed sweep), prims.csv
bench/                    benchmark cores: Phase 3 copies (F1, F5; ISA v3 + D-008 extensions X) and, from Phase 4, f1_core itself (variant `core`): rtl/, sim/, kernels.py (assembler, kernels, reference interpreter), run.py (16-seed sweep -> bench.csv), score.py (figure of merit -> score.csv), ablate.py (cells per block -> ablate_3c.csv; --rev d59bb57 -> ablate.csv, step 1)
skel/                     F1–F5 datapath skeletons: rtl/, sim/ (crc16 + hazard tests), asm.py (+ reference interpreter), run.py (16-seed sweep), skel.csv; skel_f1w8.sv = T4's 8-bit F1
scripts/pnr_sweep.py      multi-seed nextpnr sweep -> LC, BRAM, Fmax median/worst/best (JSON/CSV)
scripts/report.py         append results.csv rows; scripts/check_results.py = CI gate
scripts/progress.py       the scored core's history: docs/progress.csv, progress_board.csv -> docs/progress-{core,board}-{light,dark}.svg (the README charts; fonts in scripts/fonts, OFL)
scripts/uart_test.py      host-side loopback test against uart_echo (or sloputron's echo)
scripts/board_sweep.py    PLL clock sweep on the board: build at each clock, flash, check programs/stress.s
scripts/t5_limits.py      T5: one placement per seed, clocks changed by patching the PLL bits; each placement's limit
scripts/t2_softtx.py      T2: the UART transmitter as a thread: program generator, ISS edge check, board runs
scripts/t2_softuart.py    T2: the whole UART as threads (demo with SOFT_TX + SOFT_RX): generator, ISS with a modelled host, board echo
scripts/t2_spiflash.py    T2: SPI to the board's flash from a thread (SPI_FLASH): generator, ISS with a modelled flash, board read + rate
scripts/t2_i2c.py         T2: an I2C master as a thread (I2C): generator, ISS with modelled devices and bus timing, Teensy loader, board runs
teensy/i2c_dev/           T2: Teensy 4.1 firmware, the I2C devices (EEPROM 0x50, BME280 0x76) + bus timing; tools: scripts/fetch_teensy.sh
scripts/hold_test.py      step 2d: restart the board many times per start-up hold, check what each thread read first
scripts/setup_*.sh        one-shot setup: setup_debian.sh (apt, udev, groups) / setup_macos.sh; both fetch the toolchain
scripts/fetch_*.sh        pinned toolchain and baseline sources (into tools/ and ext/, gitignored)
.github/workflows/ci.yml  lint, sim, bitstreams, 16-seed sweep, results.csv gate (linux-x86_64 + macOS arm64)
```

## Commands
```
make help                         # all targets
make bits / make prog D=uart_echo # build / flash (board machine only)
make prog D=sloputron P=stress    # the CPU (90 MHz, PLL) with programs/stress.s, swapped in by icebram
make sim lint                     # before every commit (sim also runs isa-test)
make isa                          # after editing isa/isa.toml: regenerate docs/isa/isa.md, rtl/core/isa_pkg.sv, iss/isa_gen.h
make iss                          # C ISS -> build/iss/slp-iss (make sim runs iss-test and sim-lockstep)
make formal / formal-leaks        # T1 proofs and covers / planted leaks must fail
make report NOTE="..."            # 16-seed sweep -> results.csv rows; required with any rtl/ or board/ change
make check                        # what CI runs
cd baselines && SEEDS=16 ./build.sh   # third-party baselines (after scripts/fetch_baselines.sh)
```
`baselines/build.sh` appends to `baselines/baselines.csv`. Set `CSV=<scratch file>` for trial runs.

## Status
- **Phase 0 (done):** literature survey, baselines (16 seeds), shortlist.
  - Best measured: Leros, 343 LC at 84 MHz (SERV is smaller at 336 LC, but ~36 CPI).
  - J1a: 898 LC at 88 MHz (re-measured 2026-11-23 with `no_rw_check` on the harness RAM;
    originally 1013 LC).
  - PicoRV32 small: does not fit.
  - See `docs/phase0/baselines.md`.
- **Phase 1 (in progress):** done in the repo:
  - Makefile flow, results.csv with a CI gate;
  - blinky (30 LC) and hardware UART echo (86 LC), simulation passing.
  - Board run passed 2026-11-23: blinky, UART echo PASS, 2.6 s flash (`docs/phase1/bringup.md`).
- **Phase 2 (in progress):** primitive cost table plus bare datapath skeletons of the
  finalists.
  - Experiment 1 done: J1a with stacks in BRAM is 422 LC, 10 BRAM, 87.0 MHz median (was
    898 LC, 88.5 MHz). It uses `rtl/lib/stack_bram.sv`: falling-edge speculative write, no
    bypass. See `docs/phase2/j1a_bram.md`.
  - Primitive cost table done (`docs/phase2/primitives.md`, `prims/run.py`). BRAM register
    file is 1–2 LC, against 296 LC for 8×16 in FFs. A full barrel shifter is 134 LC,
    against 14 LC for shift-by-1. Mux cost is 1/3/6 LUTs per bit for 2:1/4:1/8:1.
  - The baselines were re-measured with `no_rw_check` on the harness RAMs: 76–135 LC less
    per core. SERV now edges Leros on raw cells; the work-per-cell order is unchanged
    (`docs/phase0/baselines.md`).
  - Skeletons of F1–F4 done (`docs/phase2/skeletons.md`, `skel/`). They share an ALU and a
    harness, and each passes a crc16 test. Cells / Fmax median (16 seeds): F1 barrel
    registers 312 (4 threads) / 320 (8) at 87 MHz; F2 stack 359 at 83; F3 accumulator 292
    at 96; F4 barrel stack 338 / 345 at 87. 4 → 8 threads costs 7–8 LC. The shared ALU
    (118 LUT) is the largest block and sets most critical paths. The cost table
    under-predicts whole cores by 21–44%.
  - F5 control (D-003): F1's instructions on one thread. 329 LC at 86 MHz with one-cycle
    stalls; forwarding (368 LC, 78 MHz) does not pay. On the crc test, two-operand
    instructions give 1.24× F3's work per cell, and F1's threads add a further 1.42×
    (N copies; the UART is not scored, D-004).
- **Phase 3 (done, 2026-11-26):** benchmarks, the choice of CPU, its ISA, the board and
  verification. Summary and lessons: `docs/phase3/summary.md`.
  - D-005 narrowed the shortlist to F1 and F5; **D-006 chose F1 with 4 threads** (1.31×
    F5). D-007: hardware UART at 0xFFC–0xFFF.
  - **ISA 1.0 (D-008)** = 0.3 + `bcc`/`bcs` + carry shifts (`rcl`/`rcr`) + a 4-bit
    load/store offset: 1.23× the work per clock per cell. `isa/isa.toml` generates the
    spec, `rtl/core/isa_pkg.sv` and `iss/isa_gen.h`, and drives `isa/asm.py`.
  - **Scored core** (benchmark copy `bench/rtl/r_f1.sv`, X = 7): 354 LC, 95.4 / 91.8 MHz,
    **score 48,768** (iterations/s per 1000 core cells, geometric mean, 16 seeds).
  - **On the board** (`sloputron`, `docs/phase3/board.md`):
    - 482 LC, 15 BRAMs, 91.2 / 87.5 MHz (16 seeds);
    - the banner and a 4,096-byte echo pass;
    - with the PLL, every build passes the stress test up to 126 MHz, so nextpnr is
      conservative by at least 25%;
    - the core holds for 1,024 clocks at start-up, because iCE40 BRAMs read wrong just
      after configuration.
  - **Verification** (`docs/phase3/verification.md`):
    - the C99 ISS (`iss/`) counts clocks exactly;
    - `make sim-lockstep` checks every RTL instruction against it: demo, stress and 8
      random ROMs, 0 mismatches;
    - all 9 planted bugs were caught.
- **Phase 4 (done, 2026-12-08): optimise cells and clock** (`docs/phase4/plan.md`; outcome
  and lessons: `docs/phase4/summary.md`). The ISA stays at 1.0. Result: **278 LC,
  127.2 / 113.6 MHz, score 82,811** (1.79× the step 0 baseline); board 387 LC, chip limit
  median 175.5 MHz.
  0. Done: the real core (`f1_core`, with its start-up hold) is 374 LC, 95.4 / 90.7 MHz,
     score 46,175 (`bench/run.py core`). D-009: it is the Phase 4 baseline.
  1. Done: `docs/phase4/breakdown.md` (`bench/ablate.py`). ALU result multiplexer 102 LC,
     next-PC + PC+2 63, operand multiplexer 49, write-back multiplexer 20, hold 19.
  2. Shrink the largest blocks (`docs/phase4/alu.md`).
     - 2a done: the ALU result path mapped by hand (sum or s from the adder's own LUT, then a
       logic LUT and a shift LUT per bit; shl as rd + rd): 312 LC, 93.5 MHz, score 54,208.
     - 2b done: the operand is "rs or im2", where im2 is one constant register set in S1
       (sext imm, {imm, 0} for ldhi, PC+1 for jal, the jump target):
       **301 LC, 101.8 / 97.4 MHz, score 61,215**; board 401 LC, 97.7 / 94.6 MHz. On the
       board (2026-11-27): echo passes; the PLL sweep passes up to 132 MHz on 3 builds
       (126 in Phase 3), fails at 138 (`docs/phase4/board_sweep.csv`).
     - 2c done (D-012, 2026-12-02): a taken skip writes PC+1 with a per-thread skip flag K
       beside C in `pcm`; the next fetch adds K. PC+2 and its registers go:
       **276 LC, 105.8 / 101.9 MHz, score 69,356**; board 375 LC. T1's proofs pass
       unchanged and leak L1 (K shared) is caught. Board, T5's method: limit median over 16
       placements 138 → 147 MHz (`docs/phase4/step2c_limits.csv`).
     - Critical paths now spread over the skip test into K, the ALU output and the harness.
     - 2d done (D-013, 2026-12-03, `docs/phase4/hold.md`): on the board the RAMs read wrong
       for 1.33–2.67 µs after configuration (`scripts/hold_test.py`, `programs/startup.s`,
       100–400 restarts per hold). The hold is now 64 clocks at 12 MHz (≥ 5.33 µs at any
       clock; was 1,024): **271 LC, 105.4 / 101.4 MHz, score 70,375**; board 370 LC.
     - 2e done (2026-12-03): the load/store offset is kept (7 cells; without it sort is 12%
       slower, net about −0.7%, estimate). ISA 1.0 unchanged; note in D-008.
  3. Shorten the critical path (`alu.md`, "Step 3a"). By step 2d the add itself was the
     slowest path in 14 of 16 seeds, not C → `pcm`; the plan was reordered.
     - 3a done (2026-12-03): the sum passes one LUT, not two (the shift choice moves before
       the last LUT; `shr` = v & (rd + ~rd)): **274 LC, 111.5 / 106.2 MHz, score 73,600**
       (+4.6%); board 372 LC. Proofs pass, all 8 leaks caught. Board, T5's method: limit
       median 147 → 154.5 MHz (`docs/phase4/step3a_limits.csv`).
     - 3b done (D-014, 2026-12-07): C leaves `pcm`. Accepted as 4 flip-flops, one per
       thread (283 LC, score 75,102); its planted leak L2, "one flip-flop for all", was not
       caught because it is not a leak: C travels with its thread, and one flip-flop carries
       it from S3 to the thread's next S0. Built that way: **274 LC, 121.8 / 106.3 MHz,
       score 80,467** (+9.3%); board 374 LC. Proofs pass, all 8 leaks caught (L2 now "C read
       a clock early"). Board, T5's method: limit median 150 MHz (3a 154.5; no significant
       change, p = 0.29): on the board the I/O decode likely limits, not the core
       (`docs/phase4/step3b_limits.csv`).
     - Board I/O registered (2026-12-07, D-007 amendment): the I/O decode's side effects act
       one clock later. Board 383 LC, 114.2 / 108.5 MHz; limit median 150 → **171 MHz**
       (162–183, p < 0.001; `docs/phase4/board_io_limits.csv`). nextpnr's board figure is
       now the UART receiver's counter in every placement. Score unchanged.
     - 3c done (2026-12-07): the ALU's result LUT moves into S3, beside the write-back
       choice: **278 LC, 127.2 / 113.6 MHz, score 82,811** (+2.9%; +2.2% x86_64, +2.8%
       darwin-arm64). Board 387 LC; limit median 175.5 MHz (153-189), not distinguishable
       from 171 (p = 0.73; `docs/phase4/step3c_limits.csv`). Registering the score
       harness's LED write (now 10 seeds' limit) gives 82,301: not adopted.
     - 3d (8 threads, a 5th stage) dropped, and the score keeps nextpnr's clock with the
       chip's beside it (owner, D-015, 2026-12-08).
     - Ablation after 3c (`breakdown.md`, `bench/ablate.py`, `bench/ablate_3c.csv`): ALU
       logic + shift LUTs 44, write-back 24, next PC 23, constant register 19, hold 17;
       each is an ISA function at 1-2 LUTs per bit.
- **After Phase 4 (D-016, 2026-12-09):** the board runs from the PLL at 90 MHz by default
  (407 LC, 117.6 / 109.0 MHz; the RTL default stays 12 MHz for simulation), and programs
  are loaded with icebram in 0.3 s (`make prog D=sloputron P=<program>`). Next: T2 (owner).
- **T2 (D-017, 2026-12-09):** I/O done by threads (`docs/research/t2_soft_io.md`,
  `scripts/t2_softtx.py`). Experiment 1 done: the UART transmitter as a thread (board
  parameter `SOFT_TX`: one flip-flop drives the pin). Board 407 -> 371 LC; every rate from
  115,200 baud to 12 Mbaud (96 MHz) passes, 98.7 M bytes, 0 wrong; every edge within 2 clocks
  of ideal in the ISS. Experiment 2 done (2026-12-10, `scripts/t2_softuart.py`,
  `SOFT_RX`: a load from UART_RX reads the pin): the receiver as a thread too, so the demo
  runs with no UART hardware, 301 LC (receiver 70 + transmitter 36). Banner + echo pass up
  to 4 Mbaud at 90 MHz, 8 Mbaud at 135 MHz (42 rounds, 0 wrong), all four threads busy; it
  costs two threads. Owner (2026-12-10): the hardware UART stays the default; `SOFT_TX` /
  `SOFT_RX` stay parameters. Experiment 3 (2026-12-11, `scripts/t2_spiflash.py`, `SPI_FLASH`:
  the flash's pins as I/O bits, 415 LC): thread 0 reads the board's flash at 522 KB/s
  (ISS 521.8), 5 of 5 runs of 32 KB right. For T3: about 32x too slow to run code from.
  Experiment 4 (2026-12-12, `scripts/t2_i2c.py`, `I2C`: Pmod J2 pins 1-2 as open-drain SCL /
  SDA, 415 LC, 118.5 / 107.5 MHz): thread 0 is an I2C master against an EEPROM and a BME280
  modelled on a Teensy 4.1 (`teensy/i2c_dev`, which also times the wires). 100 and 400 kHz
  within every spec minimum, clock stretching, ACK polling; 21 of 21 board runs right, also
  at about 0.85 MHz (1 MHz mode, beyond the pull-ups' spec).
- **T4 (D-019, 2026-12-10, done):** datapath width (`docs/research/t4_width.md`). The F1
  skeleton cut to 8 bits (`skel/rtl/skel_f1w8.sv`, same ISA and programs) is 264 LC against
  312, same clock (87.3 MHz median), twice the clocks: 0.59x the work per cell. About 216 LC
  do not shrink with width (estimate); 16 bits stays, W = 4 not built.
- **Research (D-010, 2026-11-27):** T1 and T5 taken up (`docs/research/`).
  - **T5 is done** (`t5_timing.md`, `scripts/t5_limits.py`):
    - in 14 of 34 earlier board builds, nextpnr's figure came from the UART receiver's
      counter, not the CPU;
    - 16 placements of one design, each run to its own limit by patching only the PLL
      bits: 127.5–150 MHz, 1.35–1.62× nextpnr's figure;
    - nextpnr ranks placements only weakly (ρ = 0.39); limits repeat within one step.
- **T7 (D-011, `t7_isa_search.md`, `bench/t7/`):** no ISA in the D-011 space makes the four
  kernels faster (superoptimiser). The scored sort kernel can be rotated for 11.3% fewer
  instructions on ISA 1.0 (score about +3%, estimate). Not adopted (owner, 2026-12-02):
  the score compares hardware, and the scored kernels stay fixed.
  - T1 (`t1_theorem.md`, `make formal`): **Theorems 1–3 are proven** on the RTL by
    k-induction:
    - the fixed schedule;
    - no instruction lost or repeated;
    - non-interference for every thread, with the other threads starting from any state.

    All 8 planted leaks are caught, for every thread, and every cover (each instruction
    class, each thread) is reached. **T1 is done** (2026-12-02).

Shortlist (D-001), a 2×2 of thread organisation × operand model. D-005 narrowed it to F1
and F5 (F5 runs F1's ISA on a single thread, D-003). **D-006 chose F1 with 4 threads.**

| | Stack (stacks in BRAM) | Register window / accumulator (RF in BRAM) |
|---|---|---|
| Single thread | **F2** — J1 lineage | **F3** — Leros/TMS9900 lineage |
| Barrel, 4–8 threads | **F4** — J4/Hive lineage | **F1** — Octavo/BRISKI/XMOS lineage |

## Open questions (owner decides; don't assume)
- Settled in D-002: Q1 (barrels are ranked on N copies), Q3 (geometric mean), the benchmark
  variants, and assembly only.
- Settled in D-004: Q4. The UART is not scored for any design: a single-thread core's
  hardware UART cells don't count, and barrels count all N copies. This replaces D-002's
  Q2 rule (N−1 copies).

## Working on the board (local sessions)
- The iCEstick is attached to the owner's machine: a Debian trixie board (aarch64) or a
  MacBook Air M2. Cloud sessions cannot reach it.
- First-time setup: `scripts/setup_debian.sh` (then log out and back in), or
  `scripts/setup_macos.sh`.
- Flash with `make prog D=<design>`. On a Mac, `sudo` if the FTDI device can't be claimed.
- UART (FT2232H channel B): `/dev/ttyUSB1` on Linux, the last `/dev/cu.usbserial-*` on a
  Mac. `make uart-test` picks it; override with `PORT=`.
- results.csv rows record the platform. Cells/BRAMs are identical across platforms; Fmax
  differs slightly (see `docs/process.md`). Comparison tables use linux-x86_64 (CI).
- Keep I/O hardware minimal; a UART may end up as a software thread.
