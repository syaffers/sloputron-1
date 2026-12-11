// Phase 2 skeleton harness, the same for all four finalists:
//   program ROM  2048 x 16 (4 KB, 8 BRAMs), synchronous read: insn = rom[iaddr] one cycle later
//   data RAM      256 x 16 (1 BRAM), one read port (drd = ram[daddr] one cycle later), one write
//   output port   a store to data address 0xFF also latches the low 5 bits onto the LEDs
// The memories are filled from hex files: random words for synthesis (so nothing can be
// constant-folded), a test program and its data in simulation.
// CORE: 1 = F1 barrel registers, 2 = F2 stack, 3 = F3 accumulator, 4 = F4 barrel stack,
//       5 = F5 single-thread registers (FWD selects forwarding; D-003),
//       6 = F1 with an 8-bit datapath (T4, D-019): the data RAM is 512 x 8 at {word, half},
//           and a store of either byte to word 0xFF reaches the output (the low byte, the LEDs).
`default_nettype none
module skel_top #(
    parameter int    CORE = 2,
    parameter int    N    = 4,               // threads (F1, F4)
    parameter bit    FWD  = 1,               // forwarding (F5)
    parameter string ROM  = "skel_rom.hex",
    parameter string RAM  = "skel_ram.hex",
    localparam int   W    = CORE == 6 ? 8 : 16,   // datapath and data RAM width
    localparam int   AW   = CORE == 6 ? 9 : 8     // data RAM address bits
) (
    input  wire        clk,
    output logic [4:0] led
);
    wire  [10:0] iaddr;
    logic [15:0] insn;
    wire  [AW-1:0] daddr, dwa;
    logic [W-1:0]  drd;
    wire  [W-1:0]  dwd;
    wire         dwe;

    (* ram_style = "block" *)                logic [15:0] rom [2048];
    (* ram_style = "block", no_rw_check *)   logic [W-1:0] ram [2 ** AW];
    initial $readmemh(ROM, rom);
    initial $readmemh(RAM, ram);
    always_ff @(posedge clk) insn <= rom[iaddr];
    always_ff @(posedge clk) begin
        if (dwe) ram[dwa] <= dwd;
        drd <= ram[daddr];
    end
    if (AW == 8) begin : g_out16
        always_ff @(posedge clk) if (dwe && dwa == 8'hff) led <= dwd[4:0];
    end else begin : g_out8
        always_ff @(posedge clk) if (dwe && dwa == {8'hff, 1'b0}) led <= dwd[4:0];
    end

    generate case (CORE)
        1: begin : g_f1 skel_f1 #(.N(N)) cpu (.clk, .iaddr, .insn, .daddr, .drd, .dwe, .dwa, .dwd); end
        2: begin : g_f2 skel_f2          cpu (.clk, .iaddr, .insn, .daddr, .drd, .dwe, .dwa, .dwd); end
        3: begin : g_f3 skel_f3          cpu (.clk, .iaddr, .insn, .daddr, .drd, .dwe, .dwa, .dwd); end
        6: begin : g_f1w8 skel_f1w8 #(.N(N)) cpu (.clk, .iaddr, .insn, .daddr, .drd, .dwe, .dwa, .dwd); end
        5: begin : g_f5 skel_f5 #(.FWD(FWD)) cpu (.clk, .iaddr, .insn, .daddr, .drd, .dwe, .dwa, .dwd); end
        default: begin : g_f4 skel_f4 #(.N(N)) cpu (.clk, .iaddr, .insn, .daddr, .drd, .dwe, .dwa, .dwd); end
    endcase endgenerate
endmodule
