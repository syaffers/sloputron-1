# T7 — Let a search design the ISA

**Status (2026-12-02):** first results. Decision: D-011, amended the same day. Research only:
ISA 1.0 stays the scored ISA.

**In short:**
- Within D-011's search space (the 14 operations the Phase 4 ALU computes, plus skip and
  branch conditions), **no candidate ISA can make the four D-002 kernels faster.** Their hot
  loops are already as short as the space allows.
- On the way, the loop-level search found that **the scored sort kernel is not optimal.**
  Rotated so that one branch does two jobs, it runs 11.3% fewer instructions on ISA 1.0 as
  it is. That is worth about +3% on the score (estimate) with no hardware change. **Not
  adopted** (owner, 2026-12-02): see Open.

## What the kernels run
Instructions executed by thread 0 (`bench/kernels.py`, ISA 1.0, the reference
interpreter):

| kernel | instructions | most-run classes |
|---|---:|---|
| crc16 | 10,723 | add-imm 2,561, jump/branch 2,304, shl 2,056, skip 2,048, xor 1,232 |
| sort | 7,604 | jump/branch 2,750, compare 1,895, add-imm 984, load 981, store 919 |
| mul16 | 7,368 | rcr 2,048, add-imm 1,217, jump/branch 1,088, shr 1,024, skip 1,024, add 569 |
| memcpy | 1,552 | add-imm 769, store 257, load 256, jump 256 |

The kernels never run `and` or `or`. That is why D-011 was widened from the ALU alone to the
conditions.

## The superoptimiser (`bench/t7/superopt.py`)
It enumerates every sequence of up to 3 instructions over the whole pool and keeps those
that compute a hot-loop step correctly. The pool:
- the 16 ALU operations (the 14 from D-011 plus shl and shr), in the immediate and register
  forms, with and without a register write;
- `rcl` and `rcr`;
- skips on 12 predicates of rd and C: z, nz, neg, nneg, cc, cs, odd, even, cs&nz, cc|z,
  cs|z and cc&nz.

A skipped instruction takes no clock, so the cost of a sequence is the mean number of
instructions executed. Every candidate is checked on 400 vectors, including edge values,
and the survivors again on 20,000.

| hot-loop step | ISA 1.0 | best in the pool | how it was shown |
|---|---|---|---|
| crc16, one bit: crc = crc << 1, xor poly if the top bit was set | `shl; skip cc; xor`, 2.5 | the same, 2.5 | exhaustive to length 3: 1.74 M sequences, 25 s. The 12 correct ones are variants of 1.0's: `add crc, crc` for `shl`, or `skip cc\|z, poly`, which is equal when poly ≠ 0 |
| mul16, one bit: hi += a if b's low bit is set; (C:hi:lo) >>= 1; b >>= 1 | `shr; skip cc; add; rcr; rcr`, 4.5 | 4.5 | counting: every instruction writes one register; the step needs 4 writes (add to hi, shift hi, shift lo, shift b) plus a skip; no pool operation adds and shifts at once |
| a loop's back-edge | `add n, 1; bcc`, 2 | 2 | no pool instruction both changes a register and jumps |

**So no choice of operations or predicates from the pool shortens these steps.** The only
lever left in the D-011 space would be decode cells from dropping operations the kernels do
not use. The over-fitting guard limits that, and it would be under 1%, below the clock's
placement noise (T5).

## Sort: the loop-level search
Sort's inner loop makes two exit tests per iteration, j ≥ base and key < a[j], each a
compare and a branch: 8 instructions. Two ways to do it in 7 (`bench/t7/sort_loops.py`,
checked against the D-002 check values for 1, 4 and 8 threads):

| variant | ISA | instructions per thread | vs scored |
|---|---|---:|---:|
| scored kernel | 1.0 | 7,604 | 1.000 |
| **merged:** one compare, then one skip on a new predicate cc&nneg (C clear and a counter ≥ 0), in the slot of `odd` | 1.0 with one predicate changed | 6,820 | 0.897 |
| **rotated:** a counter c = base − p counts up to 0; the back-edge `add c, 1; bcc inner` is also the j ≥ base test | 1.0 unchanged | **6,745** | **0.887** |

The new predicate is not needed: rotating the loop does better on the ISA as it is. The
search's real find is a better kernel, not a better instruction.

**Effect on the score (estimate, not measured):**
- The core's sort cycles are 30,418 (`bench/score.csv`), which is 4 × 7,604 + 2. Every
  kernel's cycles are 4 × its instructions + 2.
- With the rotated loop, 4 × 6,745 + 2 = 26,982 cycles: 1.127× sort's merit.
- The geometric mean over the four kernels gives 1.030×, so 61,215 → about 63,100.
- To be measured with `bench/score.py` (RTL simulation) if the kernel is adopted.

## Open
- **Adopt the rotated sort as the scored kernel? No** (owner, 2026-12-02). The score is
  there to compare hardware. A kernel change would lift every design by the same factor,
  tell us nothing new about the CPU, and need every earlier figure re-run to stay
  comparable. The scored kernel stays as it is; the rotated loop is kept in
  `bench/t7/sort_loops.py` as a finding. Revisit only if a future ISA comparison needs the
  best kernel for each candidate.
- **The cell side of the search** (D-011 method steps 1 and 3: table-driven decode, then
  toolchain measurement). With no cycle gain available, it can only find small decode
  savings. Proposed: do not build it unless the owner wants the D-011 method shown end to
  end.
- **A wider space** (D-011 option 2: new hardware, such as a compare-and-branch or an
  operation that adds and shifts) is where cycle gains for these kernels would have to come
  from. mul16's step, for example, is bounded by one register write per instruction.
