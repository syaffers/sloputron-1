# Decision records

One short record per architectural choice: context, options, measured numbers behind the
choice, decision, and consequences. New records get the next number.

| ID | Date | Title | Status |
|---|---|---|---|
| D-001 | 2026-11-22 | [Phase 0 shortlist: 2×2 of {single, barrel} × {BRAM stack, BRAM register window}](../phase0/shortlist.md) | closed by D-006 (F1 chosen; Q1, Q2 resolved by D-002) |
| D-002 | 2026-11-23 | [Figure-of-merit rules and benchmark definitions](D-002-benchmarks.md) | accepted (decision 1 superseded by D-004) |
| D-003 | 2026-11-24 | [F5: a single-thread core with F1's instructions, as a control](D-003-f5-control.md) | accepted |
| D-004 | 2026-11-24 | [The UART is left out of the score (barrels: N copies)](D-004-uart-not-scored.md) | accepted; supersedes D-002 decision 1 |
| D-005 | 2026-11-24 | [Shortlist narrowed to F1 and F5; memory rules for N-copy benchmarks](D-005-f1-f5-benchmarks.md) | accepted |
| D-006 | 2026-11-24 | [Commit to F1, the barrel register machine, with 4 threads](D-006-commit-f1.md) | accepted |
| D-007 | 2026-11-24 | [A dedicated hardware UART, memory-mapped beside the barrel](D-007-hardware-uart.md) | accepted; amended 2026-12-07 (I/O side effects one clock later) |
| D-008 | 2026-11-25 | [Instruction set 1.0 for F1: branch on carry, carry shifts, load/store offset](D-008-isa-1.0.md) | accepted (owner may veto) |
| D-009 | 2026-11-27 | [Score the CPU core itself, not its benchmark copy](D-009-score-the-real-core.md) | accepted |
| D-010 | 2026-11-27 | [Take up research threads T1 (timing isolation, proven) and T5 (nextpnr against the chip)](D-010-research-t1-t5.md) | accepted |
| D-011 | 2026-12-02 | [Take up research thread T7: let a search design the ISA](D-011-research-t7-isa-search.md) | accepted (research only; adoption is a separate decision) |
| D-012 | 2026-12-02 | [Phase 4 step 2c: a per-thread skip flag instead of PC+2](D-012-skip-flag.md) | accepted |
| D-013 | 2026-12-03 | [Phase 4 step 2d: a start-up hold of 5.33 µs, measured](D-013-startup-hold.md) | accepted |
| D-014 | 2026-12-03 | [Phase 4 step 3b: the carry flag leaves `pcm` (one flip-flop)](D-014-carry-flip-flops.md) | accepted |
| D-015 | 2026-12-08 | [Phase 4 closes: step 3d dropped, the score keeps nextpnr's clock](D-015-phase4-close.md) | accepted |
| D-016 | 2026-12-09 | [The board runs from the PLL at 90 MHz; programs are loaded with icebram](D-016-board-pll-icebram.md) | accepted |
| D-017 | 2026-12-09 | [Take up research thread T2: I/O done by threads instead of hardware](D-017-research-t2.md) | accepted (research only; adoption is a separate decision) |
| D-018 | 2026-12-09 | [CI does not fail on nextpnr's Fmax; cells stay exact](D-018-ci-fmax-information.md) | accepted |
| D-019 | 2026-12-10 | [Take up research thread T4 at W = 8: an 8-bit datapath](D-019-research-t4.md) | accepted (research; 16 bits stays) |
