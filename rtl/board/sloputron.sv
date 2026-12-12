// sloputron-1 on the iCEstick: the F1 core (rtl/core/f1_core.sv), its program ROM, data RAM,
// and a hardware UART and the LEDs on the data bus (D-007).
//   program ROM  2048 x 16 (4 KB, 8 BRAMs), filled from ROM at configuration
//   data RAM     1024 x 16 at data addresses 0x000-0x3FF (4 BRAMs), zero at configuration
//   I/O          0x800-0xFFF, decoded from address bit 11 and bits 1..0 (isa.toml [memory]):
//                0xFFC UART_TX (W), 0xFFD UART_STATUS (R), 0xFFE UART_RX (R, clears), 0xFFF LED (W)
//                (T2: with SOFT_TX / SOFT_RX, UART_TX sets the TX pin and UART_RX reads the RX pin;
//                with SPI_FLASH or I2C, see below)
// The clock is the board's 12 MHz oscillator, or the PLL when PLL_DIVF > 0 (set CLK_HZ to
// match; scripts/board_sweep.py does this from `icepll`). Loads take effect one cycle later
// (the RAM's synchronous read), so the I/O read data is registered the same way.
// I/O side effects are registered too (board I/O, after Phase 4 step 3b): the decoded
// UART_TX and LED writes, their data, and the clearing read of UART_RX act one clock after
// the core issues them. The store address no longer runs from the core's offset adder
// through the I/O decode into the UART's and LEDs' enables in one clock. A thread's next
// instruction comes 4 clocks after its access, so it cannot see the delay; another thread
// reading the UART status on the next clock would see the change one clock later.
`default_nettype none
module sloputron #(
    parameter int    CLK_HZ       = 12_000_000,     // the CPU clock: 12 MHz, or the PLL output
    /* verilator lint_off UNUSEDPARAM */            // used only by the PLL (not simulated)
    parameter int    PLL_DIVR     = 0,              // PLL settings from icepll; DIVF = 0: no PLL
    parameter int    PLL_DIVF     = 0,
    parameter int    PLL_DIVQ     = 0,
    parameter int    PLL_FILTER   = 0,
    /* verilator lint_on UNUSEDPARAM */
    parameter string ROM          = "build/programs/demo.hex",
    // T2 (docs/research/t2_soft_io.md): 1 = no UART transmitter. A store to UART_TX sets the
    // TX pin from bit 0 of the data, and a thread times the bits itself; UART_STATUS bit 0
    // (busy) reads 0.
    parameter bit    SOFT_TX      = 0,
    // T2: 1 = no UART receiver. A load from UART_RX returns the RX pin in bit 0 (after two
    // flip-flops against metastability); a thread finds the start bit and times the samples
    // itself. UART_STATUS bit 1 (byte waiting) reads 0.
    parameter bit    SOFT_RX      = 0,
    // T2: 1 = the SPI flash's pins as plain I/O bits, for a thread to drive. The two
    // I/O addresses that ignore stores today take them, and the one that reads 0 reads MISO:
    //   store to 0xFFD (UART_STATUS's address): SCK low,  MOSI = bit 15, flash select = bit 0
    //   store to 0xFFE (UART_RX's address):     SCK high, MOSI = bit 15, flash select = bit 0
    //   load from 0xFFC (UART_TX's address):    bit 0 = MISO
    // Bit 0 = 1 deselects the flash (its select is active low). With 0 the pins are held
    // idle (deselected, SCK and MOSI low): the flash is free for configuration and iceprog.
    parameter bit    SPI_FLASH    = 0,
    // T2: 1 = an I2C bus on Pmod J2 pins 1 (SCL) and 2 (SDA), for a thread to drive. Both
    // pins are open drain: they pull low or let go, and the iCE40's weak pull-ups (with the
    // other side's) raise them. The same addresses as SPI_FLASH, and the same flip-flops:
    //   store to 0xFFD: SCL pulled low, SDA = bit 15 (0 pulls low, 1 lets go)
    //   store to 0xFFE: SCL let go,     SDA = bit 15
    //   load from 0xFFC: bit 0 = SDA, bit 1 = SCL, as the pins read (so a thread sees a
    //                    device holding SCL low: clock stretching)
    // Not with SPI_FLASH. With 0 both pins are left floating (inputs).
    parameter bit    I2C          = 0,
    // The start-up hold (f1_core), in clocks, a power of 2: at least 5.33 us (64 clocks at
    // 12 MHz). On the board the RAMs read wrong after 1.33 us and right after 2.67 us
    // (docs/phase4/hold.md, D-013). scripts/hold_test.py sets it to measure.
    parameter int    STARTUP      = 1 << $clog2((CLK_HZ + 187_499) / 187_500)
) (
    input  wire        clk,
    input  wire        uart_rx,
    output wire        uart_tx,
    output logic [4:0] led = '0,
    output logic       spi_sck = 1'b0,              // the SPI flash (shared with configuration)
    output logic       spi_mosi = 1'b0,
    output logic       spi_ss = 1'b1,               // active low
    input  wire        spi_miso,
    inout  wire        i2c_scl,                     // I2C (Pmod J2 pins 1, 2): open drain
    inout  wire        i2c_sda
);
    import isa_pkg::*;
    localparam int RAM_WORDS    = 1024;
    localparam int CLKS_PER_BIT = (CLK_HZ + 57_600) / 115_200;        // 104 at 12 MHz

    // ---- clock: the oscillator, or the PLL (the core waits for the PLL to lock) -----------
    wire cclk, lock;
    generate if (PLL_DIVF == 0) begin : g_osc
        assign cclk = clk;
        assign lock = 1'b1;
    end else begin : g_pll
`ifdef VERILATOR
        assign cclk = clk;
        assign lock = 1'b1;
`else
        SB_PLL40_CORE #(
            .FEEDBACK_PATH("SIMPLE"), .DIVR(4'(PLL_DIVR)), .DIVF(7'(PLL_DIVF)),
            .DIVQ(3'(PLL_DIVQ)), .FILTER_RANGE(3'(PLL_FILTER))
        ) pll (
            .REFERENCECLK(clk), .RESETB(1'b1), .BYPASS(1'b0),
            .PLLOUTCORE(), .PLLOUTGLOBAL(cclk), .LOCK(lock));
`endif
    end endgenerate
    logic [1:0] locked = '0;                        // LOCK is asynchronous: synchronise it
    always_ff @(posedge cclk) locked <= {locked[0], lock};
    wire run = PLL_DIVF == 0 ? 1'b1 : locked[1];

    wire  [10:0]          iaddr;
    logic [15:0]          insn;
    /* verilator lint_off UNUSEDSIGNAL */            // bit 10 is not decoded (RAM 9..0, I/O 11)
    wire  [DATA_BITS-1:0] daddr, dwa;
    /* verilator lint_on UNUSEDSIGNAL */
    wire  [15:0]          dwd;
    wire                  dre, dwe;
    logic [15:0]          drd;

    /* verilator lint_off PINCONNECTEMPTY */           // the retirement port is for simulation
    f1_core #(.STARTUP(STARTUP)) cpu (.clk(cclk), .run, .iaddr, .insn, .daddr, .dre, .drd, .dwe, .dwa, .dwd,
        .rvfi_valid(), .rvfi_thread(), .rvfi_pc(), .rvfi_insn(), .rvfi_pc_next(), .rvfi_c(),
        .rvfi_rd_we(), .rvfi_rd(), .rvfi_rd_wdata(), .rvfi_mem_re(), .rvfi_mem_we(),
        .rvfi_mem_addr(), .rvfi_mem_rdata(), .rvfi_mem_wdata());
    /* verilator lint_on PINCONNECTEMPTY */

    // ---- memories ---------------------------------------------------------------------
    (* ram_style = "block" *)              logic [15:0] rom [2048];
    (* ram_style = "block", no_rw_check *) logic [15:0] ram [RAM_WORDS];
    initial $readmemh(ROM, rom);
    initial for (int i = 0; i < RAM_WORDS; i++) ram[i] = '0;
    always_ff @(posedge cclk) insn <= rom[iaddr];

    wire io_rd = daddr[11];
    wire io_wr = dwe & dwa[11];
    logic [15:0] ram_q;
    always_ff @(posedge cclk) begin
        if (dwe & !dwa[11]) ram[dwa[9:0]] <= dwd;
        ram_q <= ram[daddr[9:0]];
    end

    // ---- UART -------------------------------------------------------------------------
    logic [7:0] rx_byte;                            // UART_RX's read value (SOFT_RX: the pin)
    logic       rx_valid, rx_full, tx_busy;
    // I/O side effects, one clock after the core's access
    logic       tx_go = 1'b0, led_go = 1'b0, rx_clr = 1'b0, pin_go = 1'b0;
    /* verilator lint_off UNUSEDSIGNAL */            // SOFT_TX uses bit 0 only
    logic [7:0] io_wd;
    /* verilator lint_on UNUSEDSIGNAL */
    always_ff @(posedge cclk) begin
        tx_go  <= io_wr && dwa[1:0] == IO_UART_TX[1:0];
        led_go <= io_wr && dwa[1:0] == IO_LED[1:0];
        pin_go <= (SPI_FLASH || I2C) && io_wr && dwa[0] != dwa[1];   // 0xFFD or 0xFFE
        io_wd  <= dwd[7:0];
        // a byte arriving on this clock wins over the read, as it would have before
        rx_clr <= dre && io_rd && daddr[1:0] == IO_UART_RX[1:0] && !rx_valid;
    end
    generate if (SOFT_TX) begin : g_soft_tx
        logic pin = 1'b1;                               // the line idles high
        always_ff @(posedge cclk) if (tx_go) pin <= io_wd[0];
        assign uart_tx = pin;
        assign tx_busy = 1'b0;
    end else begin : g_uart_tx
        uart_tx #(.CLKS_PER_BIT(CLKS_PER_BIT)) u_tx (
            .clk(cclk), .start(tx_go && !tx_busy), .data(io_wd), .tx(uart_tx), .busy(tx_busy));
    end endgenerate

    generate if (SOFT_RX) begin : g_soft_rx
        logic [1:0] sync = 2'b11;                       // metastability guard, idle high
        always_ff @(posedge cclk) sync <= {sync[0], uart_rx};
        assign rx_byte  = {7'd0, sync[1]};
        assign rx_full  = 1'b0;
        assign rx_valid = 1'b0;
        /* verilator lint_off UNUSEDSIGNAL */
        wire unused_rx = rx_clr;
        /* verilator lint_on UNUSEDSIGNAL */
    end else begin : g_uart_rx
        logic [7:0] rx_data, byte_q = '0;
        logic       full_q = 1'b0;
        uart_rx #(.CLKS_PER_BIT(CLKS_PER_BIT)) u_rx (.clk(cclk), .rx(uart_rx), .data(rx_data), .valid(rx_valid));
        always_ff @(posedge cclk)
            if (rx_valid) begin                         // a new byte wins over a clearing read
                byte_q <= rx_data;
                full_q <= 1'b1;
            end else if (rx_clr) begin
                full_q <= 1'b0;
            end
        assign rx_byte = byte_q;
        assign rx_full = full_q;
    end endgenerate

    always_ff @(posedge cclk) if (led_go) led <= io_wd[4:0];

    // ---- T2: the SPI flash's pins (SPI_FLASH) or the I2C bus (I2C), one clock after the
    // store like the others. Both use the same two flip-flops: SCK or SCL from the address,
    // MOSI or SDA from bit 15. pin_in is what a load from 0xFFC returns.
    logic [1:0] pin_in = '0;
    logic       clk_d, dat_d;
    always_ff @(posedge cclk) begin
        clk_d <= dwa[1];                                // 0xFFE: high, 0xFFD: low
        dat_d <= dwd[15];
    end
    generate if (SPI_FLASH && I2C) begin : g_both
        $error("SPI_FLASH and I2C share their I/O addresses: choose one");
    end endgenerate
    generate if (SPI_FLASH) begin : g_spi
        always_ff @(posedge cclk) begin
            if (pin_go) begin
                spi_sck  <= clk_d;
                spi_mosi <= dat_d;
                spi_ss   <= io_wd[0];
            end
            pin_in <= {1'b0, spi_miso};
        end
    end else begin : g_no_spi
        /* verilator lint_off UNUSEDSIGNAL */
        wire unused_spi = spi_miso;
        /* verilator lint_on UNUSEDSIGNAL */
    end endgenerate
    generate if (I2C) begin : g_i2c
        logic scl = 1'b1, sda = 1'b1;                   // 1 = let go
        wire  scl_in, sda_in;
        always_ff @(posedge cclk) begin
            if (pin_go) begin
                scl <= clk_d;
                sda <= dat_d;
            end
            pin_in <= {scl_in, sda_in};                 // with io_q: two flip-flops
        end
`ifdef VERILATOR
        assign i2c_scl = scl ? 1'bz : 1'b0;
        assign i2c_sda = sda ? 1'bz : 1'b0;
        assign scl_in  = i2c_scl;
        assign sda_in  = i2c_sda;
`else
        // output enabled by OUTPUT_ENABLE, not registered; input not registered; pull-up on
        SB_IO #(.PIN_TYPE(6'b1010_01), .PULLUP(1'b1)) io_scl (
            .PACKAGE_PIN(i2c_scl), .OUTPUT_ENABLE(!scl), .D_OUT_0(1'b0), .D_IN_0(scl_in));
        SB_IO #(.PIN_TYPE(6'b1010_01), .PULLUP(1'b1)) io_sda (
            .PACKAGE_PIN(i2c_sda), .OUTPUT_ENABLE(!sda), .D_OUT_0(1'b0), .D_IN_0(sda_in));
`endif
    end endgenerate
    generate if (!SPI_FLASH && !I2C) begin : g_no_pins
        /* verilator lint_off UNUSEDSIGNAL */
        wire unused_pins = pin_go ^ clk_d ^ dat_d;
        /* verilator lint_on UNUSEDSIGNAL */
    end endgenerate

    // ---- read data: RAM or I/O, both one cycle after the address ------------------------
    logic [15:0] io_q;
    logic        io_sel;
    always_ff @(posedge cclk) begin
        io_sel <= io_rd;
        case (daddr[1:0])
            IO_UART_STATUS[1:0]: io_q <= {14'd0, rx_full, tx_busy};
            IO_UART_RX[1:0]:     io_q <= {8'd0, rx_byte};
            IO_UART_TX[1:0]:     io_q <= {14'd0, pin_in};  // 0 unless SPI_FLASH or I2C
            default:             io_q <= '0;
        endcase
    end
    assign drd = io_sel ? io_q : ram_q;
endmodule
