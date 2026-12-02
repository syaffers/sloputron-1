// T1, Theorem 2 (no instruction lost or repeated), docs/research/t1_theorem.md section 4.
// One copy of the core. Instructions and loaded data are free at every clock, and the
// register files start free. Only the PC memory starts at its configured value (all zero,
// premise A3), which part (b) needs. Proven, for t >= 4:
//   (a) valid_t and valid_{t-4}      =>  pc_t = pc_next_{t-4}
//   (b) valid_t and not valid_{t-4}  =>  pc_t = 0
`default_nettype none
module t2_continuity #(
    parameter int STARTUP = 1024
) (
    input wire        clk,
    input wire        run,
    input wire [15:0] a_insn,
    input wire [15:0] a_drd
);
`include "f1_pair.svh"
    `F1_COPY(a)

    // the last 4 retirement records' valid and pc_next; h[3] is clock t-4
    logic        hv [4];
    logic [10:0] hp [4];
    logic [2:0]  age = '0;                          // min(t, 4)
    logic        init = 1'b1;
    always_ff @(posedge clk) begin
        init  <= 1'b0;
        if (age != 3'd4) age <= age + 1'b1;
        hv[0] <= a_valid;  hp[0] <= a_pc_next;
        for (int k = 1; k < 4; k++) begin hv[k] <= hv[k - 1]; hp[k] <= hp[k - 1]; end
    end

    // per thread: has its PC word been written yet (only a valid instruction in S2 writes it)
    logic [3:0] w = '0;
    always_ff @(posedge clk) if (a.g2) w[a.th2] <= 1'b1;

    // premise A3 for the PC memory only
    for (genvar k = 0; k < 4; k++) begin : g_pcm
        always_comb if (init) A3_pcm: assume (a.pcm[k] == '0);
`ifndef NO_HELPERS
        always_comb H_unwritten: assert (w[k] || a.pcm[k] == '0);
`endif
    end

    always_comb begin
        if (age == 3'd4) begin
            T2a_next:  assert (!(a_valid && hv[3]) || a_pc == hp[3]);
            T2b_first: assert (!(a_valid && !hv[3]) || a_pc == '0);
        end
`ifndef NO_HELPERS
        // helper invariants (proven too)
        H_chain: assert ((!a.g3 || a.g2) && (!a.g2 || a.g1) && (!a.g1 || a.g0) && (!a.g0 || a.go));
        H_written: assert (w == '0 || a.g2);
`endif
        // cover (vacuity): a jump, a taken skip, and two consecutive instructions of a thread
        C_jump:  cover (age == 3'd4 && a_valid && hv[3] && a_pc_next != a_pc + 11'd1
                        && a_pc_next != a_pc + 11'd2);
        C_skip:  cover (age == 3'd4 && a_valid && hv[3] && a_pc_next == a_pc + 11'd2);
        C_first: cover (age == 3'd4 && a_valid && !hv[3]);
    end
endmodule
