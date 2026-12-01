// T1, Theorem 1 (fixed schedule), docs/research/t1_theorem.md section 4.
// Two copies of the core share only the clock and `run`. Everything else is free and
// independent: instructions, loaded data, and every word of every BRAM at t = 0 (the .sby
// script deletes the BRAM initial values). Proven:
//   (a) for t >= 3, rvfi_thread = (t - 3) mod 4, in both copies;
//   (b) valid is the same in both copies at every clock (so it depends on `run` only),
//       and once 1 it stays 1.
`default_nettype none
module t1_schedule #(
    parameter int STARTUP = 1024
) (
    input wire        clk,
    input wire        run,
    input wire [15:0] a_insn, b_insn,
    input wire [15:0] a_drd,  b_drd
);
`include "f1_pair.svh"
    `F1_COPY(a)
    `F1_COPY(b)

    // t mod 4, and whether t >= 3
    logic [1:0] tm = '0, age = '0;
    always_ff @(posedge clk) begin
        tm <= tm + 1'b1;
        if (age != 2'd3) age <= age + 1'b1;
    end
    logic a_valid_q = 1'b0;
    always_ff @(posedge clk) a_valid_q <= a_valid;

    always_comb begin
        // the theorem
        if (age == 2'd3) begin
            T1a_thread_a: assert (a_thread == tm + 2'd1);
            T1a_thread_b: assert (b_thread == tm + 2'd1);
        end
        T1b_same_valid: assert (a_valid == b_valid);
        T1b_monotone:   assert (!a_valid_q || a_valid);
`ifndef NO_HELPERS
        // helper invariants (proven too), so that k-induction closes. Leak runs leave them
        // out, so that a leak must be caught by the theorem's own assertions.
        H_th:     assert (a.th == tm && b.th == tm);
        H_hold:   assert (a.wait_n == b.wait_n && a.go == b.go && a.g0 == b.g0 && a.g1 == b.g1
                          && a.g2 == b.g2 && a.g3 == b.g3);
        H_chain:  assert ((!a.g3 || a.g2) && (!a.g2 || a.g1) && (!a.g1 || a.g0) && (!a.g0 || a.go));
        if (age >= 2'd1) H_th1: assert (a.th1 == tm - 2'd1 && b.th1 == tm - 2'd1);
        if (age >= 2'd2) H_th2: assert (a.th2 == tm - 2'd2 && b.th2 == tm - 2'd2);
        if (age >= 2'd3) H_th3: assert (a.th3 == tm - 2'd3 && b.th3 == tm - 2'd3);
`endif
        // cover (vacuity): retirement starts, and does so while the copies see different inputs
        C_valid:     cover (a_valid);
        C_differ:    cover (a_valid && a_insn != b_insn && a_drd != b_drd);
    end
endmodule
