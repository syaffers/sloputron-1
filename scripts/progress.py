#!/usr/bin/env python3
"""The project's measured history, drawn for the README.

  scripts/progress.py add STEP [--marker TEXT] [--note TEXT] [--date D]   append the scored core's row
  scripts/progress.py plot                                     redraw the four SVGs
  uv run --with resvg-py scripts/progress.py preview           render them to build/*.png

Data (one row per change, never rewritten):
- docs/progress.csv: the scored core. `add` reads the `core` rows of bench/bench.csv and
  bench/score.csv, so run `bench/run.py core` and `bench/score.py` first. Its commit column
  is HEAD plus "+", as in results.csv: the row is committed in the next commit.
- docs/progress_board.csv: the whole CPU on the board, by hand: cells from results.csv and
  the clock measured on the chip (metric `cells` or `limit_mhz`, with its method).

A non-empty `marker` draws a dashed vertical line before that point, labelled with it. Use it
whenever the ISA, the architecture or the way a figure is measured changes, so that a jump
or a dip in a line is never mistaken for an improvement or a regression.

Output: docs/progress-{core,board}-{light,dark}.svg. Plain SVG with the font embedded
(Comic Neue, scripts/fonts), no plotting library, the same on every machine.
"""
import argparse, base64, csv, datetime, math, os, random, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE_CSV = os.path.join(ROOT, "docs", "progress.csv")
BOARD_CSV = os.path.join(ROOT, "docs", "progress_board.csv")
COLS = ["date", "commit", "step", "cells", "fmax_median", "fmax_worst", "score", "seeds",
        "toolchain", "platform", "marker", "note"]
FONTS = os.path.join(ROOT, "scripts", "fonts")
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def core_row(path):
    with open(path) as f:
        for r in csv.DictReader(f):
            if r["name"] == "core":
                return r
    sys.exit(f"no core row in {path}")


def add(step, marker, note, date=None):
    import report  # toolchain() and host_platform(), as for results.csv
    b = core_row(os.path.join(ROOT, "bench", "bench.csv"))
    s = core_row(os.path.join(ROOT, "bench", "score.csv"))
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                          capture_output=True, text=True).stdout.strip()
    row = dict(date=date or datetime.date.today().isoformat(), commit=head + "+", step=step,
               cells=b["lc"], fmax_median=b["fmax_median"], fmax_worst=b["fmax_worst"],
               score=s["geomean_per_klc"], seeds=b["seeds"], toolchain=report.toolchain(),
               platform=report.host_platform(), marker=marker, note=note)
    with open(CORE_CSV, "a", newline="") as f:
        csv.DictWriter(f, COLS).writerow(row)
    print(", ".join(f"{k}={row[k]}" for k in COLS[:8]))


# ---- drawing --------------------------------------------------------------------------
FONT = "'Comic Neue', 'Comic Sans MS', 'Chalkboard SE', cursive"
THEMES = {
    "light": dict(bg="#ffffff", edge="#d0d7de", fg="#24292f", muted="#57606a", mark="#8c959f",
                  score="#e4572e", clock="#2e86ab", cells="#3a9d5d", chip="#8e44ad"),
    "dark":  dict(bg="#0d1117", edge="#30363d", fg="#e6edf3", muted="#8b949e", mark="#6e7681",
                  score="#ff7b5c", clock="#58a6ff", cells="#56d364", chip="#d2a8ff"),
}


def font_face():
    css = []
    for weight, name in ((400, "Regular"), (700, "Bold")):
        with open(os.path.join(FONTS, f"ComicNeue-{name}-subset.woff2"), "rb") as f:
            data = base64.b64encode(f.read()).decode()
        css.append(f"@font-face{{font-family:'Comic Neue';font-weight:{weight};"
                   f"src:url(data:font/woff2;base64,{data}) format('woff2')}}")
    return "<defs><style>" + "".join(css) + "</style></defs>"


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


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
            o = amp * (0.65 * math.sin(f1 * (dist + t * L) + p1)
                       + 0.35 * math.sin(f2 * (dist + t * L) + p2))
            out.append((x0 + (x1 - x0) * t + nx * o, y0 + (y1 - y0) * t + ny * o))
        dist += L
    return "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in out)


def arrow(x, y, up, color, rng):
    """A small hand-drawn arrow: up (higher is better) or down (lower is better)."""
    y0, y1 = (y + 2, y - 15) if up else (y - 15, y + 2)
    h = 1 if up else -1
    return (f'<path d="{wobble([(x, y0), (x, y1)], rng, 0.6, 3)}" stroke="{color}" '
            f'stroke-width="2.2" fill="none" stroke-linecap="round"/>'
            f'<path d="M{x - 5},{y1 + 6 * h} L{x},{y1} L{x + 5},{y1 + 6 * h}" stroke="{color}" '
            f'stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')


def nice_range(vals, ticks=4):
    lo, hi = min(vals), max(vals)
    span = max(hi - lo, abs(hi) * 0.08, 1e-9)
    lo, hi = lo - 0.22 * span, hi + 0.3 * span
    raw = (hi - lo) / ticks
    mag = 10 ** math.floor(math.log10(raw))
    step = min(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    return math.floor(lo / step) * step, math.ceil(hi / step) * step, step


def text(x, y, s, th, size=12, color=None, anchor="start", bold=False):
    a = f' text-anchor="{anchor}"' if anchor != "start" else ""
    b = ' font-weight="700"' if bold else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color or th["muted"]}"'
            f'{a}{b}>{esc(s)}</text>')


def xs_for(n, left, width):
    return [left + 24 + (width - 48) * (i / (n - 1) if n > 1 else 0.5) for i in range(n)]


def markers(rows, xs, top, height, th, labels, rng):
    """Dashed vertical lines between points where a row has a marker; labels optional."""
    o, last_x, level = [], -1e9, 0
    for i, r in enumerate(rows):
        if i == 0 or not r.get("marker"):
            continue
        x = (xs[i - 1] + xs[i]) / 2
        o.append(f'<path d="{wobble([(x, top - 4), (x, top + height)], rng, 0.7)}" '
                 f'stroke="{th["mark"]}" stroke-width="1.4" stroke-dasharray="6 5" fill="none"/>')
        if labels:
            level = level + 1 if x - last_x < 150 else 0
            o.append(text(x + 5, top + 8 + 14 * (level % 2), r["marker"], th, 11.5, th["mark"]))
            last_x = x
    return o


def panel(rows, key, box, title, sub, color, up, th, rng, unit="", worst=None, fmt=None,
          mark_labels=True, value_labels=True):
    """One plot. box = (x, y, width, plot_height): the title sits at the top, the plot
    below it, the step labels and dates under the plot."""
    bx, by, bw, ph = box
    fmt = fmt or (lambda v: f"{v:,.0f}" if v == int(v) else f"{v:,.1f}")
    left, top, pw = bx + 62, by + 52, bw - 62 - 90
    vals = [float(r[key]) for r in rows]
    wv = [float(r[worst]) for r in rows] if worst else []
    lo, hi, step = nice_range(vals + wv)
    xs = xs_for(len(rows), left, pw)
    y = lambda v: top + ph - (v - lo) / (hi - lo) * ph
    o = [arrow(bx + 12, by + 20, up, color, rng),
         text(bx + 26, by + 20, title, th, 19, th["fg"], bold=True),
         text(bx + 26, by + 38, sub, th, 12)]
    o.append(f'<path d="{wobble([(left - 3, top - 8), (left, top + ph + 3)], rng, 0.8)}" '
             f'stroke="{th["fg"]}" stroke-width="1.5" fill="none" stroke-linecap="round"/>')
    o.append(f'<path d="{wobble([(left - 4, top + ph), (left + pw + 4, top + ph + 1)], rng, 0.8)}" '
             f'stroke="{th["fg"]}" stroke-width="1.5" fill="none" stroke-linecap="round"/>')
    v = lo
    while v <= hi + 1e-9:
        o.append(f'<line x1="{left - 5}" y1="{y(v):.1f}" x2="{left}" y2="{y(v):.1f}" '
                 f'stroke="{th["fg"]}" stroke-width="1.2"/>')
        o.append(text(left - 9, y(v) + 4, f"{v / 1000:.0f}k" if hi >= 10000 else f"{v:g}", th,
                      11.5, anchor="end"))
        v += step
    o += markers(rows, xs, top, ph, th, mark_labels, rng)
    prev = None
    # step names; the date when it changes. When the points are too close for the names,
    # every other name drops a line, and the dates go below both lines.
    # A date too close to the last one drawn is left out.
    crowded = len(xs) > 1 and xs[1] - xs[0] < 46
    last_x = -1e9
    for i, r in enumerate(rows):
        o.append(text(xs[i], top + ph + 17 + (13 * (i % 2) if crowded else 0), r["step"], th, 12,
                      th["fg"], "middle"))
        if r["date"] != prev and xs[i] - last_x >= 40:
            o.append(text(xs[i], top + ph + (45 if crowded else 32), r["date"][5:], th, 10.5,
                          anchor="middle"))
            last_x = xs[i]
        prev = r["date"]
    if worst:
        w = [(xs[i], y(v)) for i, v in enumerate(wv)]
        o.append(f'<path d="{wobble(w, rng, 1.0)}" stroke="{color}" stroke-width="1.6" '
                 f'fill="none" stroke-dasharray="5 5" stroke-linecap="round" opacity="0.65"/>')
        o.append(text((w[-2][0] + w[-1][0]) / 2 if len(w) > 1 else w[-1][0],
                      max(w[-2:], key=lambda p: p[1])[1] + 17, "worst seed", th, 11,
                      anchor="middle"))
    pts = [(xs[i], y(v)) for i, v in enumerate(vals)]
    o.append(f'<path d="{wobble(pts, rng)}" stroke="{color}" stroke-width="3" fill="none" '
             f'stroke-linecap="round" stroke-linejoin="round"/>')
    for i, (px, py) in enumerate(pts):
        o.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4" fill="{color}" stroke="{th["bg"]}" '
                 f'stroke-width="1.5"/>')
        if not value_labels or i == len(pts) - 1:
            continue
        # above the point unless the point is a dip between its neighbours
        nb = [pts[j][1] for j in (i - 1, i + 1) if 0 <= j < len(pts)]
        below = (all(py > q + 1 for q in nb) if nb else False) and py + 19 < top + ph - 4
        o.append(text(px, py + 19 if below else py - 10, fmt(vals[i]), th, 11.5, th["fg"], "middle"))
    pct = (vals[-1] / vals[0] - 1) * 100
    o.append(text(pts[-1][0] + 9, pts[-1][1] - 2, f"{fmt(vals[-1])}{unit}", th, 14, color,
                  bold=True))
    o.append(text(pts[-1][0] + 9, pts[-1][1] + 13,
                  f"{'+' if pct >= 0 else '−'}{abs(pct):.0f}% since {rows[0]['step']}", th, 11))
    return "\n".join(o)


def svg(w, h, th, title, label, body, foot):
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'font-family="{FONT}" role="img" aria-label="{esc(label)}">', font_face(),
        f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="12" fill="{th["bg"]}" '
        f'stroke="{th["edge"]}"/>',
        text(24, 38, title, th, 23, th["fg"], bold=True), body,
        text(w - 20, h - 14, foot, th, 11, anchor="end"), "</svg>"]) + "\n"


def tools(rows):
    ds = sorted({r["toolchain"].split(";")[0].replace("oss-cad-suite-", "") for r in rows
                 if r.get("toolchain")})
    return ", ".join(f"{d[:4]}-{d[4:6]}-{d[6:]}" for d in ds)


def plot():
    with open(CORE_CSV) as f:
        core = list(csv.DictReader(f))
    with open(BOARD_CSV) as f:
        board = list(csv.DictReader(f))
    cells_b = [r for r in board if r["metric"] == "cells"]
    chip = [r for r in board if r["metric"] == "limit_mhz"]
    seeds = "/".join(sorted({r["seeds"] for r in core}))
    W, PH = 960, 120
    for name, th in THEMES.items():
        rng = random.Random(7)                   # the same wobble every time
        stride = 52 + PH + 46
        body = "\n".join([
            panel(core, "score", (16, 56, W - 32, PH), "Score",
                  "benchmark iterations/s per 1000 cells, geometric mean of 4 kernels (D-002)",
                  th["score"], True, th, rng),
            panel(core, "fmax_median", (16, 56 + stride, W - 32, PH), "Clock",
                  f"MHz, nextpnr, median of {seeds} seeds; dashed: the worst seed",
                  th["clock"], True, th, rng, " MHz", "fmax_worst", lambda v: f"{v:.1f}",
                  mark_labels=False),
            panel(core, "cells", (16, 56 + 2 * stride, W - 32, PH), "Logic cells",
                  "the scored core, nextpnr after placement", th["cells"], False, th, rng,
                  mark_labels=False)])
        H = 56 + 3 * stride + 30
        out = svg(W, H, th, "sloputron-1: the scored core, step by step",
                  "Score, clock and cells of the scored core, every change since Phase 3", body,
                  f"OSS CAD Suite {tools(core)} · dashed lines: a change of ISA or of what is "
                  f"measured · data: docs/progress.csv")
        write(f"progress-core-{name}.svg", out)

        rng = random.Random(11)
        half = (W - 48) // 2
        body = "\n".join([
            panel(chip, "value", (16, 56, half, PH + 30), "Clock on the chip",
                  "MHz the CPU really runs, PLL sweep", th["chip"], True, th, rng, " MHz"),
            panel(cells_b, "value", (32 + half, 56, half, PH + 30), "Logic cells, whole CPU",
                  "core, ROM, RAM, UART, LEDs (of 1,280)", th["cells"], False, th, rng)])
        H = 56 + 52 + PH + 30 + 46 + 30
        out = svg(W, H, th, "sloputron-1 on the iCEstick", "Measured clock limit and cells of "
                  "the whole CPU on the board", body,
                  "clock: all 3 builds pass, then (T5) median of 16 placements · "
                  "cells: nextpnr, 16 seeds · data: docs/progress_board.csv")
        write(f"progress-board-{name}.svg", out)


def write(fname, s):
    path = os.path.join(ROOT, "docs", fname)
    with open(path, "w", encoding="utf-8") as f:
        f.write(s)
    print("wrote", os.path.relpath(path, ROOT))


def preview():
    """Render the SVGs to PNG with resvg, to look at them before committing. resvg reads
    TTF, not the WOFF2 embedded in the SVG, so it gets the same cut-down font as TTF."""
    import resvg_py
    os.makedirs(os.path.join(ROOT, "build"), exist_ok=True)
    fonts = [os.path.join(FONTS, f"ComicNeue-{w}-subset.ttf") for w in ("Regular", "Bold")]
    for fig in ("core", "board"):
        for name in THEMES:
            png = resvg_py.svg_to_bytes(
                svg_path=os.path.join(ROOT, "docs", f"progress-{fig}-{name}.svg"), zoom=1.5,
                font_files=fonts, skip_system_fonts=True)
            out = os.path.join(ROOT, "build", f"progress-{fig}-{name}.png")
            with open(out, "wb") as f:
                f.write(bytes(png))
            print("wrote", os.path.relpath(out, ROOT))


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("step")
    a.add_argument("--marker", default="", help="a change of ISA, architecture or method")
    a.add_argument("--note", default="")
    a.add_argument("--date", help="the day it was measured, if not today (YYYY-MM-DD)")
    sub.add_parser("plot")
    sub.add_parser("preview")
    args = p.parse_args()
    if args.cmd == "add":
        add(args.step, args.marker, args.note, args.date)
    elif args.cmd == "plot":
        plot()
    else:
        preview()


if __name__ == "__main__":
    main()
