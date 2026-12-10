// T4 (D-019): the F1 skeleton with an 8-bit datapath. Same instruction set, same programs
// and same pipeline as skel_f1.sv; every 16-bit operation is done as two byte steps, one
// per clock. A thread's turn is two clocks (one per byte), so with N threads each thread
// finishes one instruction every 2N clocks, and the whole core one every 2 clocks.
//   pcm  N x 11      thread PCs (1 BRAM), full width: the program address is not sliced
//   rfa  N*32 x 8    registers as bytes at {thread, r, half} (1 BRAM), read port for rd
//   rfb  N*32 x 8    the same, read port for rs (1 BRAM, writes duplicated)
//   data memory      512 x 8 in the harness, at {word address, half}
//
// Byte order: low byte first, high byte second, so a carry (add, sub) or the bit shifted
// out (shl) passes up through the link flip-flop. shr goes high byte first and passes bit 8
// down. Loads and stores read rs's low byte in both clocks (the address is 8 bits). A skip
// tests the whole word: zero is accumulated over both bytes, negative is the high byte's
// bit 7. The next PC is written after the second byte; jal keeps rs's low byte from the
// first clock.
// Pipeline for thread t's turn starting at clock c (h = 0 first byte, 1 second):
//   c     PC -> ROM read                          (S0, both clocks of the turn)
//   c+1+h instruction -> register reads, byte h   (S1)
//   c+2+h operands -> ALU byte h, data memory     (S2); the next PC at c+3
//   c+3+h register write, byte h                  (S3)
// The next PC is read for the thread's next turn at c+2N-1, so N >= 3 (4 with the power-
// of-two thread counter).
`default_nettype none
module skel_f1w8 #(
    parameter int  N  = 4,
    localparam int TB = $clog2(N)
) (
    input  wire         clk,
    output wire  [10:0] iaddr,
    input  wire  [15:0] insn,
    output wire  [8:0]  daddr,
    input  wire  [7:0]  drd,
    output wire         dwe,
    output wire  [8:0]  dwa,
    output wire  [7:0]  dwd
);
    (* ram_style = "block", no_rw_check *) logic [10:0] pcm [N];
    (* ram_style = "block", no_rw_check *) logic [7:0]  rfa [N * 32];
    (* ram_style = "block", no_rw_check *) logic [7:0]  rfb [N * 32];
    initial for (int k = 0; k < N; k++) pcm[k] = '0;

    logic [TB-1:0] th = '0;
    logic          ph = 1'b0;                       // which clock of th's turn
    wire  [TB-1:0] thn = th + 1'b1;
    logic [10:0]   q;                               // pcm[th], held for the whole turn

    // ---- S0 ---------------------------------------------------------------------------
    logic [TB-1:0] th1;
    logic          ph1;
    logic [10:0]   pc1;
    always_ff @(posedge clk) begin
        ph  <= ~ph;
        if (ph) begin
            q  <= pcm[thn];
            th <= thn;
        end
        th1 <= th;
        ph1 <= ph;
        pc1 <= q + 1'b1;
    end
    assign iaddr = q;

    // ---- S1: decode, register reads (byte sl1) ------------------------------------------
    logic [TB-1:0] th2;
    logic          ph2, sl2;
    logic [7:0]    xd, xs;
    logic [2:0]    op2;
    logic [1:0]    src2;                            // s = 0 rs, 1 sext(i), 2 {i, rd[7:0]}, 3 PC+1
    logic          we2, ld2, st2, sk2, jal2, jmp2;
    logic [1:0]    cc2;
    logic [3:0]    rd2;
    logic [10:0]   ins2, pc12;
    wire  [3:0]    cls  = insn[15:12];
    wire           shr  = !insn[15] ? insn[14:12] == 3'd7 : cls == 4'd8 && insn[2:0] == 3'd7;
    wire           sl1  = ph1 ^ shr;                // byte read this clock
    wire           ldst = cls == 4'd9 || cls == 4'd10;
    always_ff @(posedge clk) begin
        xd   <= rfa[{th1, insn[11:8], sl1}];
        xs   <= rfb[{th1, insn[7:4], sl1 & !ldst}];
        th2  <= th1;
        ph2  <= ph1;
        sl2  <= sl1;
        op2  <= !insn[15] ? insn[14:12] : cls == 4'd8 ? insn[2:0] : 3'd5;
        src2 <= !insn[15] ? 2'd1 : cls == 4'd8 ? 2'd0 : cls == 4'd11 ? 2'd2 : 2'd3;
        we2  <= !insn[15] | cls == 4'd8 | cls == 4'd9 | cls == 4'd11 | cls == 4'd13;
        ld2  <= cls == 4'd9;
        st2  <= cls == 4'd10;
        sk2  <= cls == 4'd12;
        jal2 <= cls == 4'd13;
        jmp2 <= insn[15:13] == 3'b111;
        cc2  <= insn[1:0];
        rd2  <= insn[11:8];
        ins2 <= insn[10:0];
        pc12 <= pc1;
    end

    // ---- S2: execute one byte -----------------------------------------------------------
    logic [7:0] s;
    always_comb case (src2)
        2'd0: s = xs;
        2'd1: s = sl2 ? {8{ins2[7]}} : ins2[7:0];
        2'd2: s = sl2 ? ins2[7:0] : xd;
        default: s = sl2 ? {5'd0, pc12[10:8]} : pc12[7:0];
    endcase
    wire       first = !ph2;
    logic      link;                                // carry or shifted-out bit from byte 0
    wire       sub = op2 == 3'd1;
    wire       cin = first ? sub : link;
    wire       lin = !first & link;
    /* verilator lint_off UNUSEDSIGNAL */           // sum[0] is the carry-in position
    wire [9:0] sum = {1'b0, xd, 1'b1} + {1'b0, s ^ {8{sub}}, cin};
    /* verilator lint_on UNUSEDSIGNAL */
    logic [7:0] y;
    always_comb case (op2)
        3'd0, 3'd1: y = sum[8:1];
        3'd2:       y = xd & s;
        3'd3:       y = xd | s;
        3'd4:       y = xd ^ s;
        3'd5:       y = s;
        3'd6:       y = {xd[6:0], lin};
        default:    y = {lin, xd[7:1]};
    endcase
    logic       zlo;                                // byte 0 was zero
    logic [7:0] rsl;                                // rs's low byte, for jal
    always_ff @(posedge clk) begin
        link <= op2 == 3'd6 ? xd[7] : op2 == 3'd7 ? xd[0] : sum[9];
        zlo  <= xd == 8'd0;
        rsl  <= xs;
    end
    wire        z = zlo & (xd == 8'd0);
    wire        c = cc2 == 2'd0 ? 1'b1 : cc2 == 2'd1 ? z : cc2 == 2'd2 ? !z : xd[7];
    wire [10:0] pcn = jmp2 ? ins2 : jal2 ? {xs[2:0], rsl} : pc12 + {10'd0, sk2 & c};
    always_ff @(posedge clk) if (ph2) pcm[th2] <= pcn;

    assign daddr = {xs, sl2};
    assign dwe   = st2;
    assign dwa   = {xs, sl2};
    assign dwd   = xd;

    // ---- S3: register write (byte sl3) --------------------------------------------------
    logic [TB-1:0] th3;
    logic [7:0]    y3;
    logic          we3, ld3, sl3;
    logic [3:0]    rd3;
    always_ff @(posedge clk) begin
        th3 <= th2;
        y3  <= y;
        we3 <= we2;
        ld3 <= ld2;
        rd3 <= rd2;
        sl3 <= sl2;
    end
    wire [7:0] wd = ld3 ? drd : y3;
    always_ff @(posedge clk) if (we3) begin
        rfa[{th3, rd3, sl3}] <= wd;
        rfb[{th3, rd3, sl3}] <= wd;
    end
endmodule
