# D-017 — Take up research thread T2: I/O done by threads instead of hardware

**Status:** accepted by the owner, 2026-12-09 (proposed by Claude in
`docs/research/threads.md` and after Phase 4, `docs/phase4/summary.md`).
**Builds on:** D-004 (the UART is not scored), D-007 (the hardware UART), D-010 / T1 (every
thread finishes one instruction every 4 clocks, proven), D-016 (90 MHz, icebram).

## Context
Phase 4 is closed (D-015). The owner picks what comes next. Of the open threads, T2 asks
how much of the board's I/O hardware a thread can replace, by driving the pins itself with
exact timing. It follows the project's rule "prefer removing hardware to adding it", and
T1 has already proven the property it needs: a thread's timing does not depend on what the
other threads do.

## Decision
- **T2 is taken up as research.** The first experiment is a UART transmitter as a thread,
  with no transmitter hardware (`docs/research/t2_soft_io.md`, `scripts/t2_softtx.py`).
- The board design gets a parameter, `SOFT_TX`, default 0. With 1, a store to `UART_TX`
  sets the TX pin from bit 0 of the data, and the hardware transmitter is gone. With 0 the
  design is the same logic as before.
- Adopting a software UART on the board (changing the demo, removing the hardware for
  good, or changing the I/O map) is a separate decision for the owner.

## Consequences
- The score does not change either way: the UART is not scored (D-004).
- Further T2 experiments (a receiver, other protocols) are recorded in `t2_soft_io.md`.

## Amendment (2026-12-10): the receiver
- The board design gets a second parameter, `SOFT_RX`, default 0. With 1, the hardware
  receiver is gone and a load from `UART_RX` returns the RX pin in bit 0 (two flip-flops
  against metastability). With both parameters 1 the board has no UART hardware: 301
  cells against 407 (`t2_soft_io.md`, experiment 2; `scripts/t2_softuart.py`).
- With 0 the design is the same logic as before.
- **The owner decided (2026-12-10): both parameters stay 0 by default.** The board keeps
  the hardware UART, so all four threads are free for programs; the software UART is
  there when cells get tight (options in `t2_soft_io.md`, "Decision").

## Amendment (2026-12-11): SPI to the board's flash
- The owner chose SPI as the next protocol. The board design gets a third parameter,
  `SPI_FLASH`, default 0, and the flash's four pins become its ports. With 1, stores to
  0xFFD and 0xFFE (which were ignored) set SCK low or high, MOSI and the flash select, and a
  load from 0xFFC (which read 0) returns MISO (`t2_soft_io.md`, experiment 3;
  `scripts/t2_spiflash.py`). With 0 the pins are held idle, the flash deselected.
- The program sends only read commands. Writing or erasing the flash from the CPU is not
  part of this decision.

## Amendment (2026-12-12): I2C, with a Teensy as the devices
- The owner asked for I2C next, with a Teensy 4.1 they have as the test partner. The board
  design gets a fourth parameter, `I2C`, default 0, and Pmod J2 pins 1 and 2 become its
  ports. With 1 they are open-drain SCL and SDA on the SPI_FLASH addresses and flip-flops:
  stores to 0xFFD / 0xFFE pull SCL low / let it go with SDA from bit 15, and a load from
  0xFFC returns SDA (bit 0) and SCL (bit 1), so a thread sees clock stretching
  (`t2_soft_io.md`, experiment 4; `scripts/t2_i2c.py`). `I2C` and `SPI_FLASH` cannot both be
  1. With 0 the pins float; the default design is unchanged (406 cells).
- The devices are software on the Teensy (`teensy/i2c_dev`: a 24LC256 EEPROM and a BME280,
  with optional clock stretching), which also times the bus. Using a microcontroller as a
  test instrument is a method choice, not part of the CPU: its tools are pinned
  (`scripts/fetch_teensy.sh`) and recorded with each result.
