#!/usr/bin/env python3
"""Phase 4 step 2d (docs/phase4/hold.md): how long a start-up hold do the block RAMs need?

  scripts/hold_test.py [--mhz 12] [--holds 2,4,8,...,1024] [--trials 100] [--csv docs/phase4/hold_tests.csv]

For each hold (f1_core's STARTUP, in clocks), it builds the board design with
programs/startup.s in ROM, flashes it, then restarts the FPGA --trials times. A restart is
`iceprog -t`: it holds the FPGA in reset while it reads the flash ID, then releases it, and
the FPGA configures itself from flash, as at power-up. After each restart the probe prints
what every thread read on its first instruction; "0123\\r\\n" is correct.

Run it under `sg dialout -c "..."` (the UART); iceprog is wrapped in `sg plugdev` when needed.
"""
import argparse, csv, datetime, os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import board_sweep as bs  # noqa: E402  (puts the pinned toolchain on PATH)
import serial  # noqa: E402

PROGRAM = "build/programs/startup.hex"
PORT = "/dev/ttyUSB1"
GOOD = b"0123\r\n"


def build(mhz, startup, seed=1):
    out = os.path.join("build", "hold", f"{mhz}mhz_{startup}")
    os.makedirs(os.path.join(ROOT, out), exist_ok=True)
    if mhz == 12:
        divr = divf = divq = filt = 0
        f = 12.0
    else:
        divr, divf, divq, filt, f = bs.pll(mhz)
    g = dict(CLK_HZ=round(f * 1e6), PLL_DIVR=divr, PLL_DIVF=divf, PLL_DIVQ=divq, PLL_FILTER=filt,
             STARTUP=startup)
    gs = " ".join(f"-G {k}={v}" for k, v in g.items()) + f' -G ROM="{PROGRAM}"'
    bs.sh(["yosys", "-q", "-m", "slang", "-l", f"{out}/yosys.log", "-p",
           f"read_slang {' '.join(bs.SRC)} --top sloputron {gs}; "
           f"synth_ice40 -top sloputron -json {out}/synth.json"])
    bs.sh(["nextpnr-ice40", "--hx1k", "--package", "tq144", "--pcf", "board/icestick.pcf",
           "--freq", "100", "--timing-allow-fail", "--seed", str(seed), "--json",
           f"{out}/synth.json", "--asc", f"{out}/top.asc", "-l", f"{out}/nextpnr.log", "-q"])
    bs.sh(["icepack", f"{out}/top.asc", f"{out}/top.bin"])
    return f, os.path.join(out, "top.bin")


def restart(port):
    """Restart the FPGA from flash; return what the probe printed (up to 1.5 s)."""
    port.reset_input_buffer()
    bs.sh(["iceprog", "-t"], group="plugdev", capture_output=True)
    buf, end = b"", time.time() + 1.5
    while time.time() < end and not buf.endswith(b"\n"):
        buf += port.read(64)
    return buf


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mhz", type=float, default=12)
    p.add_argument("--holds", default=",".join(str(1 << k) for k in range(1, 11)))
    p.add_argument("--trials", type=int, default=100)
    p.add_argument("--csv", default=os.path.join(ROOT, "docs", "phase4", "hold_tests.csv"))
    a = p.parse_args()
    subprocess.run(["make", "-s", PROGRAM], cwd=ROOT, check=True)
    tool = subprocess.run(["yosys", "-V"], capture_output=True, text=True).stdout.split()[1]
    new = not os.path.exists(a.csv)
    fh = open(a.csv, "a", newline="")
    w = csv.writer(fh)
    if new:
        w.writerow(["date", "time", "yosys", "mhz", "startup_clocks", "hold_us", "trials", "pass",
                    "fail", "failed_outputs"])
    mhz = int(a.mhz) if a.mhz == int(a.mhz) else a.mhz
    for h in [int(x) for x in a.holds.split(",")]:
        f, binf = build(mhz, h)
        bs.sh(["iceprog", binf], group="plugdev", capture_output=True)
        port = serial.Serial(PORT, 115200, timeout=0.05)
        bad = {}
        for _ in range(a.trials):
            out = restart(port)
            if out != GOOD:
                bad[out] = bad.get(out, 0) + 1
        port.close()
        nbad = sum(bad.values())
        now = datetime.datetime.now()
        w.writerow([now.date().isoformat(), now.strftime("%H:%M"), tool, f"{f:.2f}", h,
                    f"{h / f:.2f}", a.trials, a.trials - nbad, nbad,
                    "; ".join(f"{k!r} x{v}" for k, v in sorted(bad.items(), key=lambda t: -t[1]))])
        fh.flush()
        print(f"{f:7.2f} MHz  hold {h:5d} clocks = {h / f:7.2f} us  pass {a.trials - nbad:3d}/{a.trials}"
              f"  {dict(list(bad.items())[:3]) if bad else ''}", flush=True)


if __name__ == "__main__":
    main()
