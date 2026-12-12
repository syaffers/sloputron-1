# sloputron-1 build flow. Run `make help` for the targets.
SHELL := bash
.SHELLFLAGS := -eo pipefail -c
.DELETE_ON_ERROR:
.SECONDEXPANSION:
.SECONDARY:

ROOT  := $(abspath .)
TOOLS ?= $(ROOT)/tools/oss-cad-suite
ifneq ($(wildcard $(TOOLS)/bin),)
export PATH := $(TOOLS)/bin:$(PATH)
endif

B      := build
PCF    := board/icestick.pcf
# SEEDS: nextpnr seeds for sweeps (project rule: >= 16)
# SEED:  seed for the bitstream you flash
# FREQ:  nextpnr timing target in MHz (same for every design and baseline)
# BUDGET: 95% of 1280 logic cells
# D:     design for `make bit` / `make prog`
SEEDS  ?= 16
SEED   ?= 1
FREQ   ?= 100
BUDGET ?= 1216
# UART device: Linux ttyUSB1 (FT2232H channel B); macOS picks the last /dev/cu.usbserial-*
ifeq ($(shell uname -s),Darwin)
PORT   ?= $(lastword $(sort $(wildcard /dev/cu.usbserial-*)))
else
PORT   ?= /dev/ttyUSB1
endif
D      ?= blinky
# P:     the program in sloputron's ROM for `make bit` / `make prog` (programs/P.s)
P      ?= demo
NOTE   ?=

# ---- design registry: top module = design name ---------------------------------
DESIGNS := blinky uart_echo sloputron

blinky_SRC    := rtl/board/blinky.sv
uart_echo_SRC := rtl/board/uart_echo.sv rtl/lib/uart_rx.sv rtl/lib/uart_tx.sv
uart_echo_TB  := sim/uart_echo_tb.sv

# The CPU (D-006, D-007): F1 core + ROM + RAM + hardware UART.
# On the board it runs at 90 MHz from the PLL (D-016; icepll -i 12 -o 90: DIVR 0, DIVF 59,
# DIVQ 3, FILTER 1), below nextpnr's figure for every seed. The simulations keep the RTL's
# 12 MHz default. The ROM is built with a random placeholder (icebram -g); each program is
# written into the placed design by icebram, without a rebuild: build/sloputron-P.bin.
sloputron_SRC := rtl/core/isa_pkg.sv rtl/core/f1_core.sv rtl/board/sloputron.sv \
                 rtl/lib/uart_rx.sv rtl/lib/uart_tx.sv rtl/lib/sb_pll40_core.sv rtl/lib/sb_io.sv
sloputron_TB  := sim/sloputron_tb.sv
ROM_SEED      := $(B)/programs/rom_seed.hex
sloputron_GEN := -G CLK_HZ=90000000 -G PLL_DIVR=0 -G PLL_DIVF=59 -G PLL_DIVQ=3 -G PLL_FILTER=1 \
                 -G ROM=\"$(ROM_SEED)\"
$(B)/sloputron/synth.json: $(ROM_SEED)
sim-sloputron: $(B)/programs/demo.hex $(B)/programs/stress.hex

# The ROM's placeholder: 2048 random words (fixed seed), so that icebram finds its 8 blocks
$(ROM_SEED):
	@mkdir -p $(@D)
	icebram -g -s 1 16 2048 > $@

# Programs: programs/NAME.s -> build/programs/NAME.hex (+ .lst), by the spec-driven assembler
$(B)/programs/%.hex: programs/%.s isa/isa.toml isa/isa.py isa/asm.py
	@mkdir -p $(@D)
	python3 isa/asm.py $< -o $@ --list $(@:.hex=.lst) > /dev/null

# ---- C instruction-set simulator (iss/) and lockstep against the RTL ----------------------
CC     ?= cc
CFLAGS_ISS := -std=c99 -O2 -Wall -Wextra -pedantic -Werror
ISS_LIB := iss/iss.c iss/iss.h iss/isa_gen.h
$(B)/iss/slp-iss: $(ISS_LIB) iss/main.c
	@mkdir -p $(@D)
	$(CC) $(CFLAGS_ISS) -Iiss -o $@ iss/iss.c iss/main.c

# sim/lockstep_tb.sv: the board design, its retirement port checked against the ISS (DPI-C)
lockstep_TB     := sim/lockstep_tb.sv
lockstep_SRC    := $(sloputron_SRC) $(ROOT)/iss/iss.c $(ROOT)/iss/dpi.c
lockstep_VFLAGS := -CFLAGS -I$(ROOT)/iss
sim-lockstep: $(B)/programs/demo.hex $(B)/programs/stress.hex $(B)/lockstep/rand0.hex iss/iss.h iss/isa_gen.h
$(B)/lockstep/rand0.hex: iss/random_rom.py
	python3 iss/random_rom.py $(@D)

# ---- units: shared RTL with its own testbench, linted and simulated but not built ------
UNITS := stack_bram skel_f1 skel_f2 skel_f3 skel_f4 skel_f5 skel_f1w8 r_f1 r_f5 f1_core

stack_bram_SRC := rtl/lib/stack_bram.sv
stack_bram_TB  := sim/stack_bram_tb.sv

# Phase 2 datapath skeletons (skel/): the testbench runs a CRC program assembled by skel/asm.py
SKEL_SRC := skel/rtl/skel_top.sv skel/rtl/skel_alu.sv skel/rtl/skel_f1.sv skel/rtl/skel_f2.sv \
            skel/rtl/skel_f3.sv skel/rtl/skel_f4.sv skel/rtl/skel_f5.sv skel/rtl/skel_f1w8.sv \
            rtl/lib/stack_bram.sv
$(foreach f,1 2 3 4 5 1w8,$(eval skel_f$(f)_SRC := $(SKEL_SRC)) $(eval skel_f$(f)_TB := skel/sim/skel_tb.sv))
$(foreach f,1 2 3 4 5 1w8,sim-skel_f$(f)): $(B)/skel/data.hex
$(B)/skel/data.hex: skel/asm.py
	python3 skel/asm.py $(@D) > /dev/null

# Phase 3 benchmarks on F1 and F5 (bench/, D-005): the four D-002 kernels, checked against
# bench/kernels.py's reference interpreter
# The CPU core itself (f1_core) is checked on the same kernels with every ISA 1.0 extension.
BENCH_SRC := rtl/core/isa_pkg.sv rtl/core/f1_core.sv \
             bench/rtl/bench_top.sv bench/rtl/r_alu.sv bench/rtl/r_f1.sv bench/rtl/r_f5.sv
$(foreach u,r_f1 r_f5 f1_core,$(eval $(u)_SRC := $(BENCH_SRC)) $(eval $(u)_TB := bench/sim/bench_tb.sv))
sim-r_f1 sim-r_f5 sim-f1_core: $(B)/bench/x0/crc16.hex
$(B)/bench/x0/crc16.hex: bench/kernels.py
	python3 bench/kernels.py $(B)/bench > /dev/null

# GNU make 3.81 (macOS default) ignores .SHELLFLAGS, so recipes with pipes set pipefail
# themselves; `timeout` is optional (coreutils `gtimeout` on macOS).
TIMEOUT := $(shell command -v timeout || command -v gtimeout)
RUN_TIMEOUT = $(if $(TIMEOUT),$(TIMEOUT) $(1))

# ---- tool flags -------------------------------------------------------------------
PNR_FLAGS := --hx1k --package tq144 --pcf $(PCF) --freq $(FREQ) --timing-allow-fail
VWARN     := -Wall -Wno-DECLFILENAME -Wno-PROCASSINIT
VSIMFLAGS := $(VWARN) -Wno-UNUSEDSIGNAL -Wno-ZERODLY --binary --timing -j 0

.PHONY: help all bits bit prog sweep report progress check sim lint formal formal-leaks uart-test isa isa-test iss iss-test toolchain versions clean
help:
	@echo "make bits                  bitstreams for all designs -> build/<design>.bin (seed $(SEED))"
	@echo "make bit  D=uart_echo      one bitstream"
	@echo "make prog D=uart_echo      flash it with iceprog (board on this machine)"
	@echo "make prog D=sloputron P=stress   the CPU with programs/stress.s (icebram, no rebuild)"
	@echo "make uart-test PORT=...    loopback test against uart_echo on the board"
	@echo "make sim                   self-checking Verilator testbenches (runs isa-test first)"
	@echo "make isa                   regenerate docs/isa/isa.md and rtl/core/isa_pkg.sv from isa/isa.toml"
	@echo "make isa-test              generated ISA files up to date + assembler round-trip test"
	@echo "make iss / iss-test        build the C ISS (build/iss/slp-iss) / check it on the programs and kernels"
	@echo "make sim-lockstep          the CPU checked instruction by instruction against the ISS"
	@echo "make lint                  Verilator lint of every design"
	@echo "make formal                T1 proofs and covers with SymbiYosys (docs/research/t1_theorem.md)"
	@echo "make formal-leaks          the planted leaks: each must fail its theorem"
	@echo "make sweep                 $(SEEDS)-seed nextpnr sweep of every design"
	@echo "make report NOTE='...'     sweep + append rows to results.csv (do this before committing hardware changes)"
	@echo "make progress              redraw the README chart from docs/progress.csv (scripts/progress.py add STEP first)"
	@echo "make check  [BASE=rev]     CI gate: budget, stale results.csv, silent regressions"
	@echo "make toolchain / versions  fetch the pinned OSS CAD Suite / print tool versions"
	@echo "(UART port: $(PORT))"

all: bits

# ---- formal (T1, docs/research/t1_theorem.md) -----------------------------------------
formal:
	formal/run.py

formal-leaks:
	formal/run.py --leaks

# ---- synthesis ------------------------------------------------------------------
$(B)/%/synth.json: $$($$*_SRC)
	@mkdir -p $(@D)
	yosys -q -m slang -l $(@D)/yosys.log \
	  -p "read_slang $($*_SRC) --top $* $($*_GEN); synth_ice40 -top $* -json $@"

# ---- place & route + bitstream (single seed) ---------------------------------------
$(B)/%/top.asc: $(B)/%/synth.json $(PCF)
	nextpnr-ice40 $(PNR_FLAGS) --seed $(SEED) --json $< --asc $@ \
	  --report $(@D)/pnr.json -l $(@D)/nextpnr.log -q
	@python3 -c "import json;r=json.load(open('$(@D)/pnr.json'));u=r['utilization'];\
	f=[v['achieved'] for k,v in r['fmax'].items()];\
	print('$*: %d/%d LC, %d BRAM, Fmax %.1f MHz (seed $(SEED))'%(u['ICESTORM_LC']['used'],u['ICESTORM_LC']['available'],u['ICESTORM_RAM']['used'],min(f) if f else 0))"

# sloputron with program P: the placed design, its ROM swapped by icebram (about 1 s)
$(B)/sloputron-%.asc: $(B)/sloputron/top.asc $(B)/programs/%.hex $(ROM_SEED)
	icebram $(ROM_SEED) $(B)/programs/$*.hex < $< > $@
$(B)/sloputron-%.bin: $(B)/sloputron-%.asc
	icepack $< $@
$(B)/sloputron.bin: $(B)/sloputron-demo.bin
	cp $< $@

$(B)/%.bin: $(B)/%/top.asc
	icepack $< $@

BIN = $(B)/$(strip $(D))$(if $(filter sloputron,$(strip $(D))),-$(strip $(P))).bin
bits: $(DESIGNS:%=$(B)/%.bin)
bit:  $(BIN)
prog: $(BIN)
	iceprog $<

# ---- multi-seed sweep, results.csv ---------------------------------------------
$(B)/%/sweep.json: $(B)/%/synth.json $(PCF)
	python3 scripts/pnr_sweep.py $* $< $(PCF) --seeds $(SEEDS) --freq $(FREQ) \
	  --out $@ --outdir $(@D)/seeds > /dev/null

sweep: $(DESIGNS:%=$(B)/%/sweep.json)
	@cat $^ | python3 -c "import sys,json;[print('%-12s %5d LC %3d BRAM  Fmax median %6.2f  worst %6.2f MHz'%(r['name'],r['lc'],r['ram'],r['fmax_median'],r['fmax_worst'])) for r in map(json.loads,sys.stdin.read().replace('}{','}\n{').splitlines())]"

report: $(DESIGNS:%=$(B)/%/sweep.json)
	python3 scripts/report.py --csv results.csv --note "$(NOTE)" $^

progress:
	python3 scripts/progress.py plot

check: $(DESIGNS:%=$(B)/%/sweep.json)
	python3 scripts/check_results.py --csv results.csv --budget $(BUDGET) $(if $(BASE),--base $(BASE)) $^

# ---- simulation and lint --------------------------------------------------------
SIM_DESIGNS := $(foreach d,$(DESIGNS),$(if $($(d)_TB),$(d)))
sim: isa-test iss-test $(SIM_DESIGNS:%=sim-%) $(UNITS:%=sim-%) sim-lockstep

# ---- instruction set (isa/isa.toml is the source) -------------------------------------
isa:
	python3 isa/gen.py

isa-test:
	python3 isa/gen.py --check
	python3 isa/test_isa.py

iss: $(B)/iss/slp-iss
iss-test: $(B)/iss/slp-iss $(B)/programs/demo.hex $(B)/programs/stress.hex $(B)/bench/x0/crc16.hex
	python3 iss/test_iss.py $(B)
sim-%:
	@mkdir -p $(B)/sim/$*
	verilator $(VSIMFLAGS) $($*_VFLAGS) --top-module $*_tb -Mdir $(B)/sim/$* $($*_TB) $($*_SRC) > $(B)/sim-$*.log 2>&1 \
	  || { cat $(B)/sim-$*.log; exit 1; }
	set -o pipefail; $(call RUN_TIMEOUT,300) $(B)/sim/$*/V$*_tb | grep -v '^- '

lint: $(DESIGNS:%=lint-%) $(UNITS:%=lint-%) lint-sloputron-soft
lint-%:
	verilator --lint-only $(VWARN) --top-module $* $($*_SRC)
# T2: the board design with the UART transmitter replaced by a pin a thread drives
lint-sloputron-soft:                    # T2: the software UART, SPI flash and I2C settings
	verilator --lint-only $(VWARN) --top-module sloputron -GSOFT_TX=1 $(sloputron_SRC)
	verilator --lint-only $(VWARN) --top-module sloputron -GSOFT_RX=1 $(sloputron_SRC)
	verilator --lint-only $(VWARN) --top-module sloputron -GSOFT_TX=1 -GSOFT_RX=1 $(sloputron_SRC)
	verilator --lint-only $(VWARN) --top-module sloputron -GSPI_FLASH=1 $(sloputron_SRC)
	verilator --lint-only $(VWARN) --top-module sloputron -GI2C=1 $(sloputron_SRC)

# ---- board ------------------------------------------------------------------------
uart-test:
	@test -n "$(PORT)" || { echo "no UART found; pass PORT=/dev/..."; exit 1; }
	python3 scripts/uart_test.py --port $(PORT)

# ---- toolchain ------------------------------------------------------------------
toolchain:
	scripts/fetch_toolchain.sh

versions:
	@yosys -V; nextpnr-ice40 --version 2>&1 | head -1; verilator --version; \
	 cat $(TOOLS)/VERSION 2>/dev/null || true

clean:
	rm -rf $(B)
