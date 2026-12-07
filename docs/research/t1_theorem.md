# T1 — The timing-isolation theorem

**Status (2026-12-02): done.** Statement reviewed by the owner. **Theorems 1, 2 and 3 are
proven** on the RTL by k-induction, for every thread. All 8 planted leaks are caught, and
Theorem 3's leaks are caught for every thread. Every cover check in section 6 is reached,
including each instruction class for each thread (section 7). The corollaries in section 5
are hand proofs. Decision: D-010. Rules from D-010:
- the theorem is fixed before any proof runs;
- the proofs are unbounded (k-induction);
- planted leaks must make them fail;
- cover checks guard against vacuous proofs.

**Design under study:** `rtl/core/f1_core.sv` at commit b239075. Parameters: N = 4 threads,
DA = 12 data-address bits, ISA 1.0.

## 1. What we want to say, in plain words

1. **Fixed schedule.** Once the start-up hold is over, the core finishes exactly one
   instruction every clock. The threads take turns 0, 1, 2, 3, 0, … whatever the programs
   do. So each thread finishes exactly one instruction every 4 clocks.
2. **Nothing is lost or repeated.** Each thread's first instruction is at address 0. Each
   later one is at the address its previous instruction said to go to next.
3. **No thread can see another, except through memory and I/O.** Take two runs of the core.
   Suppose thread 0 sees the same instructions and the same loaded data in both. Then
   thread 0 does exactly the same things at exactly the same clocks in both runs, however
   different the other three threads are. "The same things" covers every result, register
   write, address and jump. "The same clocks" is what rules out timing leaks.

Sentence 3 is *non-interference*. The two places where threads may legitimately affect each
other, shared memory and the I/O devices, are stated as premises, not hidden. Section 5
shows what follows for the real board, where those two places exist.

## 2. The model

The core is a synchronous circuit, so it is a machine that takes one step per clock:

| symbol | meaning |
|---|---|
| t ∈ ℕ | clock number. t = 0 is the first clock after configuration |
| σ_t ∈ Σ | the full state at clock t: every flip-flop and every BRAM word in `f1_core` |
| σ_init | the configured state: every BRAM and register at its `initial` value (PC = 0, C = 0, r15 = thread number, the rest 0) |
| ι_t = (run_t, insn_t, drd_t) | the inputs at clock t |
| σ_{t+1} = δ(σ_t, ι_t) | the step function, i.e. the RTL |
| R_t = λ(σ_t, ι_t) | the outputs at clock t: the retirement record (below) and the memory port |
| ρ = (ι_0, ι_1, …) | a *run*: an infinite input sequence. With σ_0 = σ_init, it fixes everything |

**The retirement record R_t** is the `rvfi_*` port: valid_t, thread_t, pc_t, insn_t,
pc_next_t, c_t, rd_we_t, rd_t, rd_wdata_t, mem_re_t, mem_we_t, mem_addr_t, mem_rdata_t and
mem_wdata_t. When valid_t = 1, it describes the instruction that finished at clock t.

**The memory port M_t** is what the core sends out: iaddr_t, daddr_t, dre_t, dwe_t, dwa_t,
dwd_t.

**Which thread owns which clock.** The thread counter `th` starts at 0 and counts every
clock, with nothing able to stop it. So at clock t the four stages hold these threads:

| stage | what happens there | thread at clock t | thread j is there when |
|---|---|---|---|
| S0 | its PC goes out on `iaddr` | t mod 4 | t ≡ j |
| S1 | its instruction arrives on `insn` | (t − 1) mod 4 | t ≡ j + 1 |
| S2 | ALU, next PC, the data address goes out | (t − 2) mod 4 | t ≡ j + 2 |
| S3 | it finishes; loaded data arrives on `drd`; register write | (t − 3) mod 4 | t ≡ j + 3 |

(All congruences are mod 4.) This table is a claim about the RTL, and it holds from t = 3
on. Theorem 1 below proves it. During clocks 0–2 the pipeline still holds its power-up
contents. Their thread tags are 0, not the table's (section 7, change 4).
The later theorems use it to say "the clocks that belong to thread j" without naming any
internal signal.

## 3. Premises (what the theorems assume)

Everything the theorems rely on is listed here. If any of these is false, the theorems say
nothing.

- **A1 — Synchronous semantics.** The chip behaves as the RTL says, clock by clock. On the
  board this holds only while every path meets timing. Above that clock, delays can depend on
  data and the theorems do not apply. This is where T5 meets T1.
- **A2 — The primitives.** `SB_LUT4` and `SB_CARRY` behave as Yosys's simulation models
  (`cells_sim.v`) say. The proofs use those models, not our Verilator ones, which are a
  copy.
- **A3 — Configured flip-flops.** At t = 0 every flip-flop outside the BRAMs holds its
  configured value. That is its `initial` value, or 0 where none is given: iCE40
  configuration sets every flip-flop.
  - Theorems 1 and 3 assume nothing about the BRAM contents at t = 0. Theorem 3 assumes only
    that thread j's own words are the same in both runs.
  - Only Theorem 2(b) also needs the BRAMs at their configured values (σ_init).
  - On the board, BRAMs read wrong for a short time after configuration (Phase 3). So
    Theorems 1 and 3 hold through that glitch as well, while 2(b) relies on the start-up
    hold.
- **A4 — Same run signal.** In two-run statements, run_t is the same in both runs. It comes
  from the PLL lock and is not under any thread's control.
- **A5 — Logic only.** The theorems are about the logical behaviour of the RTL. Power
  draw, electromagnetic emissions and temperature are outside the model.

## 4. The theorems

**Theorem 1 (fixed schedule).** For every run ρ:

  (a) for all t ≥ 3: thread_t = (t − 3) mod 4;

  (b) valid_t depends only on run_0 … run_t, and once it is 1 it stays 1:
  valid_t = 1 ⇒ valid_{t+1} = 1.

In words, the order of the threads and the clock at which the core starts retiring do not
depend on any program, instruction or data.

**Theorem 2 (no instruction lost or repeated).** For every run ρ and every t ≥ 4:

  (a) if valid_t = 1 and valid_{t−4} = 1, then pc_t = pc_next_{t−4};

  (b) if valid_t = 1 and valid_{t−4} = 0, then pc_t = 0.

With Theorem 1, the first retired instruction of each thread is at address 0. After that,
each thread finishes the instruction its previous one pointed to, exactly 4 clocks later.

**Theorem 3 (non-interference, for each thread j ∈ {0, 1, 2, 3}).** Take two runs, A and B.
Thread j's *own words* are pcm[j], rfa[16j … 16j+15] and rfb[16j … 16j+15]. The start
states must satisfy:

- (P0) every flip-flop is at its configured value (A3), in both runs. Thread j's own words
  are equal in A and B, with any values. **Every other BRAM word has any value,
  independently in A and B.** That is, the other threads start with different registers, PCs
  and carry flags. Even rfa and rfb need not agree with each other.

For every T ∈ ℕ, if the following hold for all t < T:

- (P1) run^A_t = run^B_t;
- (P2) insn^A_t = insn^B_t whenever t ≡ j + 1;
- (P3) drd^A_t = drd^B_t whenever t ≡ j + 3,

then:

- (C1) for all 3 ≤ t < T with t ≡ j + 3: R^A_t = R^B_t, every field of the record;
- (C2) for all t ≤ T: iaddr^A_t = iaddr^B_t whenever t ≡ j; and for all 3 ≤ t ≤ T: daddr,
  dre, dwe, dwa and dwd are equal in A and B whenever t ≡ j + 2.

C1 stops one clock earlier than C2 because the record at clock t passes that clock's input
`drd_t` straight through (mem_rdata, and rd_wdata for a load). The memory-port outputs in C2
come from flip-flops only, so they are fixed by inputs before t.

Notes on the form:
- **Nothing is assumed about the other threads.** Their start state, their instructions and
  their loaded data may differ between A and B in any way, at every clock. They may run
  different programs, or random words, from any state. This makes the theorem stronger
  than "for any program". The owner chose this strong form on 2026-12-01.
- **The "if the premises hold up to T, then the conclusions hold up to T" form is
  deliberate.** In section 5, thread j's instructions come from a ROM addressed by thread j's
  own PC. P2 then depends on C2 at an earlier clock. A theorem that assumed P2 for all time
  up front would make that step circular. In the prefix form it is a plain induction on T.
- **C1 says when, as well as what.** By Theorem 1, valid_t and thread_t do not depend on the
  run. So "equal records at every clock" means thread j finishes the same instructions at
  the same clocks in A and B. That is what timing isolation means here.

## 5. What this means on the board

The board connects `insn` to a ROM and `drd` to RAM or I/O (`rtl/board/sloputron.sv`). Two
corollaries carry Theorem 3 over to it. They are proved by hand from Theorem 3, and this is
where a proof checker (section 6) earns its place.

**Corollary 3.1 (shared program ROM).** Suppose both runs use the same ROM contents P, and
insn_{t+1} = P[iaddr_t] at every clock. Then P2 holds for all t, by induction on T:
- insn at clock t + 1 ≡ j + 1 is P[iaddr_t] with t ≡ j;
- iaddr_t is equal in A and B by C2, applied with T = t. That needs P2 only at clocks
  before t, which the induction has already established.

So thread j behaves identically whatever the other threads' state is: their registers,
PCs and data, and which part of P they run.

**Corollary 3.2 (memory partition).** Suppose:
- the data RAM is a plain memory: a load returns the last value stored at that address, or
  the configured value;
- there is a set of addresses D_j such that thread j loads only from D_j, and no other thread
  ever stores into D_j.

Then P3 holds. By C2, thread j's load addresses and its own stores are equal in A and B, and
no one else changes those words. Two facts about the core make this hold without extra
conditions:
- only one thread is in S2 at any clock, so loads and stores from different threads never
  happen on the same clock;
- the address goes out at S2 and the data comes back at S3 of the same thread.

**The intended channels** are where 3.2's conditions fail on the board. Each is a real way
for threads to communicate, and the theorem names it instead of hiding it:
- **Shared RAM**, when a thread loads from an address another thread stores to. That is
  communication by design.
- **UART_STATUS (0xFFD)** returns the transmitter's busy bit. Any thread's write to
  UART_TX sets it.
- **UART_TX (0xFFC)**: a write is dropped while the transmitter is busy. So whether thread
  j's byte goes out depends on other threads.
- **UART_RX (0xFFE)**: a read clears the "byte waiting" flag for every thread.
- **LED (0xFFF)** is write-only and returns nothing. It is not a channel *into* a thread.

## 6. How it will be checked, and the role of Lean

| part | tool | why that tool |
|---|---|---|
| Theorems 1–3 | **SymbiYosys** (`sby`, in the pinned toolchain), k-induction with an SMT solver | it reads the actual RTL. The proof is about the same Verilog that becomes the bitstream, not a hand-written copy of it |
| Theorem 3's two runs | a wrapper with two copies of `f1_core` (*self-composition*); the premises become `assume`, the conclusions `assert` | the standard way to state "two runs" to a model checker |
| Corollaries 3.1, 3.2 and the prefix-form induction | by hand first; **Lean 4** if the owner wants it machine-checked | these are short mathematical arguments about traces, which an SMT model checker does not express well |
| the post-synthesis netlist | the same `sby` checks on Yosys's synthesised netlist (later) | closes part of the gap between the RTL and what is placed |

**Lean cannot read Verilog.** Proving the theorems themselves in Lean would mean writing the
CPU a second time, in Lean, and the proof would then be about that copy. Hence the split:
- SymbiYosys proves the facts about the circuit;
- Lean, optionally, checks the reasoning that turns those facts into the board-level
  statements.

The split also makes clear what each part trusts. The circuit part trusts Yosys and the SMT
solver. The corollaries trust Lean's kernel.

**Planted leaks.** Each must make at least one theorem fail. Otherwise the checks are too
weak:

| leak | built as | must break |
|---|---|---|
| L1 | the skip flag K of step 2c (D-012), done wrongly: one flip-flop shared by all threads, not a bit beside each PC in `pcm` | Theorem 3 |
| L2 | the carry flag in one flip-flop instead of beside each PC in `pcm`. **Rewritten in step 3b** (D-014), when one flip-flop became the design: S0 reads C a clock early, from S3, which is another thread's | Theorem 3 |
| L3 | register-file aliasing: thread j+1's writes to r15 land in thread j's r15 (j is the thread Theorem 3 watches) | Theorem 3 |
| L4 | a data-dependent stall: `th` waits one clock after any load from I/O | Theorems 1 and 3 |
| L7 | data-dependent retirement: an instruction is dropped (g0 cleared) when a load is in S2 | Theorem 1(b) |
| L5 | a forwarding "optimisation": S1 takes a register value from S3's write when the register numbers match, ignoring the thread | Theorem 3 |
| L6 | the next PC skips one instruction when another thread stored on the clock before | Theorem 2 |
| L8 | the PC memory is written during the start-up hold (the write is not gated by g2) | Theorem 2(b) |

**Cover checks** (each must be *reachable*, or the proof is vacuous):
- thread j retires each instruction format at least once: ALU immediate, ALU register,
  load, store, ldhi, skip taken, skip not taken, jal, jmp, bcc and bcs;
- in Theorem 3, the other threads' registers differ between A and B at some clock;
- valid_t = 1 is reached.

**What is not covered:**
- the physical channels in A5;
- running above the clock where timing is met (A1);
- the board's I/O devices themselves, beyond naming them above;
- whether the synthesis and place-and-route tools are correct.

## 7. Results

Run with `make formal` (`formal/run.py`). OSS CAD Suite 2026-11-01: Yosys 0.70+286 with the
slang front end, SymbiYosys, the yices SMT solver. linux-aarch64.

**Re-run on the step 2c core (D-012, 2026-12-02):** every proof passes, every cover is
reached and every planted leak is caught, with the leak patches rewritten for the new RTL.
The tables below are the first run; only L1's row changed (noted there).

**How the checks are run:**
- the core is `rtl/core/f1_core.sv`, unmodified;
- `SB_LUT4` and `SB_CARRY` are copied verbatim from Yosys's `cells_sim.v` by
  `formal/gen_prims.py` (A2);
- the script deletes every BRAM initial value, so all BRAM words start free;
- each proof is a k-induction of depth 8, run with STARTUP = 16 and again with 1024, the
  board's value. Both pass, at about the same time.

**Proofs and covers:**

| theorem | what | result | time (STARTUP 16 / 1024) |
|---|---|---|---|
| 1 | fixed schedule | **proven** | 1.4 / 1.4 s |
| 2 | no instruction lost or repeated | **proven** | 3.4 / 3.3 s |
| 3, j = 0 | non-interference | **proven** | 14.2 / 16.5 s |
| 3, j = 1 | non-interference | **proven** | 14.2 / 15.5 s |
| 3, j = 2 | non-interference | **proven** | 18.7 / 20.5 s |
| 3, j = 3 | non-interference | **proven** | 18.7 / 14.2 s |
| 1 | covers: retirement starts; A and B see different inputs | reached at clock 20 | 2.3 s |
| 2 | covers: a thread's first instruction; a jump; a taken skip | reached at clocks 20, 24, 24 | 19 s |
| 3, each j | covers: thread j retires while another thread's PC word *and* another thread's register differ between A and B | reached at clocks 20–23 | |
| 3, each j | covers, one per instruction class, each *also* with the other threads' state differing as above: ALU immediate, ALU register, load, store, ldhi, skip taken, skip not taken, jal, jmp, bcs, bcc | **all 11 reached** for every j, at clocks 20–23 | 281–347 s per j (with the two above) |
| 3 | C2 outputs (iaddr, daddr, dre, dwe, dwa, dwd) have no combinational path from insn, drd or run; control: the check does find drd's path to rd_wdata and mem_rdata | **pass** | — |

**Planted leaks:** a bounded check from t = 0 to clock 28, with the helper invariants off.
Theorem 3's leaks are run against each of the four threads (24 runs in all, 76–187 s each):

| leak | theorem | result |
|---|---|---|
| L1 shared skip flag (step 2c done wrongly) | 3, j = 0 / 1 / 2 / 3 | **caught** for every j: `C1_record` fails at clock 23 / 24 / 25 / 26. Re-run on the step 2c core (2026-12-02), where L1 shares the real K: `C2_iaddr` at clock 20 / 21 / 22 / 23 |
| L2 one shared carry flip-flop | 3, every j | **caught:** `C1_record`, clocks 23–26. Step 3b version (C read a clock early): caught, `C1_record`, clocks 5–8, in the start-up hold's invalid records; leaking only after the hold, caught at clocks 20–23 |
| L3 thread j+1's r15 writes alias thread j's | 3, every j | **caught:** `C2_data`, clocks 22–25 |
| L4 data-dependent stall | 1 | **caught:** `T1a_thread_b`, clock 23 |
| L4 the same | 3, every j | **caught:** `C2_data` (j = 0) or `C2_iaddr` (j = 1–3), clocks 21–23 |
| L5 forwarding that ignores the thread | 3, every j | **caught:** `C2_data`, clocks 21–24 |
| L6 another thread's store bumps the next PC | 2 | **caught:** `T2a_next`, clock 25 |
| L7 an instruction dropped on a load | 1 | **caught:** `T1b_same_valid`, clock 23 |
| L8 PC written during the hold | 2 | **caught:** `T2b_first`, clock 20 |

**Step 3b (D-014, 2026-12-07): C left `pcm`.** It was first built as 4 flip-flops, one per
thread, with L2 rewritten as "S3 writes every thread's bit". That L2 was **not caught**, on
any thread, and it was not a leak: every instruction passes C on, so a thread's C reaches
the flip-flop in its S3 and goes back to the same thread's S0 one clock later, with no
other thread in between. The design now has that one flip-flop (`cfx`). For Theorem 3:
- C is no longer a BRAM word, so it is not among thread j's own words. Like every
  flip-flop it starts at its configured value, 0, in both runs. The other threads' C
  differs as soon as they run an instruction that sets it, and the vacuity cover requires
  it: `cfx` must differ between A and B on thread j + 3's S0 clock.
- A helper invariant, proven like the others: on thread j's S0 clock, `cfx` is equal in A
  and B.
- Theorems 1–3 are proven again, every cover reached, all 8 leaks caught (`alu.md`,
  "Step 3b").

**Theorem 1 is proven in a stronger form than stated.** Two copies of the core share only
the clock and `run`. Everything else is free in each copy: every instruction, every loaded
word, every BRAM word at t = 0, and the pipeline flip-flops that have no initial value. The
assertions:
- thread_t = (t − 3) mod 4 in both copies;
- valid is equal in the two copies at every clock, which is "depends only on `run`";
- valid never falls back to 0.

**Theorem 2 is also stronger than stated.** Only the PC memory starts at its configured
value. That is all of A3 that part (b) needs, and it is the one `assume` in the proof. The
register files and every input are free.

**Theorem 3: how the start state is set up, and checked.**
- The proof script deletes every BRAM initial value. Then:
  - thread j's 33 own words (pcm[j], 16 in rfa, 16 in rfb) are *assumed* equal in A and B
    at t = 0;
  - all the other words are free in each copy.
- Flip-flops without an `initial` value get the iCE40's configured 0 (`setundef -zero
  -init`). A script reads back the final model to check this:
  - all 559 flip-flop bits have a start value;
  - all six memories (three per copy) have none, so they start free.
- The same step would also replace any "don't care" constants in the logic. The core has
  none: the only undefined bits are the memories' unused read-clock fields.
- The covers show that the two copies really do differ. At the clock where thread j
  retires, another thread's PC word and another thread's register both differ between A
  and B.

**Helper invariants.** k-induction needs some facts that hold at every clock to close the
proof. These *helper invariants* are asserted and proven as well, so they add nothing
unproven:
- **Theorem 1:** the thread counter equals t mod 4; the hold flags are the same in both
  copies.
- **Theorem 2:** the hold flags only turn on in order; a thread's PC word is still 0 until
  it is first written.
- **Theorem 3:** thread j's 33 own words stay equal in A and B; the thread counter and the
  hold flags are as in Theorem 1. Nothing more was needed: the pipeline registers hold a
  thread for at most 4 clocks, and the induction depth of 8 covers that.

**Leaks.**
- A leak must give a real counterexample: a trace from t = 0, not just a failed induction
  step. Leak runs therefore use a bounded check that reaches past the start-up hold.
- Leak runs also switch the helper invariants off. The failure must then come from the
  theorem's own assertions.
- At first, L4 was caught only by a helper. The helpers were then separated out.

**A note on how fast it is.** The proof takes 1.4 s, and that is expected. Before solving,
Yosys removes every part of the circuit that cannot affect the assertions. Here it removed
all three BRAMs, the decoder and the ALU. That is the solver confirming, not just us claiming,
that the schedule logic reads no instruction, register or data.

**Changes to the statement since it was written** (the rule is to fix it before proving,
so every change is recorded):
1. C1 was narrowed from t ≤ T to t < T, before any proof ran, because the record at
   clock t passes through drd_t.
2. The owner strengthened Theorem 3 (P0): the other threads start from arbitrary,
   different states. A3 changed to match. This was also done before any proof of Theorem 3.
3. Leak L7 was added, so that Theorem 1(b) has a leak of its own. L8 was added for
   Theorem 2(b).
4. **Found by the proof.** C1 and C2's data-port part now hold from t ≥ 3. The first
   full run failed for thread 3 at clock 1:
   - the pipeline's later stages power up with thread tag 0, but the stage table assigns
     clock 1's S2 slot to thread 3;
   - that leftover slot read thread 0's registers and put the result on the data-address
     port, which differs between A and B;
   - nothing was read or written, and no register changed, because the start-up hold was
     on (g2 = 0). So no thread could observe it. It is a gap in the statement, not a leak.
   - Theorem 1 already claims the schedule only from t = 3, so the two now agree.
5. C2's instruction-address part still holds from t = 0, and is proven so. Corollary 3.1
   needs it at clocks 0–2, before the shift in change 4 begins.

6. **Closing the open items (2026-12-02).**
   - The per-class covers were added. Each one asks for thread j to retire an instruction
     of that class at a clock where another thread's PC word and register differ between
     A and B. Since C1 makes A's record equal to B's there, each class is retired in both
     copies. All 11 are reached for every j.
   - L3 as first built could only hurt thread 0. It now aims at the thread the theorem
     watches: thread j+1's writes to r15 land in thread j's r15. Run against thread 1, the
     old L3 would not be a leak *into* thread 1 at all: thread 1 would only lose its own
     writes, which depends on nothing but thread 1. The other leaks are symmetric in the
     threads and are unchanged.
   - Every Theorem 3 leak is now run against all four threads. All 20 of those runs fail,
     as they must.

**Open:** none. Lean and the post-synthesis netlist check (section 6) remain optional
follow-ups, not part of T1 as accepted in D-010.

**Owner decisions, 2026-12-01:** the strong form of Theorem 3; SymbiYosys only, with no Lean
for now. The corollaries stay as hand proofs.
