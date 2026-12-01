// Two copies of f1_core, A and B, on one clock (self-composition, docs/research/t1_theorem.md).
// Each copy has its own inputs; the wrapper's assumptions say which of them must agree.
`define F1_COPY(X) \
    wire [10:0] X``_iaddr; wire [11:0] X``_daddr, X``_dwa; wire X``_dre, X``_dwe; wire [15:0] X``_dwd; \
    wire X``_valid, X``_rd_we, X``_mem_re, X``_mem_we, X``_c; wire [1:0] X``_thread; \
    wire [10:0] X``_pc, X``_pc_next; wire [15:0] X``_insn_r, X``_rd_wdata, X``_mem_rdata, X``_mem_wdata; \
    wire [3:0] X``_rd; wire [11:0] X``_mem_addr; \
    f1_core #(.STARTUP(STARTUP)) X ( \
        .clk, .run, .iaddr(X``_iaddr), .insn(X``_insn), .daddr(X``_daddr), .dre(X``_dre), .drd(X``_drd), \
        .dwe(X``_dwe), .dwa(X``_dwa), .dwd(X``_dwd), \
        .rvfi_valid(X``_valid), .rvfi_thread(X``_thread), .rvfi_pc(X``_pc), .rvfi_insn(X``_insn_r), \
        .rvfi_pc_next(X``_pc_next), .rvfi_c(X``_c), .rvfi_rd_we(X``_rd_we), .rvfi_rd(X``_rd), \
        .rvfi_rd_wdata(X``_rd_wdata), .rvfi_mem_re(X``_mem_re), .rvfi_mem_we(X``_mem_we), \
        .rvfi_mem_addr(X``_mem_addr), .rvfi_mem_rdata(X``_mem_rdata), .rvfi_mem_wdata(X``_mem_wdata));
