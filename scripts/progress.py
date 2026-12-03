#!/usr/bin/env python3
"""The scored core's progress, for the README chart.

  scripts/progress.py add STEP [--note "..."]   append the current core row to docs/progress.csv
  scripts/progress.py plot                      redraw docs/progress-light.svg and -dark.svg
  uv run --with resvg-py scripts/progress.py preview   render both to build/progress-*.png

`add` reads the `core` rows of bench/bench.csv (cells, Fmax) and bench/score.csv (score), so
run `bench/run.py core` and `bench/score.py` first. Its commit column is the current HEAD
plus "+", as in results.csv: the row is committed in the next commit. Add a row whenever a
change moves the scored core; rows that were committed earlier keep their real commit.

`plot` draws three small hand-drawn-style panels (score, clock, cells), one point per row
in commit order. No plotting library: plain SVG, the same output on every machine.
"""
import argparse, base64, csv, datetime, math, os, random, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV = os.path.join(ROOT, "docs", "progress.csv")
COLS = ["date", "commit", "step", "cells", "fmax_median", "fmax_worst", "score", "seeds",
        "toolchain", "platform", "note"]
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def core_row(path):
    with open(path) as f:
        for r in csv.DictReader(f):
            if r["name"] == "core":
                return r
    sys.exit(f"no core row in {path}")


def add(step, note):
    import report  # toolchain() and host_platform(), as for results.csv
    b = core_row(os.path.join(ROOT, "bench", "bench.csv"))
    s = core_row(os.path.join(ROOT, "bench", "score.csv"))
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                          capture_output=True, text=True).stdout.strip()
    row = dict(date=datetime.date.today().isoformat(), commit=head + "+", step=step,
               cells=b["lc"], fmax_median=b["fmax_median"], fmax_worst=b["fmax_worst"],
               score=s[[k for k in s if k.startswith("geomean") or k == "score"][-1]],
               seeds=b["seeds"], toolchain=report.toolchain(), platform=report.host_platform(),
               note=note)
    with open(CSV, "a", newline="") as f:
        csv.DictWriter(f, COLS).writerow(row)
    print(", ".join(f"{k}={row[k]}" for k in COLS[:8]))


# ---- drawing --------------------------------------------------------------------------
# Comic Neue (SIL Open Font License, scripts/fonts/OFL.txt), cut down to ASCII, minus and
# middle dot, is embedded in each SVG so the chart looks the same in every browser.
FONT = "'Comic Neue', 'Comic Sans MS', 'Chalkboard SE', cursive"
FONTS = os.path.join(ROOT, "scripts", "fonts")


def font_face():
    css = []
    for weight, name in ((400, "Regular"), (700, "Bold")):
        with open(os.path.join(FONTS, f"ComicNeue-{name}-subset.woff2"), "rb") as f:
            data = base64.b64encode(f.read()).decode()
        css.append(f"@font-face{{font-family:'Comic Neue';font-weight:{weight};"
                   f"src:url(data:font/woff2;base64,{data}) format('woff2')}}")
    return "<defs><style>" + "".join(css) + "</style></defs>"
THEMES = {
    "light": dict(bg="#ffffff", edge="#d0d7de", fg="#24292f", muted="#57606a",
                  score="#e4572e", clock="#2e86ab", cells="#3a9d5d"),
    "dark":  dict(bg="#0d1117", edge="#30363d", fg="#e6edf3", muted="#8b949e",
                  score="#ff7b5c", clock="#58a6ff", cells="#56d364"),
}
W, H = 960, 340
PW, PH, PTOP, PLEFT = 228, 170, 96, 58          # one panel's plot area


def wobble(pts, rng, amp=1.7, step=5.0):
    """A hand-drawn polyline through pts: each segment cut into short pieces and pushed
    sideways by a smooth random offset."""
    out = []
    f1, f2 = rng.uniform(0.05, 0.09), rng.uniform(0.13, 0.2)
    p1, p2 = rng.uniform(0, 6.3), rng.uniform(0, 6.3)
    dist = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        L = math.hypot(x1 - x0, y1 - y0) or 1.0
        nx, ny = -(y1 - y0) / L, (x1 - x0) / L
        n = max(2, int(L / step))
        for i in range(n + (1 if (x1, y1) == pts[-1] else 0)):
            t = i / n
            d = dist + t * L
            o = amp * (0.65 * math.sin(f1 * d + p1) + 0.35 * math.sin(f2 * d + p2))
            out.append((x0 + (x1 - x0) * t + nx * o, y0 + (y1 - y0) * t + ny * o))
        dist += L
    return "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in out)


def nice_range(vals, ticks=4):
    lo, hi = min(vals), max(vals)
    span = max(hi - lo, abs(hi) * 0.08, 1e-9)
    lo, hi = lo - 0.25 * span, hi + 0.25 * span
    raw = (hi - lo) / ticks
    mag = 10 ** math.floor(math.log10(raw))
    step = min((m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw))
    lo, hi = math.floor(lo / step) * step, math.ceil(hi / step) * step
    return lo, hi, step


def fmt(v, kind):
    if kind == "score":
        return f"{v / 1000:.0f}k" if v >= 10000 else f"{v:,.0f}"
    if kind == "clock":
        return f"{v:.0f}"
    return f"{v:.0f}"


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def arrow(x, y, up, color, rng):
    """A small hand-drawn arrow: up (higher is better) or down (lower is better)."""
    y0, y1 = (y + 2, y - 15) if up else (y - 15, y + 2)
    head = 1 if up else -1
    return (f'<path d="{wobble([(x, y0), (x, y1)], rng, 0.6, 3)}" stroke="{color}" '
            f'stroke-width="2.2" fill="none" stroke-linecap="round"/>'
            f'<path d="M{x - 5},{y1 + 6 * head} L{x},{y1} L{x + 5},{y1 + 6 * head}" '
            f'stroke="{color}" stroke-width="2.2" fill="none" stroke-linecap="round" '
            f'stroke-linejoin="round"/>')


def panel(rows, x0, key, title, sub, kind, unit, th, rng, worst_key=None, up=True):
    c = th[kind]
    vals = [float(r[key]) for r in rows]
    allv = vals + ([float(r[worst_key]) for r in rows] if worst_key else [])
    lo, hi, step = nice_range(allv)
    n = len(rows)
    left, top = x0 + PLEFT, PTOP
    xs = [left + 14 + (PW - 28) * (i / (n - 1) if n > 1 else 0.5) for i in range(n)]
    def y(v):
        return top + PH - (v - lo) / (hi - lo) * PH
    o = []
    o.append(arrow(x0 + 14, 62, up, c, rng))
    o.append(f'<text x="{x0 + 28}" y="62" font-size="20" font-weight="700" '
             f'fill="{th["fg"]}">{esc(title)}</text>')
    o.append(f'<text x="{x0 + 8}" y="80" font-size="12" fill="{th["muted"]}">{esc(sub)}</text>')
    # axes, drawn by hand, overshooting a little
    o.append(f'<path d="{wobble([(left - 3, top - 6), (left, top + PH + 3)], rng, 0.8)}" '
             f'stroke="{th["fg"]}" stroke-width="1.6" fill="none" stroke-linecap="round"/>')
    o.append(f'<path d="{wobble([(left - 4, top + PH), (left + PW + 6, top + PH + 1)], rng, 0.8)}" '
             f'stroke="{th["fg"]}" stroke-width="1.6" fill="none" stroke-linecap="round"/>')
    v = lo
    while v <= hi + 1e-9:
        yy = y(v)
        o.append(f'<line x1="{left - 5}" y1="{yy:.1f}" x2="{left}" y2="{yy:.1f}" '
                 f'stroke="{th["fg"]}" stroke-width="1.2"/>')
        o.append(f'<text x="{left - 9}" y="{yy + 4:.1f}" font-size="12" text-anchor="end" '
                 f'fill="{th["muted"]}">{fmt(v, kind)}</text>')
        v += step
    # x labels: every point if they fit, else every k-th and the last
    k = max(1, math.ceil(n / 9))
    for i, r in enumerate(rows):
        if i % k == 0 or i == n - 1:
            o.append(f'<text x="{xs[i]:.1f}" y="{top + PH + 18}" font-size="12" '
                     f'text-anchor="middle" fill="{th["muted"]}">{esc(r["step"])}</text>')
    o.append(f'<text x="{left}" y="{top + PH + 36}" font-size="11" fill="{th["muted"]}">'
             f'{rows[0]["date"][5:]}</text>')
    o.append(f'<text x="{left + PW}" y="{top + PH + 36}" font-size="11" text-anchor="end" '
             f'fill="{th["muted"]}">{rows[-1]["date"][5:]}</text>')
    if worst_key:
        w = [(xs[i], y(float(r[worst_key]))) for i, r in enumerate(rows)]
        o.append(f'<path d="{wobble(w, rng, 1.0)}" stroke="{c}" stroke-width="1.6" fill="none" '
                 f'stroke-dasharray="5 5" stroke-linecap="round" opacity="0.7"/>')
        wy = max(p[1] for p in w[-2:])           # under the lower of the last two points
        o.append(f'<text x="{w[-1][0] - 4:.1f}" y="{wy + 17:.1f}" font-size="11" '
                 f'text-anchor="end" fill="{th["muted"]}">worst seed</text>')
    pts = [(xs[i], y(vals[i])) for i in range(n)]
    o.append(f'<path d="{wobble(pts, rng)}" stroke="{c}" stroke-width="3" fill="none" '
             f'stroke-linecap="round" stroke-linejoin="round"/>')
    for (px, py) in pts:
        o.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4" fill="{c}" stroke="{th["bg"]}" '
                 f'stroke-width="1.5"/>')
    first, last = vals[0], vals[-1]
    pct = (last / first - 1) * 100
    show = (lambda v: f"{v:,.0f}") if kind != "clock" else (lambda v: f"{v:.1f}")
    rising = vals[-1] >= vals[0]
    def side(p, below):
        """y for a label at point p: below it or above it (away from the line)."""
        return p[1] + 22 if below else p[1] - 11
    # a rising line leaves its first point upwards and reaches its last from below, so the
    # first label goes under the point and the last over it; a falling line the reverse.
    # With the worst-seed line underneath, both go above.
    first_below = rising and not worst_key
    last_below = not rising and not worst_key
    o.append(f'<text x="{pts[0][0] - 6:.1f}" y="{side(pts[0], first_below):.1f}" font-size="13" '
             f'fill="{th["fg"]}">{show(first)}</text>')
    o.append(f'<text x="{pts[-1][0] + 6:.1f}" y="{side(pts[-1], last_below):.1f}" '
             f'font-size="14" text-anchor="end" fill="{c}" font-weight="bold">{show(last)}{unit} '
             f'({"+" if pct >= 0 else "−"}{abs(pct):.0f}%)</text>')
    return "\n".join(o)


def plot():
    with open(CSV) as f:
        rows = list(csv.DictReader(f))
    tools = sorted({(lambda d: f"{d[:4]}-{d[4:6]}-{d[6:]}")(r["toolchain"].split(";")[0]
                  .replace("oss-cad-suite-", "")) for r in rows})
    seeds = sorted({r["seeds"] for r in rows})
    for name, th in THEMES.items():
        rng = random.Random(7)                   # the same wobble every time
        o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
             f'viewBox="0 0 {W} {H}" font-family="{FONT}" role="img" '
             f'aria-label="sloputron-1 progress: score, clock and cells of the scored core">',
             font_face(),
             f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="12" fill="{th["bg"]}" '
             f'stroke="{th["edge"]}"/>',
             f'<text x="24" y="36" font-size="23" font-weight="700" fill="{th["fg"]}">'
             f'sloputron-1: the scored core, step by step</text>']
        specs = [("score", "Score", "iterations/s per 1000 cells", "score", "", None, True),
                 ("fmax_median", "Clock", f"MHz, median of {'/'.join(seeds)} seeds",
                  "clock", " MHz", "fmax_worst", True),
                 ("cells", "Logic cells", "nextpnr, after placement", "cells", "", None, False)]
        for i, (key, title, sub, kind, unit, wk, up) in enumerate(specs):
            o.append(panel(rows, 16 + i * 314, key, title, sub, kind, unit, th, rng, wk, up))
        o.append(f'<text x="{W - 20}" y="{H - 14}" font-size="11" text-anchor="end" '
                 f'fill="{th["muted"]}">OSS CAD Suite {", ".join(tools)} · one point per '
                 f'change · data: docs/progress.csv</text>')
        o.append("</svg>")
        path = os.path.join(ROOT, "docs", f"progress-{name}.svg")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(o) + "\n")
        print("wrote", os.path.relpath(path, ROOT))


def preview():
    """Render the SVGs to PNG with resvg, to look at them before committing. resvg reads
    TTF, not the WOFF2 embedded in the SVG, so it gets the same cut-down font as TTF."""
    import resvg_py
    os.makedirs(os.path.join(ROOT, "build"), exist_ok=True)
    fonts = [os.path.join(FONTS, f"ComicNeue-{w}-subset.ttf") for w in ("Regular", "Bold")]
    for name in THEMES:
        png = resvg_py.svg_to_bytes(svg_path=os.path.join(ROOT, "docs", f"progress-{name}.svg"),
                                    zoom=1.5, font_files=fonts, skip_system_fonts=True)
        out = os.path.join(ROOT, "build", f"progress-{name}.png")
        with open(out, "wb") as f:
            f.write(bytes(png))
        print("wrote", os.path.relpath(out, ROOT))


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("step")
    a.add_argument("--note", default="")
    sub.add_parser("plot")
    sub.add_parser("preview")
    args = p.parse_args()
    if args.cmd == "add":
        add(args.step, args.note)
    elif args.cmd == "plot":
        plot()
    else:
        preview()


if __name__ == "__main__":
    main()
