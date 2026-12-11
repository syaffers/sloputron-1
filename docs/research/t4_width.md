# T4 — Datapath width: does an 8-bit F1 do more work per cell?

**Status:** done for W = 8 (D-019, 2026-12-10). **No:** the 8-bit F1 is 15% smaller but
does 41% less work per cell. 16 bits stays. W = 4 and W = 1 are not worth building (below).
All figures: OSS CAD Suite 2026-11-01 (Yosys 0.70+286, nextpnr-ice40 0.11.1-85-ga2c64799),
linux-aarch64, 16 seeds.

## The question
"16-bit" means the CPU works on 16 bits per clock. A narrower CPU works on a number in
slices: an 8-bit one adds two 16-bit numbers in two clocks, low byte then high byte, with
the carry kept in a flip-flop between them. Its adder, multiplexers and operand registers
are half as wide, so it should need fewer cells; but every instruction takes twice the
clocks. Which wins on work per cell? SERV (1 bit, 336 cells, Phase 0) and F1 (16 bits) are
two points on that curve, both measured on this chip but never with the same instruction
set.

## The experiment
`skel/rtl/skel_f1w8.sv` is the Phase 2 F1 skeleton (`skel_f1.sv`) cut to 8 bits. It runs
**the same instruction set and the same programs** in the same harness, so the width is
the only difference.

- **Registers** are bytes in BRAM, at {thread, register, half}. The same 2 BRAMs.
- **A thread's turn is two clocks**, one per byte. With 4 threads, each thread finishes one
  instruction every 8 clocks (16-bit: every 4), and the core one every 2 clocks.
- **One link flip-flop** carries the add/sub carry or the bit shifted out from the first
  byte to the second. Shift-right goes high byte first, so its bit moves down; everything
  else goes low byte first.
- **A skip tests the whole word:** "zero" is kept over both bytes in one flip-flop;
  "negative" is bit 7 of the high byte.
- **What stays 16 or 11 bits wide:** the instruction (fetched once per turn), the program
  counter and its +1, the jump target. `jal` keeps rs's low byte from the first clock (8
  flip-flops) to build the 11-bit target.
- **Loads and stores** read rs's low byte in both clocks (the address is 8 bits); the data
  RAM is 512 × 8, still one BRAM.

**Checked** by `make sim-skel_f1w8`: CRC-16 of "123456789" and Phase 2's hazard program
(random back-to-back dependencies, load-use pairs, skips, every ALU operation), on 4 and 8
threads. Both pass, in exactly twice the clocks of the 16-bit skeleton. Three planted bugs
(link flip-flop ignored, zero tested on the high byte only, shift-right in the wrong byte
order) each fail it.

## Results (16 seeds)
crc/s = threads × Fmax median ÷ clocks to the last thread's result (CRC of 9 bytes, the
skeleton test program). Work per cell = crc/s ÷ cells.

| Skeleton | Threads | Cells | BRAMs | Fmax median / worst (MHz) | Clocks | crc/s | Work per cell | vs 16-bit |
|---|---:|---:|---:|---|---:|---:|---:|---:|
| F1 16-bit (Phase 2) | 4 | 312 | 12 | 87.3 / 81.2 | 2,202 | 158,547 | 508.2 | 1.00 |
| **F1 8-bit** | 4 | **264** | 12 | 87.3 / 78.5 | 4,402 | 79,355 | 300.6 | **0.59** |
| F1 16-bit (Phase 2) | 8 | 320 | 12 | 87.7 / 79.9 | 4,402 | 159,364 | 498.0 | 0.98 |
| F1 8-bit | 8 | 268 | 12 | 88.0 / 81.5 | 8,802 | 79,955 | 298.3 | 0.59 |

The 16-bit rows are re-measured on this branch and are identical to `skel/skel.csv`'s
Phase 2 rows. Data: `skel/skel.csv` (rows `f1w8_n4`, `f1w8_n8`).

**Where the 48 cells went** (Yosys netlist, 4 threads): 63 fewer LUTs and 7 fewer carry
elements (the ALU, the operand multiplexer, the write-back choice, the zero test, each now
8 bits), but 7 more flip-flops: 15 new ones (the turn's clock bit and its pipeline copies,
the link, the zero flag, jal's 8-bit latch) less 8 in the narrower result register. The
operand registers are the BRAMs' own outputs, so their halving saves nothing.

**Why the clock did not rise.** A shorter adder should be faster, but the adder was not
the slowest path. In 13 of 16 placements the slowest path runs from a register read through
the skip test and the PC's +1 into the PC memory, which is the same width in both. (Phase 4
met the same path in the real core; step 2c shortened it.)

## What it means
To match the 16-bit skeleton's work per cell at the same clock, the 8-bit one would need
half its cells: **156 or fewer**. It has 264. A simple model from the two measured points
(cells = F + k × W) gives about 6 cells per datapath bit and **F ≈ 216 cells that do not
shrink with width** (estimate): the instruction decode, the program counter, the thread
counter, the pipeline's control. No width can win against that.

- **W = 4** (estimate): about 240 cells at 4 times the clocks, about 0.33× the work per cell.
  It would also need an 8-flip-flop latch for the load/store address. Not built.
- **W = 1** (SERV's point, estimate): about 16 times the clocks for about 220 cells.
- **More threads do not help a narrow core.** Threads fill clocks a thread would spend
  waiting; they do not add ALU capacity. The 8-bit core finishes at most one instruction
  every 2 clocks whatever the thread count, and 8 threads cost 4 more cells for the same
  crc/s. It needs at least 3 threads (4 with the power-of-two counter), like the 16-bit one.

The real core is a harder case for a narrow datapath than the skeleton: Phase 4 already
cut its per-bit logic to 1–2 LUTs per bit (`docs/phase4/breakdown.md`), so an 8-bit
`f1_core` would save fewer than 48 cells and lose the same factor of 2. It is not worth
building.

**Where width could matter.** The answer would change only for a different goal: if the
CPU had to be as small as possible beside something larger (cells, not work per cell), the
8-bit F1 is 48 cells smaller. That is not this project's figure of merit (D-002).

## How to run it
```
make sim-skel_f1w8                                   # crc + hazards, 4 and 8 threads
skel/run.py f1w8 f1_n4 f1_n8                         # 16-seed sweep -> skel/skel.csv
```
