// T1, Theorem 3 (non-interference for thread J), docs/research/t1_theorem.md section 4.
// Two copies of the core, A and B, share the clock and `run`.
//   P0  at t = 0, thread J's own BRAM words are equal in A and B (any value); every other
//       BRAM word is free in each copy. Flip-flops are at their configured values (the .sby
//       script gives flip-flops without an initial value the iCE40's 0).
//   P2  the instruction is equal in A and B on thread J's S1 clocks (t = J + 1 mod 4)
//   P3  the loaded data is equal on thread J's S3 clocks (t = J + 3 mod 4)
// Everything else (other threads' instructions and data) is free in each copy.
// Proven:
//   C1  t >= 3, t = J + 3: the retirement records are equal, every field
//   C2  t = J: iaddr equal (every t); t >= 3, t = J + 2: daddr, dre, dwe, dwa, dwd equal
// Before t = 3 the pipeline's later stages still hold their configured contents, whose
// thread tags are 0, not the schedule's (t1_theorem.md section 7, change 4).
`default_nettype none
module t3_isolation #(
    parameter int STARTUP = 1024,
    parameter int J = 0
) (
    input wire        clk,
    input wire        run,
    input wire [15:0] a_insn, b_insn,
    input wire [15:0] a_drd,  b_drd
);
`include "f1_pair.svh"
    `F1_COPY(a)
    `F1_COPY(b)

    localparam logic [1:0] JJ = 2'(J);
    logic [1:0] tm = '0;                            // t mod 4
    logic [1:0] age = '0;                           // min(t, 3)
    logic       init = 1'b1;
    always_ff @(posedge clk) begin
        tm   <= tm + 1'b1;
        init <= 1'b0;
        if (age != 2'd3) age <= age + 1'b1;
    end
    wire filled = age == 2'd3;
    // thread J retires; another thread's PC word, carry flag and one of its registers differ
    // in A and B (on this clock cfx holds the C of thread J + 3, the thread in S0)
    wire ret = tm == JJ + 2'd3 && a_valid;
    wire differ = a.pcm[(J + 1) % 4] != b.pcm[(J + 1) % 4]
                  && a.cfx != b.cfx
                  && a.rfa[((J + 2) % 4) * 16 + 3] != b.rfa[((J + 2) % 4) * 16 + 3];

    // P0, and the helper that thread J's words stay equal (proven, not assumed, after t = 0)
    for (genvar r = 0; r < 16; r++) begin : g_rf
        always_comb if (init) begin
            P0_rfa: assume (a.rfa[J * 16 + r] == b.rfa[J * 16 + r]);
            P0_rfb: assume (a.rfb[J * 16 + r] == b.rfb[J * 16 + r]);
        end
`ifndef NO_HELPERS
        always_comb begin
            H_rfa: assert (a.rfa[J * 16 + r] == b.rfa[J * 16 + r]);
            H_rfb: assert (b.rfb[J * 16 + r] == a.rfb[J * 16 + r]);
        end
`endif
    end
    always_comb if (init) P0_pcm: assume (a.pcm[J] == b.pcm[J]);

    // P2, P3
    always_comb begin
        if (tm == JJ + 2'd1) P2_insn: assume (a_insn == b_insn);
        if (tm == JJ + 2'd3) P3_drd:  assume (a_drd == b_drd);
    end

    always_comb begin
        if (filled && tm == JJ + 2'd3) begin
            C1_record: assert (a_valid == b_valid && a_thread == b_thread && a_pc == b_pc
                && a_insn_r == b_insn_r && a_pc_next == b_pc_next && a_c == b_c
                && a_rd_we == b_rd_we && a_rd == b_rd && a_rd_wdata == b_rd_wdata
                && a_mem_re == b_mem_re && a_mem_we == b_mem_we && a_mem_addr == b_mem_addr
                && a_mem_rdata == b_mem_rdata && a_mem_wdata == b_mem_wdata);
        end
        if (tm == JJ) C2_iaddr: assert (a_iaddr == b_iaddr);
        if (filled && tm == JJ + 2'd2) C2_data: assert (a_daddr == b_daddr && a_dre == b_dre
                && a_dwe == b_dwe && a_dwa == b_dwa && a_dwd == b_dwd);
`ifndef NO_HELPERS
        // helper invariants (proven too)
        H_th:    assert (a.th == tm && b.th == tm);
        H_hold:  assert (a.wait_n == b.wait_n && a.go == b.go && a.g0 == b.g0 && a.g1 == b.g1
                         && a.g2 == b.g2 && a.g3 == b.g3);
        H_pcm:   assert (a.pcm[J] == b.pcm[J]);
        if (tm == JJ) H_cfx: assert (a.cfx == b.cfx);    // thread J's C, on its S0
`endif
        // cover (vacuity): thread J retires while the other threads' state differs
        C_valid:  cover (ret);
        C_differ: cover (ret && differ);
    end

    // cover (vacuity), one per instruction class (t1_theorem.md section 6): thread J retires
    // an instruction of that class while another thread's PC word and register differ
    // between A and B. A's record equals B's here (C1), so the class is retired in both.
    wire [3:0] op = a_insn_r[15:12];
    wire [10:0] pc1 = a_pc + 11'd1, pc2 = a_pc + 11'd2;
    always_comb if (ret && differ) begin
        F_alu_imm:   cover (!op[3]);
        F_alu_reg:   cover (op == 4'b1000);
        F_load:      cover (op == 4'b1001);
        F_store:     cover (op == 4'b1010);
        F_ldhi:      cover (op == 4'b1011);
        F_skip_take: cover (op == 4'b1100 && a_pc_next == pc2);
        F_skip_not:  cover (op == 4'b1100 && a_pc_next == pc1);
        F_jal:       cover (op == 4'b1101);
        F_jmp:       cover (op[3:1] == 3'b111 && a_insn_r[12:11] == 2'd0);
        F_bcs:       cover (op[3:1] == 3'b111 && a_insn_r[12:11] == 2'd1);
        F_bcc:       cover (op[3:1] == 3'b111 && a_insn_r[12:11] == 2'd2);
    end
endmodule
