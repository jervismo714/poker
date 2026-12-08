"""Write runs/dashboard.html from the training log every few seconds (stdlib only).

    python3 scripts/monitor.py            # loop
    python3 scripts/monitor.py --once
"""

from __future__ import annotations

import html
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

RUNS = Path(__file__).resolve().parent.parent / "runs"
CAP = 4_500_000
INTERVAL = 15
ROUND = re.compile(r"^\s*([\d.]+) min\s+([\d,]+) iters\s+([\d,]+) infosets")


def sh(*cmd: str) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def read(name: str, default: str = "") -> str:
    path = RUNS / name
    return path.read_text(errors="replace") if path.exists() else default


def rounds() -> list[tuple[float, int, int]]:
    """(minutes, iterations, infosets) for the latest run in the log."""
    out: list[tuple[float, int, int]] = []
    for line in read("train3.log").splitlines():
        if line.startswith("resumed from"):
            out = []
        if m := ROUND.match(line):
            out.append((float(m[1]), int(m[2].replace(",", "")), int(m[3].replace(",", ""))))
    return out


def trainer_pid() -> int | None:
    try:
        pid = int(read("train.pid"))
        os.kill(pid, 0)
        return pid
    except (ValueError, OSError):
        return None


def memory_gb(pid: int | None) -> float:
    """Resident memory of the trainer and its workers (shared pages counted more than once)."""
    if pid is None:
        return 0.0
    total = 0
    for line in sh("ps", "-axo", "pid=,ppid=,rss=").splitlines():
        p, parent, rss = map(int, line.split())
        if pid in (p, parent):
            total += rss
    return total / 1024 / 1024


def duration(minutes: float) -> str:
    h, m = divmod(int(minutes), 60)
    return f"{h} h {m:02d} min" if h else f"{m} min"


def chart(title: str, points: list[tuple[float, float]], fmt) -> str:
    if len(points) < 2:
        return f'<section><h2>{title}</h2><p class="empty">Appears after the first two readings (about 5 minutes).</p></section>'
    w, h, left, bottom = 640, 190, 58, 22
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    x0, x1, top = min(xs), max(xs), max(ys) * 1.08 or 1

    def pos(x: float, y: float) -> tuple[float, float]:
        return left + (x - x0) / ((x1 - x0) or 1) * (w - left - 10), 8 + (1 - y / top) * (h - bottom - 8)

    grid = "".join(
        f'<line class="grid" x1="{left}" x2="{w - 10}" y1="{pos(x0, v)[1]:.1f}" y2="{pos(x0, v)[1]:.1f}"/>'
        f'<text x="{left - 8}" y="{pos(x0, v)[1] + 4:.1f}" text-anchor="end">{fmt(v)}</text>'
        for v in (0, top / 2, top))
    line = " ".join(f"{a:.1f},{b:.1f}" for a, b in (pos(x, y) for x, y in points))
    hits = "".join(
        f'<circle class="hit" cx="{pos(x, y)[0]:.1f}" cy="{pos(x, y)[1]:.1f}" r="6">'
        f"<title>{duration(x)}: {fmt(y)}</title></circle>" for x, y in points)
    end_x, end_y = pos(*points[-1])
    return (f'<section><h2>{title}</h2><svg viewBox="0 0 {w} {h}" role="img" aria-label="{title}">{grid}'
            f'<polyline points="{line}"/><circle class="end" cx="{end_x:.1f}" cy="{end_y:.1f}" r="4"/>{hits}'
            f'<text x="{left}" y="{h - 4}">{duration(x0)}</text>'
            f'<text x="{w - 10}" y="{h - 4}" text-anchor="end">{duration(x1)} into the run</text></svg></section>')


def strength(table: str, rows: list[dict]) -> str:
    """Score against one table (bb/100 with 95% error bars) over this run's iterations."""
    title = f"Strength against {table}: big blinds won per 100 hands"
    rows = [r for r in rows if r["table"] == table]
    if not rows:
        return f'<section><h2>{title}</h2><p class="empty">No score yet.</p></section>'
    w, h, left, bottom = 640, 200, 58, 22
    lows = [r["mean"] - 1.96 * r["se"] for r in rows]
    highs = [r["mean"] + 1.96 * r["se"] for r in rows]
    pad = (max(highs) - min(lows)) * 0.12 or 1
    y0, y1 = min(lows) - pad, max(highs) + pad
    x1 = max(r["iterations"] for r in rows) or 1

    def x(v: float) -> float:
        return left + 8 + v / x1 * (w - left - 26)

    def y(v: float) -> float:
        return 8 + (y1 - v) / (y1 - y0) * (h - bottom - 8)

    ticks = [y0 + pad, (y0 + y1) / 2, y1 - pad] + ([0] if y0 < 0 < y1 else [])
    grid = "".join(
        f'<line class="{"zero" if v == 0 else "grid"}" x1="{left}" x2="{w - 10}" y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
        f'<text x="{left - 8}" y="{y(v) + 4:.1f}" text-anchor="end">{v:+.0f}</text>' for v in ticks)
    line = " ".join(f"{x(r['iterations']):.1f},{y(r['mean']):.1f}" for r in rows)
    marks = ""
    for r, low, high in zip(rows, lows, highs):
        cx = x(r["iterations"])
        tip = (f"{r['iterations']:,} iterations: {r['mean']:+.0f} (95% range {low:+.0f} to {high:+.0f}), "
               f"{time.strftime('%H:%M', time.localtime(r['at']))}")
        marks += (f'<path class="err" d="M{cx:.1f} {y(high):.1f}V{y(low):.1f}M{cx - 4:.1f} {y(high):.1f}h8'
                  f'M{cx - 4:.1f} {y(low):.1f}h8"/><circle class="end" cx="{cx:.1f}" cy="{y(r["mean"]):.1f}" r="5">'
                  f"<title>{tip}</title></circle>")
    latest = rows[-1]
    return (f'<section><h2>{title}</h2><p>Latest {latest["mean"]:+.0f} ± {1.96 * latest["se"]:.0f}. Higher is better; '
            f"above 0 means winning. Overlapping bars mean no clear change.</p>"
            f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{title}">{grid}<polyline points="{line}"/>{marks}'
            f'<text x="{left}" y="{h - 4}">start of run</text>'
            f'<text x="{w - 10}" y="{h - 4}" text-anchor="end">{max(r["iterations"] for r in rows):,} iterations this run</text></svg></section>')


LOSING, WINNING = -150.0, 50.0  # bb/100 against 2 tight players that score 0 and 100
FOLDING = -50.0  # folding every hand at a 3-player table loses the blinds: 50 bb/100


def points(bb: float) -> float:
    return min(max((bb - LOSING) / (WINNING - LOSING) * 100, 0.0), 100.0)


def score_range(row: dict) -> tuple[float, float, float]:
    """(score, low, high) from a result against 2 TAG and its 95% interval."""
    return (points(row["mean"]), points(row["mean"] - 1.96 * row["se"]), points(row["mean"] + 1.96 * row["se"]))


def score_card(rows: list[dict]) -> str:
    explain = (f"0 = losing {-LOSING:.0f} or more big blinds per 100 hands to 2 tight players (about where this run "
               f"started). 100 = winning {WINNING:.0f} or more. Folding every hand would score {points(FOLDING):.0f}, "
               "so anything below that is worse than never playing.")
    if not rows:
        return f'<section><h2>Strength score (0 to 100)</h2><p>{explain}</p><p>No score yet.</p></section>'
    score, low, high = score_range(rows[-1])
    w, h, left, bottom = 640, 220, 58, 22
    x1 = max(r["iterations"] for r in rows) or 1

    def x(v: float) -> float:
        return left + 8 + v / x1 * (w - left - 26)

    def y(v: float) -> float:
        return 8 + (100 - v) / 100 * (h - bottom - 8)

    grid = "".join(
        f'<line class="grid" x1="{left}" x2="{w - 10}" y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
        f'<text x="{left - 8}" y="{y(v) + 4:.1f}" text-anchor="end">{v}</text>' for v in (0, 25, 75, 100))
    grid += (f'<line class="zero" x1="{left}" x2="{w - 10}" y1="{y(points(FOLDING)):.1f}" y2="{y(points(FOLDING)):.1f}"/>'
             f'<text x="{w - 10}" y="{y(points(FOLDING)) - 5:.1f}" text-anchor="end">always folding</text>')
    line, marks = [], ""
    for r in rows:
        s, lo, hi = score_range(r)
        cx = x(r["iterations"])
        line.append(f"{cx:.1f},{y(s):.1f}")
        marks += (f'<path class="err" d="M{cx:.1f} {y(hi):.1f}V{y(lo):.1f}M{cx - 4:.1f} {y(hi):.1f}h8'
                  f'M{cx - 4:.1f} {y(lo):.1f}h8"/><circle class="end" cx="{cx:.1f}" cy="{y(s):.1f}" r="5">'
                  f"<title>Score {s:.0f} (range {lo:.0f} to {hi:.0f}) at "
                  f"{time.strftime('%H:%M', time.localtime(r['at']))}, {r['iterations']:,} iterations</title></circle>")
    return (f'<section><h2>Strength score (0 to 100)</h2><div class="score">{score:.0f}'
            f"<small> range {low:.0f} to {high:.0f}</small></div><p>{explain}</p>"
            f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Strength score over iterations">{grid}'
            f'<polyline points="{" ".join(line)}"/>{marks}<text x="{left}" y="{h - 4}">start of run</text>'
            f'<text x="{w - 10}" y="{h - 4}" text-anchor="end">{max(r["iterations"] for r in rows):,} iterations this run</text></svg></section>')


def tile(label: str, value: str, note: str = "") -> str:
    return f'<div class="tile"><span>{label}</span><strong>{value}</strong><small>{note}</small></div>'


STYLE = """
:root{color-scheme:light dark;--bg:#f9f9f7;--card:#fcfcfb;--ink:#0b0b0b;--muted:#52514e;--grid:#e1e0d9;--line:#2a78d6}
@media (prefers-color-scheme:dark){:root{--bg:#0d0d0d;--card:#1a1a19;--ink:#fff;--muted:#c3c2b7;--grid:#2c2c2a;--line:#3987e5}}
body{margin:0;padding:24px;background:var(--bg);color:var(--ink);font:14px system-ui,sans-serif}
main{max-width:920px;margin:auto}h1{font-size:22px;margin:0 0 4px}h2{font-size:14px;margin:0 0 8px}
p{color:var(--muted);margin:0 0 16px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-bottom:12px}
.tile,section{background:var(--card);border:1px solid var(--grid);border-radius:10px;padding:14px 16px}
.tile span,.tile small{display:block;color:var(--muted)}.tile strong{display:block;font-size:26px;margin:2px 0}
section{margin-bottom:12px}.score{font-size:48px;font-weight:600}.score small{font-size:14px;font-weight:400;color:var(--muted)}svg{width:100%;height:auto}
polyline{fill:none;stroke:var(--line);stroke-width:2;stroke-linejoin:round}
.end{fill:var(--line);stroke:var(--card);stroke-width:2}.hit{fill:transparent;r:10px}.hit:hover{fill:var(--line)}.end{r:6px;cursor:pointer}.end:hover{r:9px}
#tip{position:fixed;display:none;pointer-events:none;background:var(--ink);color:var(--bg);padding:6px 9px;border-radius:6px;font-size:13px;max-width:320px;z-index:9}
.grid{stroke:var(--grid)}.zero{stroke:var(--muted);stroke-dasharray:4 3}.err{stroke:var(--line);stroke-width:1.5;fill:none}text{fill:var(--muted);font-size:11px}
.bar{height:8px;border-radius:4px;background:var(--grid);margin-top:6px}.bar i{display:block;height:8px;border-radius:4px;background:var(--line)}
"""


SCRIPT = """<div id="tip"></div><script>
const tip = document.getElementById('tip');
document.querySelectorAll('circle').forEach(c => {
  const t = c.querySelector('title');
  if (t) { c.dataset.tip = t.textContent; t.remove(); }  // the browser's own tooltip is slow
});
let moved = Date.now();
document.addEventListener('mousemove', e => {
  moved = Date.now();
  const text = e.target.closest && e.target.closest('circle') && e.target.closest('circle').dataset.tip;
  tip.style.display = text ? 'block' : 'none';
  if (!text) return;
  tip.textContent = text;
  tip.style.left = Math.max(8, Math.min(e.clientX + 12, innerWidth - tip.offsetWidth - 8)) + 'px';
  tip.style.top = (e.clientY + 16) + 'px';
});
setInterval(() => { if (Date.now() - moved > 15000) location.reload(); }, 15000);  // not while you are reading a value
</script>"""


def render() -> None:
    now = time.time()
    data = rounds()
    pid = trainer_pid()
    power = sh("pmset", "-g", "batt")
    plugged = "AC Power" in power
    battery = m[1] if (m := re.search(r"(\d+)%", power)) else "?"
    started = float(read("started_at", "0") or 0)
    minutes = float(read("minutes", "600") or 600)
    log = read("train3.log")

    if pid and not started:
        status = "⏸ Waiting for the charger"
    elif pid:
        status = "▶ Training"
    elif "infoset limit reached" in log:
        status = "✓ Finished: reached the memory cap"
    elif "saved " in log:
        status = "✓ Finished"
    else:
        status = "⚠ Stopped"
    elapsed = (now - started) / 60 if pid and started else (data[-1][0] if data else 0.0)

    memory = memory_gb(pid)
    samples = RUNS / "samples.jsonl"
    if pid and started:
        with samples.open("a") as f:
            f.write(json.dumps([round(elapsed, 2), round(memory, 2), started]) + "\n")
    history = [json.loads(x) for x in read("samples.jsonl").splitlines()]
    ram = [(t, gb) for t, gb, run in history if run == started][::4]

    speed = []
    previous = (0.0, 0)
    for t, iters, _ in data:
        if t > previous[0]:
            speed.append((t, (iters - previous[1]) / ((t - previous[0]) * 60)))
        previous = (t, iters)
    iters, sets = (data[-1][1], data[-1][2]) if data else (0, 0)

    swap = m[1] if (m := re.search(r"used = ([\d.]+)M", sh("sysctl", "-n", "vm.swapusage"))) else None
    ckpt = RUNS / "blueprint3.ckpt"
    saved = ckpt.stat().st_mtime if ckpt.exists() else 0
    saved_note = time.strftime("%H:%M", time.localtime(saved)) if started and saved > started else "not yet this run"

    evals = [json.loads(x) for x in read("evals.jsonl").splitlines()]
    tag = [r for r in evals if r["table"] == "2 TAG"]

    tiles = "".join([
        tile("Time running", duration(elapsed),
             f"{duration(max(minutes - elapsed, 0))} left of {duration(minutes)}" if pid else ""),
        tile("Iterations this run", f"{iters:,}" if data else "waiting",
             "updates after each 2-minute round"),
        tile("Iterations per second", f"{speed[-1][1]:,.0f}" if speed else "waiting", "latest round"),
        tile("Information sets", f"{sets / 1e6:.2f} M" if sets else "waiting",
             f'cap {CAP / 1e6:.1f} M, training stops there<div class="bar"><i style="width:{min(sets / CAP, 1):.0%}"></i></div>'),
        tile("Memory used by training", f"{memory:.1f} GB" if pid else "–",
             f"Mac swap in use: {float(swap) / 1024:.1f} GB" if swap else ""),
        tile("Power", "Plugged in" if plugged else "⚠ On battery", f"battery {battery}%"),
        tile("Last save", saved_note, "saved every 5 rounds"),
        tile("Against 2 tight players", f"{tag[-1]['mean']:+.0f}" if tag else "Not run yet",
             f"± {1.96 * tag[-1]['se']:.0f} bb/100, tested after each save" if tag else ""),
    ])
    page = (
        '<!doctype html><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>3-player training</title><style>{STYLE}</style><main>"
        f"<h1>3-player bot training</h1><p>{html.escape(status)} · updated {time.strftime('%H:%M:%S')}"
        " · if this time stops changing, the viewer has stopped</p>"
        + score_card(tag)
        + f'<div class="tiles">{tiles}</div>'
        + "".join(strength(t, evals) for t in ("2 TAG", "2 stations", "2 random"))
        + chart("Information sets learned", [(t, s / 1e6) for t, _, s in data], lambda v: f"{v:.2f} M")
        + chart("Iterations per second", speed, lambda v: f"{v:,.0f}")
        + chart("Memory used by training", ram, lambda v: f"{v:.1f} GB")
        + "</main>" + SCRIPT
    )
    tmp = RUNS / f"dashboard.{os.getpid()}.tmp"  # unique, so two viewers cannot collide
    tmp.write_text(page)
    tmp.replace(RUNS / "dashboard.html")


def main() -> None:
    RUNS.mkdir(exist_ok=True)
    while True:
        try:
            render()
        except Exception as exc:  # a bad reading must not stop the viewer
            print(f"{time.strftime('%H:%M:%S')} {exc!r}", flush=True)
        if "--once" in sys.argv:
            return
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
