// The iCE40 I/O cell, declared as a black box so the slang front end accepts it (like
// sb_pll40_core.sv). synth_ice40 passes it through and nextpnr uses the pin's real cell.
// Only the ports and parameters used here are declared. Simulation and lint skip this
// module: under the VERILATOR macro the board top models the pin directly
// (rtl/board/sloputron.sv, I2C).
`default_nettype none
`ifndef VERILATOR
(* blackbox *)
module SB_IO #(
    parameter logic [5:0] PIN_TYPE = 6'b000000,
    parameter logic       PULLUP   = 1'b0
) (
    inout  wire PACKAGE_PIN,
    input  wire OUTPUT_ENABLE,
    input  wire D_OUT_0,
    output wire D_IN_0
);
endmodule
`endif
