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

# theorem -> (wrapper module, prove depth, cover depth beyond STARTUP)
THEOREMS = {
    "t1": ("t1_schedule", 8, 12),
}

# Planted leaks: (theorem it must break, description, [(old, new), ...] applied to f1_core.sv)
LEAKS = {
    "L4": ("t1", "data-dependent stall: the thread counter waits one clock after a load from I/O",
           [("        th  <= thn;\n", "        th  <= (dre && daddr[11]) ? th : thn;\n")]),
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
read_slang -D FORMAL {defs}--top {top} -G STARTUP={startup} isa_pkg.sv f1_core.sv f1_pair.svh {top}.sv
read_verilog -overwrite ice40_prims.v
hierarchy -top {top}
proc
flatten
delete t:$meminit_v2 t:$meminit
prep -top {top}

[files]
{root}/rtl/core/isa_pkg.sv
f1_core.sv
{formal}/f1_pair.svh
{formal}/{top}.sv
{formal}/ice40_prims.v
"""


def run(thm, leak=None, startup=16, mode="prove"):
    top, depth, cextra = THEOREMS[thm]
    job = f"{thm}_{leak or 'core'}_s{startup}_{mode}"
    work = os.path.join(ROOT, "build", "formal", job)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    src = open(os.path.join(ROOT, "rtl/core/f1_core.sv")).read()
    if leak:
        for old, new in LEAKS[leak][2]:
            n = src.count(old)
            if n != 1:
                sys.exit(f"{leak}: patch matches {n} times, expected 1: {old!r}")
            src = src.replace(old, new)
    open(os.path.join(work, "f1_core.sv"), "w").write(src)
    open(os.path.join(work, f"{top}.sby"), "w").write(SBY.format(
        top=top, defs='-D NO_HELPERS ' if leak else '', depth=depth, cdepth=startup + cextra, startup=startup, root=ROOT, formal=FORMAL))
    t = time.time()
    p = subprocess.run(["sby", "-f", f"{top}.sby", mode], cwd=work, capture_output=True, text=True)
    status = "PASS" if "DONE (PASS" in p.stdout else "FAIL" if "DONE (FAIL" in p.stdout else "ERROR"
    why = [l.split("summary: ")[1] for l in p.stdout.splitlines()
           if "summary:" in l and ("failed" in l or "unreached" in l or "reached cover" in l)]
    if status == "ERROR":
        why = [l for l in p.stdout.splitlines() if "ERROR" in l or "rror" in l][-5:]
    return status, time.time() - t, why, work


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("thm", nargs="?", choices=sorted(THEOREMS))
    ap.add_argument("--leak", choices=sorted(LEAKS))
    ap.add_argument("--leaks", action="store_true")
    ap.add_argument("--startup", type=int, default=16)
    ap.add_argument("--mode", default="prove", choices=["prove", "cover", "bmc"])
    a = ap.parse_args()
    if a.leaks:
        # a leak must give a real counterexample: bounded check past the start-up hold
        jobs = [(LEAKS[l][0], l, "bmc", "FAIL") for l in sorted(LEAKS)]
    elif a.thm:
        jobs = [(a.thm, a.leak, a.mode, None)]
    else:
        jobs = [(t, None, m, "PASS") for t in sorted(THEOREMS) for m in ("prove", "cover")]
    bad = 0
    for thm, leak, mode, want in jobs:
        status, secs, why, work = run(thm, leak, a.startup, mode)
        ok = want is None or status == want
        bad += not ok
        print(f"{thm:4s} {leak or 'core':5s} {mode:5s} STARTUP={a.startup:<5d} {status:5s} {secs:6.1f} s"
              f"{'' if ok else '  UNEXPECTED (want ' + want + ')'}  {work}")
        for w in why[:6]:
            print("      ", w)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
