#!/usr/bin/env python3
"""T1 proofs (docs/research/t1_theorem.md) with SymbiYosys, and the planted leaks.

  formal/run.py                 every theorem, unmodified core: must PASS
  formal/run.py --leaks         every planted leak: each must FAIL its theorem with a real
                                counterexample (bounded check from t = 0, past the start-up hold)
  formal/run.py t1 [--leak L4] [--startup 1024] [--mode cover]

Each run copies rtl/core/f1_core.sv into build/formal/<job>/, applies the leak's text patch if
one is given (the patch must match exactly once), writes the .sby file and runs it.
"""
import argparse, os, re, shutil, subprocess, sys, time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FORMAL = os.path.join(ROOT, "formal")

# theorem -> (wrapper module, prove depth, cover depth beyond STARTUP, -G parameters,
#             flip-flops without an initial value: free, or the iCE40's configured 0)
THEOREMS = {
    "t1": ("t1_schedule", 8, 12, "", "free"),
    "t2": ("t2_continuity", 8, 14, "", "free"),
    **{f"t3j{j}": ("t3_isolation", 8, 12, f"-G J={j} ", "zero") for j in range(4)},
}

# Planted leaks: (theorems it must break, description, [(old, new), ...] applied to f1_core.sv).
# "t3" means Theorem 3 for every thread j. A patch list may be a function of j, so that the
# leak reaches the thread the theorem watches.
LEAKS = {
    "L4": ("t1 t3", "data-dependent stall: the thread counter waits one clock after a load from I/O",
           [("        th  <= thn;\n", "        th  <= (dre && daddr[11]) ? th : thn;\n")]),
    "L1": ("t3", "the skip flag K (step 2c) in one flip-flop shared by all threads, not beside each PC",
           [("    logic [TB-1:0] th = '0;\n", "    logic [TB-1:0] th = '0;\n    logic skf = 1'b0;\n"),
            ("pc0 = q[10:0] + 11'(q[12]);", "pc0 = q[10:0] + 11'(skf);"),
            ("pc1 <= q[10:0] + {9'd0, q[12], !q[12]};", "pc1 <= q[10:0] + {9'd0, skf, !skf};"),
            ("always_ff @(posedge clk) if (g2) pcm[th2] <= {skn, cfn, pcn};",
             "always_ff @(posedge clk) if (g2) pcm[th2] <= {skn, cfn, pcn};\n"
             "    always_ff @(posedge clk) if (g2) skf <= skn;")]),
    "L2": ("t3", "the carry flag in one flip-flop shared by all threads, not beside each PC",
           [("    logic [TB-1:0] th = '0;\n", "    logic [TB-1:0] th = '0;\n    logic cshared = 1'b0;\n"),
            ("        cf1 <= q[11];\n", "        cf1 <= cshared;\n"),
            ("always_ff @(posedge clk) if (g2) pcm[th2] <= {skn, cfn, pcn};",
             "always_ff @(posedge clk) if (g2) pcm[th2] <= {skn, cfn, pcn};\n"
             "    always_ff @(posedge clk) if (g2) cshared <= cfn;")]),
    "L3": ("t3", "register-file aliasing: thread j+1's writes to r15 land in thread j's r15",
           lambda j: [(f"r{f}[{{th3, rd3}}] <= wd;",
                       f"r{f}[(th3 == 2'd{(j + 1) % 4} && rd3 == 4'd15) ? 6'd{16 * j + 15} : {{th3, rd3}}] <= wd;")
                      for f in ("fa", "fb")]),
    "L5": ("t3", "forwarding that ignores the thread: S1 takes S3's result when the register numbers match",
           [("    logic [15:0]   y3;\n    logic          we3, ld3;\n    logic [3:0]    rd3;\n", ""),
            ("    logic [TB-1:0] th = '0;\n",
             "    logic [TB-1:0] th = '0;\n    logic [15:0] y3;\n    logic we3, ld3;\n    logic [3:0] rd3;\n"),
            ("xd    <= rfa[{th1, insn[11:8]}];",
             "xd    <= (we3 && g3 && rd3 == insn[11:8]) ? y3 : rfa[{th1, insn[11:8]}];")]),
    "L6": ("t2", "the next PC skips one instruction when another thread stored on the clock before",
           [("    logic [TB-1:0] th = '0;\n",
             "    logic [TB-1:0] th = '0;\n    logic st_o = 1'b0;\n    always_ff @(posedge clk) st_o <= dwe;\n"),
            ("pcm[th2] <= {skn, cfn, pcn};", "pcm[th2] <= {skn, cfn, pcn + 11'(st_o)};")]),
    "L8": ("t2", "the PC memory is written during the start-up hold (the write is not gated by g2)",
           [("always_ff @(posedge clk) if (g2) pcm[th2] <= {skn, cfn, pcn};",
             "always_ff @(posedge clk) pcm[th2] <= {skn, cfn, pcn};")]),
    "L7": ("t1", "data-dependent retirement: an instruction is dropped when a load is in S2",
           [("        g0 <= go;\n", "        g0 <= go & !dre;\n")]),
}

SBY = """[tasks]
prove
cover
bmc

[options]
prove: mode prove
prove: depth {depth}
cover: mode cover
cover: depth {cdepth}
bmc: mode bmc
bmc: depth {cdepth}

[engines]
smtbmc yices

[script]
plugin -i slang
read_slang -D FORMAL {defs}--top {top} {params}-G STARTUP={startup} isa_pkg.sv f1_core.sv f1_pair.svh {top}.sv
read_verilog -overwrite ice40_prims.v
hierarchy -top {top}
proc
flatten
delete t:$meminit_v2 t:$meminit
prep -top {top}
{ffinit}
[files]
{root}/rtl/core/isa_pkg.sv
f1_core.sv
{formal}/f1_pair.svh
{formal}/{top}.sv
{formal}/ice40_prims.v
"""


def run(thm, leak=None, startup=16, mode="prove"):
    top, depth, cextra, params, ff = THEOREMS[thm]
    job = f"{thm}_{leak or 'core'}_s{startup}_{mode}"
    work = os.path.join(ROOT, "build", "formal", job)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    src = open(os.path.join(ROOT, "rtl/core/f1_core.sv")).read()
    if leak:
        patches = LEAKS[leak][2]
        if callable(patches):
            patches = patches(int(thm[3]) if thm.startswith("t3j") else 0)
        for old, new in patches:
            n = src.count(old)
            if n != 1:
                sys.exit(f"{leak}: patch matches {n} times, expected 1: {old!r}")
            src = src.replace(old, new)
    open(os.path.join(work, "f1_core.sv"), "w").write(src)
    open(os.path.join(work, f"{top}.sby"), "w").write(SBY.format(
        params=params, ffinit='setundef -zero -init\n' if ff == 'zero' else '', top=top, defs='-D NO_HELPERS ' if leak else '', depth=depth, cdepth=startup + cextra, startup=startup, root=ROOT, formal=FORMAL))
    t = time.time()
    p = subprocess.run(["sby", "-f", f"{top}.sby", mode], cwd=work, capture_output=True, text=True)
    status = "PASS" if "DONE (PASS" in p.stdout else "FAIL" if "DONE (FAIL" in p.stdout else "ERROR"
    why = [l.split("summary: ")[1] for l in p.stdout.splitlines()
           if "summary:" in l and ("failed" in l or "unreached" in l)]
    if mode == "cover":   # the summary truncates the list of reached covers; the log does not
        hit = {}
        for l in p.stdout.splitlines():
            m = re.search(r"Reached cover statement in step (\d+) at \w+: (\S+)", l)
            if m:
                hit.setdefault(int(m.group(1)), []).append(m.group(2))
        why += [f"reached at step {k}: {' '.join(v)}" for k, v in sorted(hit.items())]
    if status == "ERROR":
        why = [l for l in p.stdout.splitlines() if "ERROR" in l or "rror" in l][-5:]
    return status, time.time() - t, why, work


def structure():
    """C2 is stated one clock ahead of the premises (t <= T against t < T). SymbiYosys checks
    "premises up to t => conclusion at t", which implies the stated form only if the C2
    outputs do not depend combinationally on the inputs at t. Check that on the netlist,
    and that the check sees the two outputs that do (rd_wdata and mem_rdata pass drd)."""
    work = os.path.join(ROOT, "build", "formal", "structure")
    os.makedirs(work, exist_ok=True)
    js = os.path.join(work, "core.json")
    subprocess.run(["yosys", "-q", "-m", "slang", "-p",
                    f"read_slang {ROOT}/rtl/core/isa_pkg.sv {ROOT}/rtl/core/f1_core.sv --top f1_core; "
                    f"read_verilog -overwrite {FORMAL}/ice40_prims.v; hierarchy -top f1_core; proc; "
                    f"flatten; prep -top f1_core; write_json {js}"], check=True)
    import json
    m = json.load(open(js))["modules"]["f1_core"]
    drv = {}
    for x in m["cells"].values():
        d = x["port_directions"]
        seq = "ff" in x["type"] or x["type"].startswith("$mem")
        ins = [b for p, bits in x["connections"].items() if d.get(p) == "input" for b in bits
               if isinstance(b, int)]
        for p, bits in x["connections"].items():
            if d.get(p) == "output":
                for b in bits:
                    if isinstance(b, int):
                        drv[b] = [] if seq else ins

    def cone(port):
        seen, st = set(), [b for b in m["ports"][port]["bits"] if isinstance(b, int)]
        while st:
            b = st.pop()
            if b not in seen:
                seen.add(b)
                st.extend(drv.get(b, []))
        return seen
    inputs = set(b for p in ("insn", "drd", "run") for b in m["ports"][p]["bits"] if isinstance(b, int))
    c2 = {p: bool(cone(p) & inputs) for p in ("iaddr", "daddr", "dre", "dwe", "dwa", "dwd")}
    pos = {p: bool(cone(p) & inputs) for p in ("rvfi_rd_wdata", "rvfi_mem_rdata")}
    ok = not any(c2.values()) and all(pos.values())
    print(f"C2 outputs independent of same-clock inputs: {'PASS' if ok else 'FAIL'}  "
          f"(C2 outputs with a path: {[p for p, v in c2.items() if v] or 'none'}; "
          f"control, drd passes to: {[p for p, v in pos.items() if v]})")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("thm", nargs="?", choices=sorted(THEOREMS))
    ap.add_argument("--leak", choices=sorted(LEAKS))
    ap.add_argument("--leaks", action="store_true")
    ap.add_argument("--startup", type=int, default=16)
    ap.add_argument("--mode", default="prove", choices=["prove", "cover", "bmc"])
    ap.add_argument("-j", "--jobs", type=int, default=1, help="SymbiYosys runs in parallel")
    a = ap.parse_args()
    if a.leaks:
        # a leak must give a real counterexample: bounded check past the start-up hold
        jobs = [(t, l, "bmc", "FAIL") for l in sorted(LEAKS) for t in LEAKS[l][0].split()
                for t in ([f"t3j{j}" for j in range(4)] if t == "t3" else [t])]
    elif a.thm:
        jobs = [(a.thm, a.leak, a.mode, None)]
    else:
        jobs = [(t, None, m, "PASS") for t in sorted(THEOREMS) for m in ("prove", "cover")]
    bad = 0
    if not a.leaks and not a.thm:
        bad += not structure()
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(a.jobs) as ex:
        res = list(ex.map(lambda jb: run(jb[0], jb[1], a.startup, jb[2]), jobs))
    for (thm, leak, mode, want), (status, secs, why, work) in zip(jobs, res):
        ok = want is None or status == want
        bad += not ok
        print(f"{thm:4s} {leak or 'core':5s} {mode:5s} STARTUP={a.startup:<5d} {status:5s} {secs:6.1f} s"
              f"{'' if ok else '  UNEXPECTED (want ' + want + ')'}  {work}")
        for w in why[:16]:
            print("      ", w)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
