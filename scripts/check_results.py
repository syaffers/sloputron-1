#!/usr/bin/env python3
"""CI gate for results.csv (see docs/process.md).

usage: check_results.py [--csv results.csv] [--budget 1216] [--base REV] build/<design>/sweep.json ...

Fails (exit 1) when any of these hold:
  1. budget:   a design uses more logic cells than --budget (default 1216 = 95% of 1280),
               or more BRAMs than 16.
  2. stale:    cells/BRAMs differ from the newest results.csv row for that design
               (they are identical on every platform). Fix: `make report NOTE=...`.
               Fmax is not checked here (D-018): it is printed beside the row it would be
               compared with, and written to the CI job summary. nextpnr's placement, and
               so its Fmax, differs between platforms by up to 5% for the same design.
  3. missing:  the design has no row in results.csv at all.
  4. silent regression: compared with the design's previous row, cells went up, or
               median Fmax fell by more than 2% from the previous row of the same
               platform, and the newest row's `note` is empty.
  5. no row for the change: --base is given, files under rtl/ or board/ changed since
               REV, and results.csv did not.
"""
import argparse, csv, json, os, platform, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from report import host_platform

def main():
    p = argparse.ArgumentParser()
    p.add_argument("rows", nargs="+")
    p.add_argument("--csv", default="results.csv")
    p.add_argument("--budget", type=int, default=1216)
    p.add_argument("--regress-tol", type=float, default=0.02)
    p.add_argument("--base", help="git revision to diff against for rule 5")
    a = p.parse_args()

    hist = {}
    with open(a.csv) as f:
        for r in csv.DictReader(f):
            hist.setdefault(r["design"], []).append(r)

    errors, info = [], []
    for path in a.rows:
        m = json.load(open(path))
        d = m["name"]
        if m["lc"] > a.budget:
            errors.append(f"{d}: {m['lc']} LC exceeds budget {a.budget}")
        if m["ram"] > 16:
            errors.append(f"{d}: {m['ram']} BRAMs exceeds 16")
        rows = hist.get(d)
        if not rows:
            errors.append(f"{d}: no row in {a.csv}; run `make report`")
            continue
        last = rows[-1]
        if int(last["cells"]) != m["lc"] or int(last["brams"]) != m["ram"]:
            errors.append(f"{d}: results.csv says {last['cells']} LC/{last['brams']} BRAM, "
                          f"measured {m['lc']} LC/{m['ram']} BRAM; run `make report`")
        here = host_platform()
        same = [r for r in rows if r.get("platform", "") == here]
        ref = same[-1] if same and same[-1]["cells"] == last["cells"] else last
        f_ref = float(ref["fmax_median"])
        info.append(f"{d}: Fmax median {m['fmax_median']} MHz measured ({here}), "
                    f"{f_ref} in results.csv ({ref.get('platform') or '?'}, "
                    f"{(m['fmax_median'] - f_ref) / f_ref:+.1%}); information only")
        if len(rows) >= 2 and not last["note"].strip():
            prev = rows[-2]
            if int(last["cells"]) > int(prev["cells"]):
                errors.append(f"{d}: cells {prev['cells']} -> {last['cells']} with no note")
            prev_same = [r for r in rows[:-1] if r.get("platform", "") == last.get("platform", "")]
            if prev_same and float(last["fmax_median"]) < (1 - a.regress_tol) * float(prev_same[-1]["fmax_median"]):
                errors.append(f"{d}: Fmax {prev_same[-1]['fmax_median']} -> {last['fmax_median']} "
                              f"({last.get('platform') or '?'}) with no note")
        print(f"{d}: {m['lc']} LC, {m['ram']} BRAM, Fmax {m['fmax_median']} / {m['fmax_worst']} MHz")

    if a.base:
        changed = subprocess.run(["git", "diff", "--name-only", a.base, "HEAD"],
                                 capture_output=True, text=True).stdout.split()
        hw = [c for c in changed if c.startswith(("rtl/", "board/"))]
        if hw and a.csv not in changed:
            errors.append(f"hardware changed since {a.base} ({', '.join(hw[:5])}) "
                          f"but {a.csv} has no new row")

    for i in info:
        print("INFO:", i)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary and info:
        with open(summary, "a") as f:
            f.write("### nextpnr Fmax, information only (D-018)\n\n")
            f.write("".join(f"- {i}\n" for i in info))
    for e in errors:
        print("FAIL:", e)
    sys.exit(1 if errors else 0)

if __name__ == "__main__":
    main()
