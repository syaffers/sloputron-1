# Phase 4 step 2d — How long a start-up hold the block RAMs need

**Measured 2026-12-03** on the iCEstick, linux-aarch64, OSS CAD Suite 2026-11-01 (Yosys
0.70+286, nextpnr-ice40 0.11.1-85-ga2c64799). Decision: D-013.

## Result
- **The RAMs read wrong for between 1.33 and 2.67 µs after configuration.** With a hold
  of 16 clocks at 12 MHz every restart failed; with 32 clocks every restart passed.
- The hold is now **64 clocks at 12 MHz (5.33 µs)**, and at least 5.33 µs at any clock.
  It was 1,024 clocks (85 µs).
- Core: 276 → **271 cells**, 105.4 / 101.4 MHz (16 seeds), score 69,356 → **70,375**
  (+1.5%). Board design: 375 → 370 cells.

## Background
Phase 3 found that iCE40 block RAMs read back wrong for a short time after configuration:
every thread read r15 (its thread number, an initial value in the register-file RAM) as
0, so all four threads ran thread 0's code (`docs/phase3/board.md`). The fix was a hold:
`f1_core` commits nothing for its first `STARTUP` clocks, 1,024 at 12 MHz. Its counter
costs about 1–1.5 cells per bit (`bench/run.py --startup`, 4 seeds, a trial):

| hold (clocks) | 2 | 16 | 64 | 256 | 1,024 |
|---|---:|---:|---:|---:|---:|
| core cells | 264 | 268 | 271 | 274 | 276 |

## Method
- **The probe,** `programs/startup.s`. Every thread's first instruction reads r15, and the
  thread stores '0' + r15 at RAM 0x030 + r15. About 44 ms later, the thread that reads
  r15 = 0 prints the four slots. Correct: `0123\r\n`. A slot nobody wrote prints as a
  0x00 byte. A wrong program-ROM read would also show, as a missed or misplaced store.
- **The restarts,** `scripts/hold_test.py`. For each hold it builds the board design
  (seed 1) and flashes it. Then it restarts the FPGA with `iceprog -t`, which holds the FPGA
  in reset while it reads the flash ID and then lets it configure itself from flash. That
  is the same path as after flashing, where Phase 3 saw the fault. Each restart takes
  about 0.7 s.

## Results (`hold_tests.csv`)

| clock | hold | time | restarts | correct | what the failures printed |
|---|---:|---:|---:|---:|---|
| 12 MHz | 2 | 0.17 µs | 100 | 0 | `0\0\0\0` ×73 (every thread read r15 = 0), nothing ×26, `01\0\0` ×1 |
| 12 MHz | 4 | 0.33 µs | 100 | 0 | `0\0\0\0` ×77, nothing ×23 |
| 12 MHz | 8 | 0.67 µs | 100 | 0 | `0\0\0\0` ×73, nothing ×27 |
| 12 MHz | 16 | 1.33 µs | 100 | 0 | `0\0\0\0` ×74, nothing ×26 |
| 12 MHz | **32** | 2.67 µs | 400 | **400** | — |
| 12 MHz | **64** | 5.33 µs | 400 | **400** | — |
| 12 MHz | 128–1,024 | 10.7–85 µs | 100 each | all | — |
| 132 MHz (PLL) | 2 | 0.02 µs | 100 | 100 | — |
| 132 MHz (PLL) | 16 | 0.12 µs | 100 | 100 | — |

- The edge is sharp and repeatable: no hold of 16 clocks or less ever worked, and no hold
  of 32 or more ever failed.
- "Nothing printed" (about a quarter of the failures) means the thread that later reads
  r15 = 0 never reached the print. So more than r15 goes wrong early, probably the program
  ROM or the PC memory as well. The hold covers all of them.
- **With the PLL** the core waits for the PLL to lock before it starts counting, and that
  wait alone already covers the RAMs. D-013 still keeps 5.33 µs at every clock, because
  the lock time was not measured and depends on the PLL settings.

## The new hold
`rtl/board/sloputron.sv`: `STARTUP = 1 << $clog2((CLK_HZ + 187_499) / 187_500)`, the
smallest power of 2 lasting at least 5.33 µs. That is 2× the shortest hold that passed and
4× the longest that failed. 64 clocks at 12 MHz, 1,024 at 132 MHz.

**Checks:**
- `make sim lint` pass; lockstep against the C ISS, 0 mismatches;
- T1's proofs pass with a 64-clock hold (as with 16 and 1,024);
- on the board, the default build (demo, 64 clocks): echo 4,096 bytes with 0 bad chunks,
  and the banner correct after 5 restarts.

**Caveats:** one board, room temperature, restarts through the configuration reset rather
than by removing power. If a board needs more than 2× the measured time, the symptom is
Phase 3's: threads start with the wrong thread number. `scripts/hold_test.py` checks a
board in a few minutes.
