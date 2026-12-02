#!/usr/bin/env python3
"""T5 designed experiment (docs/research/t5_timing.md): each placement's own clock limit.

  scripts/t5_limits.py build [--seeds 1-16]      one placement per seed, built for BASE_MHZ
  scripts/t5_limits.py sweep [--seeds 1-16] [--rounds 3] [--csv docs/research/t5_limits.csv]
  --dir build/t5 (default) holds the placements; use another to keep a second design's apart

Each seed is built once (synthesis + nextpnr, as scripts/board_sweep.py does). The clock is
then changed by rewriting only the PLL's divider bits in the .asc file (Project IceStorm's
bit database, icebox.pllinfo_db). Nothing else in the bitstream changes, so every clock of
one seed runs the same placement and routing. The UART divider stays the one built for
BASE_MHZ, so the baud rate scales with the clock; the host follows it (clock / divider).

The stress test is scripts/board_sweep.py's: well-formed replies, failure counters at 0,
every worker's pass count rising, and the clock measured from the pass rate within 1 % of
the PLL setting. A sweep goes up the clock grid until two clocks in a row fail. Rounds
visit the seeds in a fresh random order, so a slow drift (room temperature) is not
confounded with the seed. Flashing needs the plugdev group and the UART dialout: run the
sweep under `sg dialout -c "..."`; iceprog is wrapped in `sg plugdev` when needed.
"""
import argparse, csv, datetime, json, os, random, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import board_sweep as bs  # noqa: E402  (puts the pinned toolchain on PATH)

LIBEXEC = os.path.join(ROOT, "tools", "oss-cad-suite", "libexec")
sys.path.insert(0, LIBEXEC)
import icebox  # noqa: E402

BASE_MHZ = 132
CLKS_PER_BIT = (BASE_MHZ * 1_000_000 + 57_600) // 115_200   # rtl/board/sloputron.sv
PORT = "/dev/ttyUSB1"
BUILD = os.path.join(ROOT, "build", "t5")
FIELDS = {"DIVR": 4, "DIVF": 7, "DIVQ": 3, "FILTER_RANGE": 3}


def grid():
    """Every PLL output from the 12 MHz oscillator with the PFD at 12 MHz (DIVR = 0, the only
    choice: the PFD must be >= 10 MHz) and the VCO in 533-1066 MHz, from 120 MHz up:
    1.5 MHz steps to 132 (DIVQ = 3), 3 MHz steps above (DIVQ = 2)."""
    out = []
    for divq in (3, 2):
        for divf in range(128):
            vco = 12 * (divf + 1)
            f = vco / 2 ** divq
            if 533 <= vco <= 1066 and f >= 120 and f not in [g[0] for g in out]:
                out.append((f, divf, divq))
    return sorted(out)


def bitpos(ic, x, y, name):
    for e in ic.tile_db(x, y):
        if len(e) == 3 and e[1] == "PLL" and e[2] == name:
            m = re.match(r"B(\d+)\[(\d+)\]", e[0][0])
            return int(m[1]), int(m[2])
    raise KeyError(name)


def pll_get(ic):
    db, v = icebox.pllinfo_db["1k"], {}
    for field, n in FIELDS.items():
        v[field] = 0
        for i in range(n):
            x, y, name = db[f"{field}_{i}"]
            r, c = bitpos(ic, x, y, name)
            v[field] |= (ic.tile(x, y)[r][c] == "1") << i
    return v


def pll_put(ic, vals):
    db = icebox.pllinfo_db["1k"]
    for field, val in vals.items():
        for i in range(FIELDS[field]):
            x, y, name = db[f"{field}_{i}"]
            r, c = bitpos(ic, x, y, name)
            t = ic.tile(x, y)
            t[r] = t[r][:c] + ("1" if val >> i & 1 else "0") + t[r][c + 1:]


def seed_dir(seed):
    return os.path.join(BUILD, f"s{seed}")


def crit_class(log):
    """'uart_rx' when nextpnr's critical path starts or ends in the UART receiver, else 'cpu'."""
    txt = open(log).read().split("Critical path report for clock")[1]
    src = re.findall(r"Source (\S+)", txt)[0]
    snk = re.findall(r"Sink (\S+)", txt.split("\n\n")[0])[-1]
    return ("uart_rx" if "u_rx." in src or "u_rx." in snk else "cpu"), src, snk


def do_build(seeds):
    for s in seeds:
        out = os.path.relpath(seed_dir(s), ROOT)
        f, g, lc, fmax = bs.build(BASE_MHZ, s, out)
        cls, src, snk = crit_class(os.path.join(ROOT, out, "nextpnr.log"))
        info = dict(seed=s, base_mhz=f, lc=lc, nextpnr_fmax=round(fmax, 2), crit=cls, src=src, snk=snk)
        json.dump(info, open(os.path.join(ROOT, out, "info.json"), "w"), indent=1)
        print(json.dumps(info), flush=True)


def patched(seed, f, divf, divq):
    d = seed_dir(seed)
    ic = icebox.iceconfig()
    ic.read_file(os.path.join(d, "top.asc"))
    want = dict(DIVR=0, DIVF=divf, DIVQ=divq, FILTER_RANGE=1)
    pll_put(ic, want)
    asc = os.path.join(d, "patched.asc")
    ic.write_file(asc)
    chk = icebox.iceconfig()
    chk.read_file(asc)
    assert pll_get(chk) == want
    subprocess.run(["icepack", asc, os.path.join(d, "patched.bin")], check=True)
    return os.path.join(d, "patched.bin")


def run_test(secs, per, f):
    """board_sweep's test in a child process with a hard time limit. A failing CPU once left
    the test waiting on the serial port for hours; such a point is a failure, noted 'hang'."""
    cmd = [sys.executable, os.path.join(ROOT, "scripts", "board_sweep.py"), "--_test", PORT, str(secs),
           str(f), json.dumps(per), str(round(f * 1e6 / CLKS_PER_BIT))]
    try:
        q = subprocess.run(cmd, capture_output=True, text=True, timeout=secs + 30)
        r = json.loads(q.stdout.strip().splitlines()[-1])
        r["note"] = ""
    except (subprocess.TimeoutExpired, IndexError, ValueError):
        r = dict(lines=0, bad=0, fails=0, mhz_meas={}, rises=False, note="hang")
    r["pass"] = r.get("pass", False)
    return r


def do_sweep(seeds, rounds, csv_path, secs):
    subprocess.run(["make", "-s", bs.PROGRAM], cwd=ROOT, check=True)
    per = bs.clocks_per_pass()
    tool = subprocess.run(["yosys", "-V"], capture_output=True, text=True).stdout.split()[1]
    new = not os.path.exists(csv_path)
    fh = open(csv_path, "a", newline="")
    w = csv.writer(fh)
    if new:
        w.writerow(["date", "time", "yosys", "seed", "round", "base_mhz", "nextpnr_fmax", "crit",
                    "mhz_pll", "mhz_measured", "lines", "bad_lines", "fails", "result", "note"])
    g = grid()
    for rnd in range(1, rounds + 1):
        order = list(seeds)
        random.Random(rnd).shuffle(order)
        for s in order:
            info = json.load(open(os.path.join(seed_dir(s), "info.json")))
            fails_in_row = 0
            for f, divf, divq in g:
                binf = patched(s, f, divf, divq)
                bs.sh(["iceprog", binf], group="plugdev", capture_output=True)
                r = run_test(secs, per, f)
                meas = r["mhz_meas"]
                m = sum(meas.values()) / len(meas) if meas else 0
                verdict = "PASS" if r["pass"] else "FAIL"
                now = datetime.datetime.now()
                w.writerow([now.date().isoformat(), now.strftime("%H:%M"), tool, s, rnd, BASE_MHZ,
                            info["nextpnr_fmax"], info["crit"], f"{f:.1f}", f"{m:.2f}", r["lines"],
                            r["bad"], r["fails"], verdict, r["note"]])
                fh.flush()
                print(f"round {rnd} seed {s:2d} {f:6.1f} MHz  measured {m:7.2f}  lines {r['lines']}"
                      f"  bad {r['bad']}  fails {r['fails']}  {verdict} {r['note']}", flush=True)
                fails_in_row = 0 if r["pass"] else fails_in_row + 1
                if fails_in_row >= 2:
                    break


def main():
    global BUILD
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["build", "sweep"])
    p.add_argument("--seeds", default="1-16")
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--secs", type=float, default=4)
    p.add_argument("--csv", default=os.path.join(ROOT, "docs", "research", "t5_limits.csv"))
    p.add_argument("--dir", default=BUILD, help="where the placements are built")
    a = p.parse_args()
    BUILD = os.path.abspath(a.dir)
    lo, _, hi = a.seeds.partition("-")
    seeds = list(range(int(lo), int(hi or lo) + 1))
    if a.cmd == "build":
        do_build(seeds)
    else:
        do_sweep(seeds, a.rounds, a.csv, a.secs)


if __name__ == "__main__":
    main()
