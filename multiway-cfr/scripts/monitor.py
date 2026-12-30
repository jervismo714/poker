"""Write runs/dashboard.html from the training log every few seconds (stdlib only).

    python3 scripts/monitor.py            # loop
    python3 scripts/monitor.py --once
    python3 scripts/monitor.py --static OUT.html   # contributions only, read from GitHub; for hosting (see dashboard.yml)
"""

from __future__ import annotations

import html
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from multiway_cfr import runs  # noqa: E402
from multiway_cfr.cotrain import ledger, strength_index  # noqa: E402

RUNS = ROOT / "runs"
LEDGER_CACHE = RUNS / "ledger.json"
LEDGER_EVERY = 300  # seconds between looks at GitHub
LABELS = RUNS / "machines.json"  # optional {"c1a2b3c4": "Oracle VM"} to rename machines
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


PARIS, SINGAPORE = ZoneInfo("Europe/Paris"), ZoneInfo("Asia/Singapore")


def both(t: datetime | float, date: bool = False) -> str:
    """One instant as Paris and Singapore wall-clock time; data stays in UTC, only the display is converted."""
    if not isinstance(t, datetime):
        t = datetime.fromtimestamp(t, timezone.utc)
    paris, sg = t.astimezone(PARIS), t.astimezone(SINGAPORE)
    if not date:
        return f"{paris:%H:%M} Paris · {sg:%H:%M} Singapore"
    sg_date = f"{sg:%b %d} " if sg.date() != paris.date() else ""
    return f"{paris:%b %d %H:%M} Paris · {sg_date}{sg:%H:%M} Singapore"


def ago(minutes: float) -> str:
    minutes = max(minutes, 0.0)  # a computer whose clock runs ahead must not print a negative age
    return f"{minutes / 1440:.0f} days" if minutes >= 2880 else duration(minutes)


def chart(title: str, points: list[tuple[float, float]], fmt, end: str = "into the run", top: float | None = None) -> str:
    if len(points) < 2:
        return f'<section><h2>{title}</h2><p class="empty">Appears after the first two readings (about 5 minutes).</p></section>'
    w, h, left, bottom = 640, 190, 58, 22
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    x0, x1 = min(xs), max(xs)
    top = top or max(ys) * 1.08 or 1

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
            f'<text x="{w - 10}" y="{h - 4}" text-anchor="end">{duration(x1)} {end}</text></svg></section>')


def strength(table: str, rows: list[dict], unit: str = "iterations this run", title: str | None = None) -> str:
    """Score against one table (bb/100 with 95% error bars) over this run's iterations."""
    title = title or f"Strength against {table}: big blinds won per 100 hands"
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
               f"{both(r['at'])}")
        marks += (f'<path class="err" d="M{cx:.1f} {y(high):.1f}V{y(low):.1f}M{cx - 4:.1f} {y(high):.1f}h8'
                  f'M{cx - 4:.1f} {y(low):.1f}h8"/><circle class="end" cx="{cx:.1f}" cy="{y(r["mean"]):.1f}" r="5">'
                  f"<title>{tip}</title></circle>")
    latest = rows[-1]
    return (f'<section><h2>{title}</h2><p>Latest {latest["mean"]:+.0f} ± {1.96 * latest["se"]:.0f}. Higher is better; '
            f"above 0 means winning. Overlapping bars mean no clear change.</p>"
            f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{title}">{grid}<polyline points="{line}"/>{marks}'
            f'<text x="{left}" y="{h - 4}">start of run</text>'
            f'<text x="{w - 10}" y="{h - 4}" text-anchor="end">{max(r["iterations"] for r in rows):,} {unit}</text></svg></section>')


def score_range(row: dict, anchor_version: int | None = None) -> tuple[float, float, float]:
    """(index, low, high) of a strength-history row: its result against 2 TAG and, when present, the anchor.

    The anchor result counts only when it was measured against the current anchor, so a re-anchor never mixes."""
    same = anchor_version is None or row.get("anchor_version") == anchor_version
    return strength_index.index_range(row["mean"], row["se"], row.get("anchor_mean") if same else None,
                                      row.get("anchor_se", 0.0))


def score_card(rows: list[dict], unit: str = "iterations this run", anchor_version: int | None = None) -> str:
    explain = strength_index.explain()
    if not rows:
        return f'<section><h2>Older composite index (0 to 100)</h2><p>{explain}</p><p>No score yet.</p></section>'
    score, low, high = score_range(rows[-1], anchor_version)
    w, h, left, bottom = 640, 220, 58, 22
    x1 = max(r["iterations"] for r in rows) or 1

    def x(v: float) -> float:
        return left + 8 + v / x1 * (w - left - 26)

    def y(v: float) -> float:
        return 8 + (100 - v) / 100 * (h - bottom - 8)

    grid = "".join(
        f'<line class="grid" x1="{left}" x2="{w - 10}" y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
        f'<text x="{left - 8}" y="{y(v) + 4:.1f}" text-anchor="end">{v}</text>' for v in (0, 25, 75, 100))
    grid += f'<line class="zero" x1="{left}" x2="{w - 10}" y1="{y(50):.1f}" y2="{y(50):.1f}"/>'
    grid += f'<text x="{w - 10}" y="{y(50) - 5:.1f}" text-anchor="end">break-even</text>'
    line, marks = [], ""
    for r in rows:
        s, lo, hi = score_range(r, anchor_version)
        cx = x(r["iterations"])
        line.append(f"{cx:.1f},{y(s):.1f}")
        marks += (f'<path class="err" d="M{cx:.1f} {y(hi):.1f}V{y(lo):.1f}M{cx - 4:.1f} {y(hi):.1f}h8'
                  f'M{cx - 4:.1f} {y(lo):.1f}h8"/><circle class="end" cx="{cx:.1f}" cy="{y(s):.1f}" r="5">'
                  f"<title>Index {s:.0f} (range {lo:.0f} to {hi:.0f}) at "
                  f"{both(r['at'])}, {r['iterations']:,} iterations</title></circle>")
    return (f'<section><h2>Older composite index (0 to 100)</h2><div class="score">{score:.0f}'
            f"<small> range {low:.0f} to {high:.0f}</small></div><p>{explain}</p>"
            f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Strength score over iterations">{grid}'
            f'<polyline points="{" ".join(line)}"/>{marks}<text x="{left}" y="{h - 4}">start of run</text>'
            f'<text x="{w - 10}" y="{h - 4}" text-anchor="end">{max(r["iterations"] for r in rows):,} {unit}</text></svg></section>')


_fetching = threading.Lock()


def _refresh_ledger() -> None:
    """Ask GitHub who has contributed; keeps the last good answer if it cannot be reached."""
    try:
        from multiway_cfr.cotrain import workflow
        from multiway_cfr.cotrain.__main__ import DEFAULT_REPO, TAG
        from multiway_cfr.cotrain.github import Release, find_token
        entries = workflow.ledger_snapshot(Release(os.environ.get("COTRAIN_REPO", DEFAULT_REPO), TAG, find_token()),
                                           RUNS / ".ledger-work")
        result = {"fetched": time.time(), "entries": entries, "error": ""}
    except (Exception, SystemExit) as exc:  # offline or not set up: the tab says so instead of failing
        old = json.loads(LEDGER_CACHE.read_text()) if LEDGER_CACHE.exists() else {"fetched": 0, "entries": []}
        result = {**old, "error": str(exc).strip().splitlines()[-1][:200] if str(exc).strip() else repr(exc)}
    tmp = LEDGER_CACHE.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(result))
    tmp.replace(LEDGER_CACHE)


def contributions(wait: bool = False) -> dict:
    """The cached contribution list, refreshed in the background so a slow network never stalls the page."""
    cached = json.loads(LEDGER_CACHE.read_text()) if LEDGER_CACHE.exists() else {"fetched": 0, "entries": [], "error": ""}
    if time.time() - cached["fetched"] > LEDGER_EVERY and _fetching.acquire(blocking=False):
        def work() -> None:
            try:
                _refresh_ledger()
            finally:
                _fetching.release()
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        if wait:
            thread.join(60)
            return contributions()
    return cached


def live_run(data: list[tuple[float, int, int]], started: float, label: str) -> list[dict]:
    """This computer's own training rounds as pseudo-batches, so its hours show up before it submits."""
    out, previous = [], (0.0, 0)
    for minutes, iters, _ in data:
        if started and minutes > previous[0]:
            out.append({"who": label, "name": None, "base_version": None, "iterations": iters - previous[1],
                        "finished": datetime.fromtimestamp(started + minutes * 60, timezone.utc).isoformat(),
                        "train_seconds": (minutes - previous[0]) * 60, "cpu_seconds": None,
                        "platform": "this computer", "merged": None})
        previous = (minutes, iters)
    return out


def local(t: datetime | None) -> str:
    if t is None:
        return "–"
    ago = (datetime.now(timezone.utc) - t).total_seconds()
    when = both(t, date=ago >= 86400)
    return f"{when} ({duration(ago / 60)} ago)" if ago >= 0 else when


def hours(seconds: float | None) -> str:
    return "–" if seconds is None else f"{seconds / 3600:.1f}"


def status_of(e: dict) -> str:
    return f"merged into v{e['merged']}" if e["merged"] else "waiting to be merged"


SERIES = 4  # distinct colours; further machines share the last one and keep their legend names


def machines_tab(entries: list[dict], live: list[dict], fetched: float, error: str) -> str:
    names = json.loads(LABELS.read_text()) if LABELS.exists() else {}
    shown = [{**e, "who": names.get(e["who"], e["who"])} for e in entries + live]
    live_name = live[0]["who"] if live else None
    rows = ledger.by_machine(shown)
    status = (f"from GitHub, checked {both(fetched)}" if fetched
              else "not fetched yet")
    note = f'<p class="empty">Could not reach GitHub just now ({html.escape(error)}); showing the last answer.</p>' if error else ""
    if not rows:
        return (f'<section><h2>Contributions by machine</h2>{note}<p class="empty">No contributions yet ({status}). '
                "Each finished co-training round (<code>python cotrain.py</code>) appears here.</p></section>")
    colour = {r["who"]: min(i, SERIES - 1) for i, r in enumerate(rows)}
    total = sum(r["iterations"] for r in rows) or 1
    body = "".join(
        f'<tr><td><i class="key c{colour[r["who"]]}"></i>{html.escape(r["who"])}'
        f'{" <small>(live, not submitted yet)</small>" if r["who"] == live_name else ""}</td>'
        f'<td class="n">{r["batches"] or "–"}</td><td class="n">{r["iterations"]:,} <small>({r["iterations"] / total:.0%})</small></td>'
        f'<td class="n">{hours(r["cpu_seconds"])}</td>'
        f'<td>{local(r["last"])}</td><td>{html.escape(r["platform"] or "–")}</td></tr>' for r in rows)
    table = ('<table><thead><tr><th>Machine</th><th class="n">Batches</th><th class="n">Iterations</th>'
             '<th class="n">CPU-hours</th><th>Last submission</th><th>Computer</th></tr></thead>'
             f"<tbody>{body}</tbody></table>")
    batches = sorted((e for e in shown if e.get("name")), key=lambda e: e["finished"] or "", reverse=True)[:12]
    recent = "".join(
        f'<tr><td>{local(ledger.when(e))}</td><td><i class="key c{colour[e["who"]]}"></i>{html.escape(e["who"])}</td>'
        f'<td class="n">v{e["base_version"]}</td><td class="n">{e["iterations"]:,}</td>'
        f'<td>{status_of(e)}</td></tr>' for e in batches)
    recent_table = ('<table><thead><tr><th>Finished</th><th>Machine</th><th class="n">Started from</th>'
                    '<th class="n">Iterations</th><th>Status</th></tr></thead>'
                    f"<tbody>{recent}</tbody></table>") if batches else '<p class="empty">No batches yet.</p>'
    return (f'<section><h2>Contributions by machine</h2>{note}<p>{status}. CPU-hours = training workers × time '
            f"(only for rounds run with <code>cotrain.py</code>; <code>submit</code> uploads carry no timing).</p>{table}</section>"
            f'<section><h2>Iterations per hour, by machine</h2>{hourly_chart(shown, colour)}</section>'
            f"<section><h2>Recent batches</h2>{recent_table}</section>")


def hourly_chart(entries: list[dict], colour: dict[str, int], hours: int = 24) -> str:
    starts, series = ledger.hourly(entries, datetime.now(timezone.utc), hours)
    if not series:
        return '<p class="empty">Appears once a batch with a finish time has been uploaded.</p>'
    w, h, left, bottom = 640, 210, 58, 22
    top = max(sum(bins[i] for bins in series.values()) for i in range(hours)) * 1.08 or 1
    slot = (w - left - 10) / hours

    def y(v: float) -> float:
        return 8 + (1 - v / top) * (h - bottom - 8)

    grid = "".join(f'<line class="grid" x1="{left}" x2="{w - 10}" y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
                   f'<text x="{left - 8}" y="{y(v) + 4:.1f}" text-anchor="end">{v:,.0f}</text>' for v in (0, top / 2, top))
    bars, floor = "", [0.0] * hours
    for who in sorted(series, key=lambda n: colour[n]):
        for i, v in enumerate(series[who]):
            if v <= 0:
                continue
            tip = f"{html.escape(who)}, {both(starts[i], date=True)}: {v:,.0f} iterations"
            bars += (f'<rect class="cell c{colour[who]}" x="{left + i * slot + 1:.1f}" y="{y(floor[i] + v):.1f}" '
                     f'width="{slot - 2:.1f}" height="{y(floor[i]) - y(floor[i] + v):.1f}"><title>{tip}</title></rect>')
            floor[i] += v
    legend = "".join(f'<span><i class="key c{colour[w_]}"></i>{html.escape(w_)}</span>' for w_ in sorted(series, key=lambda n: colour[n]))
    return (f'<div class="legend">{legend}</div><svg viewBox="0 0 {w} {h}" role="img" aria-label="Iterations per hour by machine">'
            f'{grid}{bars}<text x="{left}" y="{h - 4}">{both(starts[0], date=True)}</text>'
            f'<text x="{w - 10}" y="{h - 4}" text-anchor="end">now</text></svg>'
            "<p>A batch is spread over the hours it trained.</p>")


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
section{margin-bottom:16px}.score{font-size:48px;font-weight:600}.score small{font-size:14px;font-weight:400;color:var(--muted)}svg{width:100%;height:auto}
polyline{fill:none;stroke:var(--line);stroke-width:2;stroke-linejoin:round}
.end{fill:var(--line);stroke:var(--card);stroke-width:2}.hit{fill:transparent;r:10px}.hit:hover{fill:var(--line)}.end{r:6px;cursor:pointer}.end:hover{r:9px}
#tip{position:fixed;display:none;pointer-events:none;background:var(--ink);color:var(--bg);padding:6px 9px;border-radius:6px;font-size:13px;max-width:320px;z-index:9}
.band{fill-opacity:.16}.grid{stroke:var(--grid)}.zero{stroke:var(--muted);stroke-dasharray:4 3}.err{stroke:var(--line);stroke-width:1.5;fill:none}text{fill:var(--muted);font-size:11px}
nav{display:flex;gap:8px;margin:0 0 12px}nav a{padding:6px 14px;border-radius:8px;border:1px solid var(--grid);color:var(--ink);text-decoration:none;background:var(--card)}
nav a.on{background:var(--ink);color:var(--bg)}.tab{display:none}.tab.on{display:block}
table{width:100%;border-collapse:collapse;margin-top:6px}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--grid);vertical-align:top}
th{color:var(--muted);font-weight:500}.n{text-align:right;font-variant-numeric:tabular-nums}small{color:var(--muted)}.empty{margin:0}
.key{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px}.legend{display:flex;gap:14px;flex-wrap:wrap;margin-bottom:6px}
:root{--c0:#2a78d6;--c1:#d9730d;--c2:#1a9a85;--c3:#9a5bd6}
@media (prefers-color-scheme:dark){:root{--c0:#3987e5;--c1:#f0913a;--c2:#2ec4a9;--c3:#b583e8}}
.c0{background:var(--c0);fill:var(--c0)}.c1{background:var(--c1);fill:var(--c1)}.c2{background:var(--c2);fill:var(--c2)}.c3{background:var(--c3);fill:var(--c3)}
.cell:hover{opacity:.7}
.group{font-size:12px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);margin:28px 0 10px}
.verdict{font-size:30px;font-weight:600;line-height:1.2;margin:2px 0 8px;color:var(--ink)}
.verdict.good{color:var(--c2)}.verdict.bad{color:var(--c1)}
.plain{color:var(--ink);margin:0 0 6px}.caption{margin:8px 0 0;font-size:13px}
details.more{border:1px solid var(--grid);border-radius:10px;background:var(--card);padding:4px 16px;margin-bottom:12px}
details.more>summary{cursor:pointer;padding:10px 0;font-weight:600}details.more[open]>summary{border-bottom:1px solid var(--grid);margin-bottom:12px}
details.how{margin-top:6px}details.how summary{cursor:pointer;color:var(--muted);font-size:13px}
details.more section{border:0;padding:0 0 4px;background:none}
.bar{height:8px;border-radius:4px;background:var(--grid);margin-top:6px}.bar i{display:block;height:8px;border-radius:4px;background:var(--line)}
"""


SCRIPT = """<div id="tip"></div><noscript><style>.tab{display:block}</style></noscript><script>
const showTab = () => {
  const ids = [...document.querySelectorAll('.tab')].map(t => t.id);
  const name = ids.includes(location.hash.slice(1)) ? location.hash.slice(1) : ids[0];
  document.querySelectorAll('.tab').forEach(t => t.classList.toggle('on', t.id === name));
  document.querySelectorAll('nav a').forEach(a => a.classList.toggle('on', a.hash === '#' + name));
};
addEventListener('hashchange', showTab); showTab();
const tip = document.getElementById('tip');
document.querySelectorAll('circle, rect.cell').forEach(c => {
  const t = c.querySelector('title');
  if (t) { c.dataset.tip = t.textContent; t.remove(); }  // the browser's own tooltip is slow
});
let moved = Date.now();
document.addEventListener('mousemove', e => {
  moved = Date.now();
  const mark = e.target.closest && e.target.closest('circle, rect.cell');
  const text = mark && mark.dataset.tip;
  tip.style.display = text ? 'block' : 'none';
  if (!text) return;
  tip.textContent = text;
  tip.style.left = Math.max(8, Math.min(e.clientX + 12, innerWidth - tip.offsetWidth - 8)) + 'px';
  tip.style.top = (e.clientY + 16) + 'px';
});
setInterval(() => { if (Date.now() - moved > 15000) location.reload(); }, 15000);  // not while you are reading a value
</script>"""


CATEGORY_ORDER = ("fold", "call", "raise", "all-in")
BAR_ORDER = ("2 TAG", "TAG + maniac", "2 stations", "2 maniacs", "2 off-tree sizers", "vs best attacker")


def signed(value: float, se: float | None = None, digits: int = 0) -> str:
    text = f"{value:+.{digits}f}"
    return text if se is None else f"{text} ± {1.96 * se:.{digits}f}"


def pct(part: float, whole: float) -> str:
    return f"{part / whole:.0%}" if whole else "–"


def rows_chart(trained: dict, rules: dict) -> str:
    """Grouped horizontal bars (bb/100 with 95% error bars) of both bots on each test."""
    by = {name: {r["table"]: r for r in side["rows"] if "mean" in r} for name, side in (("t", trained), ("r", rules))}
    names = [n for n in BAR_ORDER if n in by["t"] or n in by["r"]]
    if not names:
        return ""
    reach = max((abs(r["mean"]) + 1.96 * r["se"] for side in by.values() for r in side.values()), default=1) * 1.05 or 1
    w, left, row_h = 640, 150, 34
    h = 18 + row_h * len(names)
    x = lambda v: left + (v + reach) / (2 * reach) * (w - left - 14)  # noqa: E731
    out = [f'<line class="zero" x1="{x(0):.1f}" x2="{x(0):.1f}" y1="6" y2="{h - 12}"/>']
    for i, name in enumerate(names):
        top = 10 + i * row_h
        out.append(f'<text x="{left - 8}" y="{top + 17:.1f}" text-anchor="end">{html.escape(name)}</text>')
        for j, (key, colour) in enumerate((("t", "c0"), ("r", "c1"))):
            r = by[key].get(name)
            if not r:
                continue
            y = top + j * 13
            a, b = sorted((x(0), x(r["mean"])))
            lo, hi = x(r["mean"] - 1.96 * r["se"]), x(r["mean"] + 1.96 * r["se"])
            out.append(f'<rect class="cell {colour}" x="{a:.1f}" y="{y:.1f}" width="{max(b - a, 1):.1f}" height="10" rx="2">'
                       f'<title>{("Trained" if key == "t" else "Rules + EV")} on {html.escape(name)}: {r["mean"]:+.1f} ± {1.96 * r["se"]:.1f} bb/100</title></rect>'
                       f'<path class="err" style="stroke:var(--ink);opacity:.55" d="M{lo:.1f} {y + 5:.1f}H{hi:.1f}"/>')
    out.append(f'<text x="{x(-reach):.1f}" y="{h - 1}">{-reach:.0f}</text><text x="{x(reach):.1f}" y="{h - 1}" text-anchor="end">+{reach:.0f} bb/100</text>')
    legend = ('<div class="legend"><span><i class="key c0"></i>Trained bot</span><span><i class="key c1"></i>Rules + EV model</span></div>')
    return f'{legend}<svg viewBox="0 0 {w} {h}" role="img" aria-label="Result on each test">{"".join(out)}</svg>'


def rulesets_tab(doc: dict | None, now: float) -> str:
    """The trained bot and the advisor's rules + EV model side by side (rulesets.json from `cotrain.py rulesets`)."""
    if not doc or not doc.get("trained") or not doc.get("rules"):
        return ('<section><h2>Rulesets</h2><p class="empty">No comparison published yet. It appears once '
                "<code>python cotrain.py rulesets --every 60</code> is running on a training computer.</p></section>")
    from multiway_cfr.cotrain.champion import COMPOSITE_WEIGHTS
    t, r, h, d, cfg = doc["trained"], doc["rules"], doc.get("head_to_head"), doc.get("disagreement"), doc.get("settings") or {}
    updated = datetime.fromisoformat(doc["updated"]).timestamp() if doc.get("updated") else 0
    waiting = ('<p class="empty">The rules bot\'s best-attacker test is still running (it takes hours); until it is done both composites '
               "leave that test out so they stay comparable.</p>") if r.get("partial") else ""
    tiles = [
        tile("Trained bot, composite", signed(t["composite_ev"], t["composite_se"]), f"bb/100 · v{doc['version']}, {doc['iterations']:,} iterations"),
        tile("Rules + EV, composite", signed(r["composite_ev"], r["composite_se"]), "bb/100 · the advisor's chart, equity and EV model"),
    ]
    if h:
        edge = h["edge"]
        tiles.append(tile("Head-to-head edge", signed(edge["mean"], edge["se"]), f"bb/100 for the trained bot · {h['hands']:,} deals each way"))
    if d and d["spots"]:
        tiles.append(tile("Disagree on the action", pct(d["spots"] - d["same_category"], d["spots"]),
                          f"fold / call / raise / all-in · {d['spots']:,} spots; exact size {pct(d['spots'] - d['exact'], d['spots'])}"))
    for side in (t, r):
        if side.get("ms_per_decision") is not None:
            ms = side["ms_per_decision"]
            tiles.append(tile(f"Time per decision: {'trained' if side is t else 'rules + EV'}",
                              f"{ms:.2f} ms" if ms >= 0.1 else f"{ms * 1000:.0f} µs", "computed decisions, this computer"))
    tables = {n: {x["table"]: x for x in side["rows"] if "mean" in x} for n, side in (("t", t), ("r", r))}
    order = [n for n in BAR_ORDER if n in tables["t"] or n in tables["r"]]
    body = ""
    for name in order:
        cells = ""
        for key in ("t", "r"):
            x = tables[key].get(name)
            cells += f'<td class="n">{signed(x["mean"], x["se"])}</td>' if x else '<td class="n">–</td>'
        body += f"<tr><td>{html.escape(name)}</td>{cells}</tr>"
    body += (f'<tr><td><strong>Composite</strong></td><td class="n"><strong>{signed(t["composite_ev"], t["composite_se"])}</strong></td>'
             f'<td class="n"><strong>{signed(r["composite_ev"], r["composite_se"])}</strong></td></tr>')
    weights = COMPOSITE_WEIGHTS
    same = (f"<section><h2>The same tests for both</h2><p>Each bot plays the champion's own test field, {cfg.get('hands', '?')} deals per table, every seat rotated, "
            "all-in hands scored by equity. Composite = "
            f"{weights['field']:.0%} the four rule-based tables (weighted by precision) + {weights['offtree']:.0%} odd bet sizes + {weights['attacker']:.0%} "
            f"against a best attacker trained for {cfg.get('attack_iterations', 0):,} traversals against that bot. bb/100 with 95% error bars; higher is better.</p>"
            f'{rows_chart(t, r)}<table><thead><tr><th>Test</th><th class="n">Trained</th><th class="n">Rules + EV</th></tr></thead>'
            f"<tbody>{body}</tbody></table></section>")
    versus = ""
    if h:
        ts, rs, edge = h["trained_subject"], h["rules_subject"], h["edge"]
        versus = (f"<section><h2>Head-to-head</h2><p>3-max tables with one subject and two copies of the other bot, played both ways round, "
                  f"{h['hands']:,} deals each way (every seat rotated).</p><table><thead><tr><th>Table</th><th class='n'>Subject's bb/100</th></tr></thead><tbody>"
                  f'<tr><td>1 trained bot vs 2 rules + EV</td><td class="n">{signed(ts["mean"], ts["se"])}</td></tr>'
                  f'<tr><td>1 rules + EV vs 2 trained bots</td><td class="n">{signed(rs["mean"], rs["se"])}</td></tr>'
                  f'<tr><td><strong>Trained bot\'s edge per seat</strong></td><td class="n"><strong>{signed(edge["mean"], edge["se"])}</strong></td></tr>'
                  "</tbody></table><p>The edge is how much more the trained bot wins than a rules + EV player sitting at the same table "
                  "(the two subject results converted to one seat each, then averaged).</p></section>")
    split = ""
    if d and d["spots"]:
        streets = "".join(f'<tr><td>{s}</td><td class="n">{v[0]:,}</td><td class="n">{pct(v[0] - v[2], v[0])}</td><td class="n">{pct(v[0] - v[1], v[0])}</td></tr>'
                          for s, v in d["by_street"].items() if v[0])
        conf = {tuple(k.split("|")): n for k, n in d["confusion"].items()}
        matrix = "".join(f'<tr><td>Rules: {a}</td>' + "".join(f'<td class="n">{pct(conf.get((a, b), 0), sum(conf.get((a, c), 0) for c in CATEGORY_ORDER))}</td>'
                                                            for b in CATEGORY_ORDER) + "</tr>" for a in CATEGORY_ORDER)
        unseen = f" The trained bot had no strategy for {pct(d['unseen'], d['spots'])} of these spots and played its equity fallback." if d["unseen"] else ""
        split = (f"<section><h2>Where they disagree</h2><p>At each decision of the head-to-head subject, both bots were asked for their headline action: "
                 "the advisor's recommendation, and the trained bot's most likely action. "
                 f"The trained bot mixes actions, so it also gives the rules bot's action {pct(d['mixed_agreement'], d['spots'])} of the time on average.{unseen}</p>"
                 '<table><thead><tr><th>Street</th><th class="n">Spots</th><th class="n">Different action type</th><th class="n">Different action or size</th></tr></thead>'
                 f"<tbody>{streets}</tbody></table>"
                 "<p>When the rules bot says…, the trained bot's most likely action is:</p>"
                 '<table><thead><tr><th></th>' + "".join(f'<th class="n">{c}</th>' for c in CATEGORY_ORDER) + f"</tr></thead><tbody>{matrix}</tbody></table></section>")
    timing = ""
    page = r.get("page_timing")
    if page:
        timing = (f"<section><h2>Time per decision</h2><p>The rules bot runs the advisor's Monte Carlo equity: {page['benchmark_ms']:.1f} ms with the "
                  f"{page['benchmark_iterations']:,} draws used here, {page['page_ms']:.1f} ms with the {page['page_iterations']:,} the web page uses "
                  "(JavaScript, one spot at a time, no cache). The trained bot looks up a table.</p></section>")
    age = f" · computed {both(updated)} ({ago((now - updated) / 60)} ago)" if updated else ""
    intro = (f'<p>The shared champion (a trained CFR bot) against the advisor\'s hand-written rules + EV model, on the same tests{age}. '
             "The rules bot is the web advisor's headline (preflop chart with the EV override, postflop equity rules) turned into a bot, with no memory of "
             f"earlier streets beyond the spot in front of it; advisor code {html.escape(str(cfg.get('rules_code', '?')))}. Not a convergence claim: 3-player CFR has none.</p>")
    return intro + waiting + f'<div class="tiles">{"".join(tiles)}</div>' + same + versus + split + timing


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
    saved_note = both(saved) if started and saved > started else "not yet this run"

    evals = [json.loads(x) for x in read("evals.jsonl").splitlines()]
    tag = [r for r in evals if r["table"] == "2 TAG"]

    seen = contributions(wait="--once" in sys.argv)
    live = live_run(data, started, "This computer (live run)") if pid else []  # once stopped it may be submitted: no double count
    machines = machines_tab(seen["entries"], live,
                            seen["fetched"], seen["error"])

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
        f"<h1>3-player bot training</h1><p>{html.escape(status)} · updated {both(time.time())}"
        " · if this time stops changing, the viewer has stopped</p>"
        + '<nav><a href="#overview">Overview</a><a href="#machines">Machines</a></nav><div class="tab on" id="overview">'
        + score_card(tag)
        + f'<div class="tiles">{tiles}</div>'
        + "".join(strength(t, evals) for t in ("2 TAG", "2 stations", "2 random"))
        + chart("Information sets learned", [(t, s / 1e6) for t, _, s in data], lambda v: f"{v:.2f} M")
        + chart("Iterations per second", speed, lambda v: f"{v:,.0f}")
        + chart("Memory used by training", ram, lambda v: f"{v:.1f} GB")
        + f'</div><div class="tab" id="machines">{machines}</div></main>' + SCRIPT
    )
    tmp = RUNS / f"dashboard.{os.getpid()}.tmp"  # unique, so two viewers cannot collide
    tmp.write_text(page)
    tmp.replace(RUNS / "dashboard.html")


# ---------------------------------------------------------------------------------------------------------------
# The hosted page (--static): one page in plain Cantonese, for someone who does not know what runs behind it.

ACTIVE_HOURS = 4  # a trainer scores about every hour (a 10,000-deal TAG score takes longer); silence past this = stopped
HOST_STALE_MINUTES = 45  # the stats publisher reports every 5 minutes
ZH_TABLE = {3: "3 人枱", 6: "6 人枱", 9: "9 人枱"}

PAGE_STYLE = """
:root{color-scheme:light dark;--felt:#0f4d3a;--felt2:#0b3a2c;--chalk:#e9f5ee;--bg:#f4f3ef;--card:#fff;--ink:#16161a;--muted:#5f5e5a;--grid:#e4e2da;--soft:#f7f6f2;
--good:#11806a;--bad:#c25a0b;--even:#6b6a65;--c0:#2a78d6;--c1:#d9730d;--c2:#1a9a85;--c3:#8a4fd0;--line:#2a78d6;
--shadow:0 1px 2px rgba(0,0,0,.05),0 4px 16px rgba(0,0,0,.04)}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--felt:#0c3a2c;--felt2:#082a20;--bg:#101012;--card:#1b1b1e;--ink:#f4f4f2;--muted:#b4b3ab;--grid:#2d2d30;--soft:#232326;
--good:#3fc7a6;--bad:#f0913a;--even:#a9a8a1;--c0:#4c96ee;--c1:#f0913a;--c2:#2ec4a9;--c3:#b583e8;--line:#4c96ee;--shadow:none}}
:root[data-theme=dark]{color-scheme:dark;--felt:#0c3a2c;--felt2:#082a20;--bg:#101012;--card:#1b1b1e;--ink:#f4f4f2;--muted:#b4b3ab;--grid:#2d2d30;--soft:#232326;
--good:#3fc7a6;--bad:#f0913a;--even:#a9a8a1;--c0:#4c96ee;--c1:#f0913a;--c2:#2ec4a9;--c3:#b583e8;--line:#4c96ee;--shadow:none}
:root[data-theme=light]{color-scheme:light}
*{box-sizing:border-box;min-width:0}
body{overflow-x:clip;margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 system-ui,-apple-system,"PingFang HK","Noto Sans HK","Microsoft JhengHei",sans-serif}
main{max-width:1040px;margin:auto;padding:8px 20px 48px}
a{color:var(--c0)}
header.top{background:linear-gradient(160deg,var(--felt),var(--felt2));color:#fff;padding:34px 20px 30px}
header.top>div{max-width:1040px;margin:auto}
header.top h1{font-size:34px;line-height:1.1;margin:0 0 10px}
.lead{font-size:16.5px;color:var(--chalk);margin:0 0 22px;max-width:680px}
.stamp{color:var(--chalk);opacity:.8;font-size:13px;margin:18px 0 0}.stamp a{color:#fff}
.heads{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px}
.headline{background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.18);border-radius:14px;padding:14px 18px}
.headline .t{font-size:14px;color:var(--chalk)}.headline .big{font-size:44px;font-weight:700;line-height:1.1;margin:4px 0 2px}
.headline .big small{font-size:15px;font-weight:500;opacity:.8;margin-left:4px}.headline .w{font-size:14px;color:var(--chalk)}
.warn{background:#fff4e5;color:#7a3e00;border:1px solid #f2c48a;border-radius:10px;padding:10px 14px;margin:0 0 16px}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]) .warn{background:#3a2610;color:#ffd7a8;border-color:#7a4a14}}
:root[data-theme=dark] .warn{background:#3a2610;color:#ffd7a8;border-color:#7a4a14}
h2.group{font-size:13px;font-weight:700;letter-spacing:.08em;color:var(--muted);margin:30px 0 12px}
.card{background:var(--card);border:1px solid var(--grid);border-radius:16px;padding:18px 20px;box-shadow:var(--shadow);margin-bottom:16px}
.runs{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:16px}
@media (max-width:520px){.runs{grid-template-columns:1fr}main{padding:20px 12px}}
.runs .card{margin:0}
.head{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.head h3{font-size:20px;margin:0}
.pill{font-size:12px;font-weight:600;padding:3px 10px;border-radius:999px;background:var(--soft);color:var(--muted)}
.pill.live{background:rgba(17,128,106,.12);color:var(--good)}.pill.live::before{content:"● "}
.pill.off{background:rgba(194,90,11,.12);color:var(--bad)}
.sub{color:var(--muted);font-size:13px;margin:4px 0 14px}
.scores{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;margin-bottom:10px}
.score{background:var(--soft);border-radius:12px;padding:10px 12px}
.score .who{font-size:13px;color:var(--muted)}
.score .num{font-size:30px;font-weight:700;line-height:1.15;font-variant-numeric:tabular-nums}
.score .num small{font-size:13px;font-weight:500;color:var(--muted);margin-left:3px}
.score .pm{font-size:12px;color:var(--muted)}
.score .say{font-size:13px;font-weight:600;margin-top:2px}
.ref{border-top:1px dashed var(--grid);margin:4px 0 10px;padding-top:8px}
.ref .lbl{font-size:12.5px;color:var(--muted);margin:0 0 6px}
.ref .scores{grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:8px;margin:0}
.ref .score{padding:6px 10px}
.ref .score .num{font-size:18px}
.good{color:var(--good)}.bad{color:var(--bad)}.even{color:var(--even)}
.checks{list-style:none;padding:0;margin:10px 0 0}.checks li{margin:6px 0;line-height:1.5}
.plain{margin:6px 0 0}
.meta{color:var(--muted);font-size:12.5px;margin:10px 0 0}
svg{width:100%;height:auto;display:block;margin-top:8px}
svg text{fill:var(--muted);font-size:11px}
.grid{stroke:var(--grid)}.zero{stroke:var(--muted);stroke-dasharray:4 3}
polyline{fill:none;stroke-width:2;stroke-linejoin:round}
.err{stroke-width:1.5;fill:none;opacity:.55}
.end{stroke:var(--card);stroke-width:2;r:5px;cursor:pointer}.end:hover{r:8px}
.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:12.5px;color:var(--muted);margin-top:10px}
.key{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;vertical-align:-1px}
.c0{background:var(--c0);fill:var(--c0)}.c1{background:var(--c1);fill:var(--c1)}.c2{background:var(--c2);fill:var(--c2)}.c3{background:var(--c3);fill:var(--c3)}
details{margin-top:10px}
details>summary{cursor:pointer;color:var(--c0);font-size:13.5px;font-weight:600;list-style:none}
details>summary::-webkit-details-marker{display:none}
details>summary::before{content:"▸ ";display:inline-block;transition:transform .15s}
details[open]>summary::before{transform:rotate(90deg)}
details.big{background:var(--card);border:1px solid var(--grid);border-radius:16px;padding:14px 20px;box-shadow:var(--shadow);margin-bottom:16px}
details.big>summary{font-size:15px;color:var(--ink)}
table{width:100%;border-collapse:collapse;margin-top:8px;font-size:13.5px}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--grid);vertical-align:top}
th{color:var(--muted);font-weight:500}.n{text-align:right;font-variant-numeric:tabular-nums}
.bt{margin-top:12px;overflow-x:auto;-webkit-overflow-scrolling:touch;border:1px solid var(--grid);border-radius:12px}
table.bots{margin:0;min-width:620px;font-size:14px}
table.bots th,table.bots td{white-space:nowrap;padding:9px 10px;vertical-align:middle}
table.bots tr:last-child td{border-bottom:none}
table.bots thead th{background:var(--soft);color:var(--ink);font-weight:700;vertical-align:bottom}
table.bots thead th small{display:block;font-weight:500;color:var(--muted);font-size:11.5px;margin-top:1px}
table.bots th:first-child,table.bots td:first-child{position:sticky;left:0;z-index:1;background:var(--card);box-shadow:1px 0 0 var(--grid)}
table.bots thead th:first-child{background:var(--soft)}
table.bots td.who{white-space:normal;min-width:136px;max-width:200px;line-height:1.3}
table.bots td.who b{font-weight:650}table.bots td.who small{display:block;color:var(--muted);font-size:12px;margin-top:2px}
table.bots tr.ai td{background:linear-gradient(rgba(42,120,214,.09),rgba(42,120,214,.09)) var(--card)}
table.bots tr.ai td:first-child{box-shadow:inset 4px 0 0 var(--c0),1px 0 0 var(--grid)}
table.bots tr.ai td.who b{font-size:15px}
table.bots tr.sep td{position:static;background:var(--soft);box-shadow:none;color:var(--muted);font-size:12px;font-weight:700;letter-spacing:.06em;padding:5px 10px}
.aitag{display:inline-block;font-size:11px;font-weight:800;padding:1px 7px;border-radius:999px;background:var(--c0);color:#fff;margin-right:6px;vertical-align:1px}
.v{display:inline-block;padding:2px 6px 2px 8px;border-radius:7px;font-variant-numeric:tabular-nums}
.v::after{content:"";display:inline-block;width:1.1em;text-align:right;font-size:11px}
.v.hi{background:rgba(194,90,11,.15);color:var(--bad);font-weight:700}.v.hi::after{content:"▲"}
:root[data-theme=light] .ai .v.hi{color:#991b1b}
@media (prefers-color-scheme:light){:root[data-theme=system] .ai .v.hi{color:#991b1b}}
.v.lo{background:rgba(42,120,214,.15);color:var(--c0);font-weight:700}.v.lo::after{content:"▼"}
.v.na{color:var(--muted)}
.blegend{display:flex;gap:8px 16px;flex-wrap:wrap;align-items:center;font-size:12.5px;color:var(--muted);margin-top:10px}
.blegend .v{font-weight:700}.swipe{display:none}
@media (max-width:520px){table.bots{font-size:13px;min-width:560px}table.bots th,table.bots td{padding:7px 6px}
table.bots td.who{min-width:112px;max-width:140px}.v{padding:1px 3px 1px 5px}.swipe{display:inline}}
dl.words{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px 22px;margin:4px 0 0}
dl.words div{margin:0}dl.words dt{font-weight:700;margin-bottom:2px}dl.words dd{margin:0;color:var(--muted);font-size:14px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}
.tile{background:var(--card);border:1px solid var(--grid);border-radius:14px;padding:12px 16px;box-shadow:var(--shadow)}
.tile span,.tile small{display:block;color:var(--muted);font-size:13px}.tile strong{display:block;font-size:24px;margin:2px 0}
.bar{height:8px;border-radius:4px;background:var(--grid);margin-top:6px}.bar i{display:block;height:8px;border-radius:4px;background:var(--c0)}
.old{border-top:1px solid var(--grid);padding-top:12px;margin-top:12px}
.old h4{margin:0 0 4px;font-size:15px}
.archive{font-size:13.5px}.archive section{background:none;border:0;padding:0;margin:14px 0}
.archive .tiles .tile{box-shadow:none}
#tip{position:fixed;display:none;pointer-events:none;background:var(--ink);color:var(--bg);padding:6px 9px;border-radius:6px;font-size:13px;max-width:320px;z-index:9}
/* design system: near-black, icon rail, large rounded cards, pill controls; Fira Sans / Fira Code (system fallbacks), 8px scale */
:root,:root[data-theme]{color-scheme:dark;--sans:"Fira Sans",-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang HK","Noto Sans HK","Microsoft JhengHei",sans-serif;--mono:"Fira Code",ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;--bg:#070708;--card:#0f0f12;--soft:#17171b;--ink:#f5f5f7;--muted:#9a9aa6;--grid:#232328;--good:#5be3a0;--bad:#ff9466;--even:#9a9aa6;--c0:#8fb1ff;--c1:#ff9466;--c2:#5eead4;--c3:#c4a1f5;--line:#8fb1ff;--accent:#8fb1ff;--felt:#0f0f12;--felt2:#0f0f12;--chalk:#f5f5f7;--shadow:none;--r:24px;--r-s:12px}
@media (prefers-color-scheme:light){:root:not([data-theme=dark]){color-scheme:dark}}
body{margin:0;padding:0 24px 24px 104px;background:var(--bg);color:var(--ink);font:15px/1.6 var(--sans)}
.rail{position:fixed;left:16px;top:16px;bottom:16px;z-index:30;width:64px;display:flex;flex-direction:column;align-items:center;gap:8px;padding:16px 0;background:var(--card);border:1px solid var(--grid);border-radius:32px}
.rail .logo{display:grid;place-items:center;width:40px;height:40px;margin-bottom:24px;font-size:24px;color:var(--ink)}
.rail a{position:relative;display:grid;place-items:center;width:44px;height:44px;border-radius:14px;color:var(--muted);transition:background .15s,color .15s}
.rail a svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round;margin:0}
.rail a:hover{background:var(--soft);color:var(--ink)}
.rail a.on{background:var(--ink);color:var(--bg)}
.rail a::after{content:attr(aria-label);position:absolute;left:56px;padding:4px 12px;border-radius:8px;background:var(--ink);color:var(--bg);font-size:13px;font-weight:600;white-space:nowrap;opacity:0;pointer-events:none;transform:translateX(-4px);transition:opacity .15s,transform .15s}
.rail a:hover::after,.rail a:focus-visible::after{opacity:1;transform:none}
.rail .grow{flex:1}
header.top{background:none;color:var(--ink);padding:32px 0 0}
header.top>div{max-width:1200px;margin:0 auto;padding:0}
header.top h1{font-size:40px;line-height:1.15;font-weight:500;letter-spacing:-.02em;margin:0 0 8px}
.lead{font-size:16px;color:var(--muted);margin:0 0 32px;max-width:720px}
.heads{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px}
.headline{background:var(--card);border:1px solid var(--grid);border-radius:var(--r);padding:28px 32px}
.headline .t{font-size:14px;color:var(--muted)}
.headline .big{font-size:64px;font-weight:700;line-height:1.05;letter-spacing:-.03em;margin:12px 0 8px;color:var(--ink)}
.headline .big small{font-size:15px;font-weight:500;color:var(--muted);opacity:1;margin-left:8px;letter-spacing:0}
.headline .w{display:inline-block;font-size:13px;font-weight:600;padding:4px 12px;border-radius:999px;background:color-mix(in srgb,var(--good) 16%,transparent);color:var(--good)}
.stamp{color:var(--muted);opacity:1;font-size:13px;margin:24px 0 0}.stamp a{color:var(--c0)}
main{max-width:1200px;margin:0 auto;padding:0 0 64px}
a{color:var(--c0)}
h2.group{font-size:24px;font-weight:500;letter-spacing:-.01em;color:var(--ink);margin:56px 0 16px;display:block;padding:0;border:0}
h2.group::after{content:none}
h2.group+p{margin:0 0 16px;color:var(--muted)}
i[id]{display:block;scroll-margin-top:16px}
.card,details.big,.tile{background:var(--card);border:1px solid var(--grid);border-radius:var(--r);box-shadow:none}
.card{padding:28px 32px;margin-bottom:16px}
.runs{display:grid;grid-template-columns:repeat(auto-fit,minmax(460px,1fr));gap:16px}
.head h3{font-size:24px;font-weight:500;letter-spacing:-.01em}
.pill{font-size:12px;font-weight:600;padding:4px 12px;border-radius:999px;background:var(--soft);color:var(--muted)}
.pill.live{background:color-mix(in srgb,var(--good) 16%,transparent);color:var(--good)}
.pill.off{background:color-mix(in srgb,var(--bad) 16%,transparent);color:var(--bad)}
.score{background:var(--soft);border:1px solid var(--grid);border-radius:var(--r-s);padding:16px 20px}
.score .who{font-size:13px;color:var(--muted)}
.score .num{font-size:40px;font-weight:700;letter-spacing:-.03em}
.score .say{display:inline-block;font-size:12px;font-weight:600;padding:2px 12px;border-radius:999px;background:var(--card);margin-top:8px}
.score .say.good{background:color-mix(in srgb,var(--good) 16%,transparent)}.score .say.bad{background:color-mix(in srgb,var(--bad) 16%,transparent)}
.ref{border-top:1px solid var(--grid)}.ref .score{padding:12px 16px}.ref .score .num{font-size:24px}
.checks li{padding:8px 0;border-bottom:1px solid var(--grid)}.checks li:last-child{border:0}
svg{margin-top:16px}svg text{font-family:var(--mono);font-size:10.5px}
polyline{stroke-width:2.5}
details>summary{color:var(--c0);min-height:40px;display:flex;align-items:center;font-weight:600}
details.big{padding:12px 32px}details.big>summary{color:var(--ink);font-size:16px}
table{font-size:14px}th{font-size:12px;font-weight:600;color:var(--muted)}
th,td{padding:14px 12px;border-bottom:1px solid var(--grid)}
.n,table td{font-variant-numeric:tabular-nums}
.bt{border-radius:var(--r);background:var(--card)}
table.bots thead th{background:var(--soft);color:var(--muted)}
table.bots th:first-child,table.bots td:first-child{background:var(--card)}
table.bots tr.ai td{background:color-mix(in srgb,var(--c0) 12%,var(--card))}
table.bots tr.ai td:first-child{box-shadow:inset 3px 0 0 var(--c0),1px 0 0 var(--grid)}
.aitag{background:var(--ink);color:var(--bg)}
.v{border-radius:999px}
.tiles{gap:16px}.tile{padding:20px 24px}.tile strong{font-size:28px;font-weight:700}
.bar,.bar i{border-radius:999px}
.warn{border-radius:var(--r-s)}
:focus-visible{outline:2px solid var(--c0);outline-offset:2px;border-radius:8px}
@media (max-width:720px){body{padding:0 12px 88px}.rail{top:auto;left:12px;right:12px;bottom:12px;width:auto;flex-direction:row;justify-content:space-around;padding:8px;border-radius:24px}.rail .logo,.rail .grow{display:none}.rail a::after{display:none}header.top h1{font-size:30px}.headline .big{font-size:48px}.runs{grid-template-columns:1fr}.card{padding:20px}}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}

/* views */
body[data-view="overview"] [data-views]:not([data-views~="overview"]){display:none}
body[data-view="r6"] [data-views]:not([data-views~="r6"]){display:none}
body[data-view="r9"] [data-views]:not([data-views~="r9"]){display:none}
body[data-view="r3"] [data-views]:not([data-views~="r3"]){display:none}
body[data-view="goals"] [data-views]:not([data-views~="goals"]){display:none}
body[data-view="bots"] [data-views]:not([data-views~="bots"]){display:none}
body[data-view="archive"] [data-views]:not([data-views~="archive"]){display:none}
body[data-view="r6"] .runs>.card:not(#run-6),body[data-view="r9"] .runs>.card:not(#run-9),body[data-view="r3"] .runs>.card:not(#run-3){display:none}
.rail button{border:0;background:none;padding:0;cursor:pointer;font:inherit;position:relative;display:grid;place-items:center;width:44px;height:44px;border-radius:14px;color:var(--muted);transition:background .15s,color .15s}
.rail button svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round}
.rail button:hover{background:var(--soft);color:var(--ink)}.rail button[aria-current=page]{background:var(--ink);color:var(--bg)}
.rail button::after{content:attr(aria-label);position:absolute;left:56px;padding:4px 12px;border-radius:8px;background:var(--ink);color:var(--bg);font-size:13px;font-weight:600;white-space:nowrap;opacity:0;pointer-events:none;transition:opacity .15s}
.rail button:hover::after,.rail button:focus-visible::after{opacity:1}
@media (max-width:720px){.rail button::after{display:none}}

/* training card */
.facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px;margin:16px 0 24px}
.facts>div{background:var(--soft);border:1px solid var(--grid);border-radius:16px;padding:12px 16px}
.facts dt{font-size:12px;color:var(--muted);margin:0 0 4px}.facts dd{margin:0;font-size:14px;font-weight:600;line-height:1.4}
.facts dd small{display:block;font-weight:400;color:var(--muted);font-size:12px}
.scores{align-items:stretch}.score{display:flex;flex-direction:column}
.score .num{display:flex;align-items:baseline;gap:4px;white-space:nowrap}.score .num small{font-size:13px;font-weight:500;color:var(--muted);margin:0}
.score .pm{font-size:13px;color:var(--ink);margin-top:4px;white-space:nowrap}
.score .hands{font-size:12px;color:var(--muted);margin-top:2px}
.score .say{align-self:flex-start;margin-top:auto}.score .pm+.hands+.say{margin-top:12px}
.ref{margin-top:24px;padding-top:24px}
.ref .scores{grid-template-columns:repeat(auto-fit,minmax(120px,1fr))}
.card .plain{margin:24px 0 8px;font-weight:600}
figure.chartcard{margin:8px 0 16px;padding:20px;background:var(--soft);border:1px solid var(--grid);border-radius:20px}
figure.chartcard figcaption{font-size:13px;font-weight:600;color:var(--muted)}
figure.chartcard svg{margin-top:12px;max-height:340px}
svg text{font-size:12px}
svg .xl{font-size:12px;fill:var(--muted)}svg .val{font-size:14px;font-weight:700;fill:var(--ink)}
svg .band{opacity:.14;stroke:none}svg .err{fill:none;stroke-width:1.5;opacity:.7}
svg .latest{fill:none;stroke-width:2;opacity:.9}
.card details:not(.big){margin:8px 0 0;background:var(--soft);border:1px solid var(--grid);border-radius:16px;padding:0 16px}
.card details:not(.big)>summary{min-height:48px;justify-content:space-between;color:var(--ink);font-size:14px}
.card details:not(.big)>summary::before{content:none}
.card details:not(.big)>summary::after{content:"";width:8px;height:8px;border-right:2px solid var(--muted);border-bottom:2px solid var(--muted);transform:rotate(45deg);transition:transform .15s;margin-right:4px}
.card details:not(.big)[open]>summary::after{transform:rotate(-135deg)}
.card details:not(.big)[open]{padding-bottom:16px}
.card .meta:last-child{margin-top:16px}
:root[data-theme=light]{--bg:#f3f4f7;--card:#fff;--soft:#f1f3f7;--ink:#0f172a;--muted:#55607a;--grid:#dde1ea;--good:#116532;--bad:#b91c1c;--even:#55607a;--c0:#1d4ed8;--c1:#b45309;--c2:#0f766e;--c3:#7e22ce;--line:#1d4ed8;--accent:#1d4ed8;--felt:#fff;--felt2:#fff;--chalk:#0f172a;--shadow:0 1px 2px rgba(15,23,42,.06),0 8px 24px -12px rgba(15,23,42,.12);color-scheme:light}
@media (prefers-color-scheme:light){:root[data-theme=system]{--bg:#f3f4f7;--card:#fff;--soft:#f1f3f7;--ink:#0f172a;--muted:#55607a;--grid:#dde1ea;--good:#116532;--bad:#b91c1c;--even:#55607a;--c0:#1d4ed8;--c1:#b45309;--c2:#0f766e;--c3:#7e22ce;--line:#1d4ed8;--accent:#1d4ed8;--felt:#fff;--felt2:#fff;--chalk:#0f172a;--shadow:0 1px 2px rgba(15,23,42,.06),0 8px 24px -12px rgba(15,23,42,.12);color-scheme:light}}
.theme svg{display:none;fill:none;stroke:currentColor;stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round}.theme[data-t=system] .i-system,.theme[data-t=light] .i-light,.theme[data-t=dark] .i-dark{display:block}
.rail .theme{border:0;background:none;padding:0;cursor:pointer;display:grid;place-items:center;width:44px;height:44px;border-radius:14px;color:var(--muted)}.rail .theme:hover{background:var(--soft);color:var(--ink)}.rail .theme svg{width:22px;height:22px}
"""

FOCUS_STYLE = """
/* Compact hosted overview; preserve the colors, rail, theme, and archived views. */
.focus{padding-top:10px}
.focus-fresh{color:var(--muted);font-size:13px;margin:0 0 15px}
.focus-summary{display:grid;grid-template-columns:1.13fr 1fr 1fr;gap:12px}
.focus-summary .card{padding:16px 21px;margin:0 0 12px}
.focus h3{margin:0;color:var(--ink);font-size:16px;font-weight:650;line-height:1.35}
.focus p{margin:4px 0;color:var(--muted);font-size:13px}
.focus .focus-fresh{margin:0 0 14px}
.focus-summary strong{display:block;color:var(--ink);font-size:26px;font-weight:700;letter-spacing:-.025em;line-height:1.2;margin:8px 0}
.focus-summary small{color:var(--muted);font-size:14px;font-weight:500;letter-spacing:0}
.focus-summary progress{appearance:none;display:block;width:100%;height:5px;margin:6px 0;background:var(--grid);border:0;border-radius:4px;overflow:hidden}
.focus-summary progress::-webkit-progress-bar{background:var(--grid)}
.focus-summary progress::-webkit-progress-value{background:var(--good)}
.focus-trend,.focus-opp{padding:16px 20px;margin-bottom:12px}
.focus-trend figure.chartcard{margin:8px 0 0;padding:12px;background:none;border:0}
.focus-trend figure.chartcard svg{max-height:236px;margin:5px 0 0}
.focus-trend figure.chartcard figcaption{font-size:16px;color:var(--ink)}
.focus-trend .legend{font-size:12px}
.focus-chart-narrow{display:none}
.focus-trend svg .err{stroke-width:1;opacity:.38}
.focus-trend svg .err.focus-selected{stroke-width:1.7;opacity:.76}
.focus-trend details.focus-intervals{border:0;margin:0;padding:0;background:none;text-align:right}
.focus-trend details.focus-intervals>summary{display:inline-flex;min-height:36px;padding:3px 10px;gap:12px;background:var(--soft);border:1px solid var(--grid);border-radius:8px}
.focus-trend .focus-intervals[open] figure{text-align:left}
.focus-trend:has(.focus-intervals[open]) .focus-latest{display:none}
.focus-pills{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
.focus .focus-pills>details{display:contents}
.focus .focus-pills summary{border:1px solid var(--grid);border-radius:8px;background:var(--soft);padding:3px 8px;min-height:34px;gap:6px;font-size:12px}
.focus .focus-pills summary span{color:var(--muted);font-family:var(--mono);font-size:11px}
.focus .focus-pills>details[open]>summary{color:var(--bg);background:var(--ink)}
.focus .focus-pills>details[open]>summary span{color:var(--bg)}
.focus .focus-pills summary::after{display:none}
.focus-record{order:1;flex:0 0 100%;background:var(--soft);border:1px solid var(--grid);border-radius:10px;padding:8px 10px}
.focus-record .focus-average{background:var(--card);border:1px solid var(--grid);border-radius:8px;padding:4px 7px;margin:6px 0}
.focus-average span{font-size:11px;margin-left:4px}
.focus-average b{float:right;color:var(--ink)}
.focus-scroll{overflow:auto}
.focus table{width:100%;white-space:nowrap;margin:5px 0;font-variant-numeric:tabular-nums}
.focus table th,.focus table td{text-align:right;font-size:12px;padding:4px 8px}
.focus table th:first-child{text-align:left}
.focus-current{background:var(--card)}
.focus-current th::after{content:"本版";font-size:9px;color:var(--muted);margin-left:5px}
.focus-extra,.focus-history{margin-top:12px}
body[data-view="overview"]:has(.focus) header.top .lead,body[data-view="r6"]:has(.focus) header.top .lead,body:has(.focus) header.top .stamp{display:none}
@media(max-width:720px){
 body:has(.focus) .rail{gap:2px;padding:7px 4px}body:has(.focus) .rail button,body:has(.focus) .rail a{width:10.4%;max-width:44px}
 .focus-summary{grid-template-columns:1fr 1fr;gap:7px}.focus-summary .card{padding:11px 12px;margin:0;border-radius:15px}
 .focus-summary .card:first-child{grid-column:1/-1}.focus-summary strong{font-size:20px}
 .focus h3{font-size:14px}.focus p{font-size:12px}.focus-trend,.focus-opp{padding:10px;margin-top:9px;border-radius:15px}
 .focus-trend figure.chartcard{padding:4px 0}
 .focus-trend .legend{font-size:11px}.focus-chart-narrow{display:block}.focus-chart-wide{display:none}
 .focus .focus-pills summary{padding:2px 6px;min-height:38px}
 .focus-extra,.focus-history{padding:7px 12px!important}.focus table th,.focus table td{font-size:10px;padding:3px 4px}
}
"""

PAGE_SCRIPT = """<div id="tip"></div><script>
const tip = document.getElementById('tip');
document.querySelectorAll('circle, rect.cell').forEach(c => {
  const t = c.querySelector('title');
  if (t) { c.dataset.tip = t.textContent; t.remove(); }
});
document.addEventListener('mousemove', e => {
  const mark = e.target.closest && e.target.closest('circle, rect.cell');
  const text = mark && mark.dataset.tip;
  tip.style.display = text ? 'block' : 'none';
  if (!text) return;
  tip.textContent = text;
  tip.style.left = Math.max(8, Math.min(e.clientX + 12, innerWidth - tip.offsetWidth - 8)) + 'px';
  tip.style.top = (e.clientY + 16) + 'px';
});
</script>"""

STALE_SCRIPT = """<script>
// The hosted page warns when the publisher (the timer on the training VM) has gone quiet for over 20 minutes.
// It monitors the publisher only, not the trainer: a fresh publish says nothing about whether training is running.
fetch('last-publish.json?t=' + Date.now(), {cache: 'no-store'}).then(r => r.json()).then(d => {
  const mins = (Date.now() / 1000 - d.ts) / 60, bad = d.status !== 'ok';
  if (mins < 20 && !bad) return;
  const note = document.getElementById('stale');
  note.textContent = '\\u26a0 ' + (bad ? '上一次更新呢頁失敗咗（' + d.detail + '）。' : '') +
    (mins >= 20 ? '呢頁已經 ' + Math.round(mins) + ' 分鐘冇更新，啲數字可能過時。' : '');
  note.hidden = false;
}).catch(() => {});
</script>"""


def zh_when(t: float) -> str:
    """"12月12日 14:46 巴黎 · 21:46 新加坡": one instant in both time zones, in Chinese."""
    utc = datetime.fromtimestamp(t, timezone.utc)
    paris, sg = utc.astimezone(PARIS), utc.astimezone(SINGAPORE)
    sg_day = f"{sg.month}月{sg.day}日 " if sg.date() != paris.date() else ""
    return f"{paris.month}月{paris.day}日 {paris:%H:%M} 巴黎 · {sg_day}{sg:%H:%M} 新加坡"


def zh_ago(minutes: float) -> str:
    minutes = max(minutes, 0.0)
    if minutes < 60:
        return f"{minutes:.0f} 分鐘前"
    if minutes < 2880:
        return f"{minutes / 60:.0f} 小時前"
    return f"{minutes / 1440:.0f} 日前"


def margin(mean: float, se: float) -> float:
    return 1.96 * se


def whole(value: float) -> str:
    """+12 / -3 / 0, never "-0"."""
    v = round(value)
    return f"{v:+d}" if v else "0"


def per_hour(rows: list[dict], window: int = 3) -> float | None:
    """Training iterations per hour of wall time over the last few versions of one run (scoring time included).

    None when the run has fewer than two versions with an iteration count, or the count did not grow."""
    timed = [r for r in rows if isinstance(r.get("iterations"), (int, float)) and isinstance(r.get("at"), (int, float))]
    if len(timed) < 2:
        return None
    first, last = timed[-1 - min(window, len(timed) - 1)], timed[-1]
    hours = (last["at"] - first["at"]) / 3600
    grown = last["iterations"] - first["iterations"]
    return grown / hours if hours > 0 and grown > 0 else None


def rate_words(rate: float) -> str:
    """"每小時大約訓練 21,700 次", to the nearest hundred."""
    return f"每小時大約訓練 {max(round(rate, -2), 100):,.0f} 次"


def judge(mean: float, se: float) -> tuple[str, str]:
    """A score's colour class and a few words: clearly ahead, clearly behind, or too close to call."""
    m = margin(mean, se)
    if mean - m > 0:
        return "good", "明顯贏"
    if mean + m < 0:
        return "bad", "明顯輸"
    return "even", "未分勝負"


def score_box(who: str, mean: float, se: float, hands: int) -> str:
    kind, words = judge(mean, se)
    m = margin(mean, se)
    return (f'<div class="score"><div class="who">{who}</div>'
            f'<div class="num {kind}">{whole(mean)}<small>bb/100</small></div>'
            f'<div class="pm">±{m:.0f}（{whole(mean - m)} 至 {whole(mean + m)}）</div><div class="hands">{hands:,} 局</div>'
            f'<div class="say {kind}">{words}</div></div>')


BASE_COMPARISON = "對規則機械人：比未訓練基準"
REALPOOL_SCORE = "對模擬真實牌枱對手"
MAIN_SCORES = (("", "對規則機械人"), ("rules_base_", BASE_COMPARISON),
               ("replay_", "重播你嘅真實手牌：bot 減你"))
# Reference only: scripted bots whose play never adjusts, so a version can farm them with one habit. The TAG that
# fights back (styles.CounterTag) adjusts before the flop only; after it, it plays the plain TAG's fixed lines, which a
# trained version learns to beat (3人-R3-v9 gained more from 3-betting it than the plain TAG), so it is reference too.
REFERENCE_SCORES = (("real_", REALPOOL_SCORE), ("counter_", "對識反擊嘅 TAG"), ("tag_", "對 TAG 機械人"), ("lag_", "對 LAG 機械人"),
                    ("aggro_", "對大注詐唬跟注站"), ("shover_", "對全押狂人"), ("pool_", "對混合枱"))


def _has(e: dict, prefix: str) -> bool:
    return isinstance(e.get(f"{prefix}mean"), (int, float)) and isinstance(e.get(f"{prefix}se"), (int, float))


def unpaired_rules(e: dict) -> bool:
    """The 3-seat rules + EV score plays its two directions on different deals (exploit._head_to_head), so its
    error bar is far wider than the duplicate scores' and its scale differs; say so wherever it is shown."""
    return e.get("series") == "exploit"


def replay_note(e: dict) -> str:
    """What the replay of the player's own hands measured, in a line under the boxes (totals only)."""
    if not _has(e, "replay_"):
        return ""
    parts = [f"bot 喺你打過嘅 {e.get('replay_hands', 0)} 手牌度代你打，同你真實結果比（運氣已扣除；正數即係 bot 打得好過你）"]
    if isinstance(e.get("replay_advisor_mean"), (int, float)):
        parts.append(f"跟足建議打就係 {e['replay_advisor_mean']:+.0f}")
    if isinstance(e.get("replay_notfold"), (int, float)) and isinstance(e.get("replay_you_notfold"), (int, float)):
        parts.append(f"第一個翻牌前決定唔棄牌：bot {e['replay_notfold']:.0f}%，你 {e['replay_you_notfold']:.0f}%")
    if isinstance(e.get("replay_agree"), (int, float)):
        parts.append(f"同你揀同一類動作 {e['replay_agree']:.0f}%")
    if e.get("replay_added_later"):
        parts.append("呢個版本嘅重播係之後補做")
    return f'<p class="meta">{html.escape("；".join(parts))}。</p>'


def score_boxes(e: dict) -> str:
    boxes = []
    for prefix, who in MAIN_SCORES:
        if _has(e, prefix):
            hands = e.get("hands" if not prefix else f"{prefix}hands", 0)
            boxes.append(score_box(who, e[f"{prefix}mean"], e[f"{prefix}se"], hands))
    note = replay_note(e) + ('<p class="meta">3 人枱「對規則機械人」嗰個分數，兩邊用唔同嘅牌（冇配對），所以誤差特別大，'
            '亦唔可以同其他分數直接比較。</p>' if unpaired_rules(e) and _has(e, "") else "")
    if _has(e, "rules_base_"):
        note += '<p class="meta">用同一批牌同座位，比較新版同未訓練基準對規則機械人嘅表現。正數代表新版較好。</p>'
    ref = [score_box(who, e[f"{p}mean"], e[f"{p}se"], e.get(f"{p}hands", 0)) for p, who in REFERENCE_SCORES if _has(e, p)]
    ref_block = (f'<div class="ref"><p class="lbl">參考：對模擬同腳本對手嘅分數，反映呢啲測試枱嘅表現。</p>'
                 f'<div class="scores">{"".join(ref)}</div></div>' if ref else "")
    return f'<div class="scores">{"".join(boxes)}</div>{note}{ref_block}'


CHART_MAIN = (("mean", "se", "c0", "對規則機械人"), ("rules_base_mean", "rules_base_se", "c1", BASE_COMPARISON),
              ("replay_mean", "replay_se", "c3", "重播你嘅真實手牌：bot 減你"))
CHART_REFERENCE = (("real_mean", "real_se", "c1", REALPOOL_SCORE), ("counter_mean", "counter_se", "c0", "對識反擊嘅 TAG"), ("tag_mean", "tag_se", "c3", "對 TAG 機械人"),
                   ("lag_mean", "lag_se", "c2", "對 LAG 機械人"), ("aggro_mean", "aggro_se", "c3", "對大注詐唬跟注站"),
                   ("shover_mean", "shover_se", "c2", "對全押狂人"),
                   ("pool_mean", "pool_se", "c1", "對混合枱"))


def run_chart(rows: list[dict], champion_label: str | None = None, lines: tuple = CHART_MAIN,
              title: str = "每個版本嘅分數（bb/100）", *, focused: bool = False,
              latest_ci_only: bool = False, narrow: bool = False) -> str:
    """Each version of one run on x; one line per score in ``lines`` that any version has (headline scores by default,
    so the huge scripted-bot scores do not squash the rules + EV line). Error range is a soft band with capped whiskers."""
    series = [s for s in lines if any(isinstance(r.get(s[0]), (int, float)) for r in rows)]
    points = [(r, key, se, c, name) for key, se, c, name in series for r in rows
              if isinstance(r.get(key), (int, float)) and isinstance(r.get(se), (int, float))]
    if not points:
        return ""
    w, h, left, bottom = (344, 166, 42, 24) if narrow else (850, 209, 54, 29) if focused else (640, 260, 52, 36)
    lows = [r[k] - 1.96 * r[s] for r, k, s, _, _ in points] + [0.0]
    highs = [r[k] + 1.96 * r[s] for r, k, s, _, _ in points] + [0.0]
    pad = (max(highs) - min(lows)) * 0.1 or 1
    y0, y1 = min(lows) - pad, max(highs) + pad
    at = lambda r: r.get("run_version", r.get("version", 0))  # noqa: E731
    v0, v1 = at(rows[0]), at(rows[-1])
    span = max(v1 - v0, 1)

    def x(v: float) -> float:
        return left + 16 + (v - v0) / span * (w - left - 48) if v1 != v0 else (left + w) / 2

    def y(v: float) -> float:
        return 16 + (y1 - v) / (y1 - y0) * (h - bottom - 16)

    zero, right = y(0), w - 12
    step = max(10 ** math.floor(math.log10((y1 - y0) / 4 or 1)), 1)
    step *= next(m for m in (1, 2, 2.5, 5, 10) if (y1 - y0) / (step * m) <= 5)
    ticks, t = [], math.ceil(y0 / step) * step
    while t <= y1:
        ticks.append(t)
        t += step
    grid = "".join(f'<line class="grid" x1="{left}" x2="{right}" y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
                   f'<text x="{left - 8}" y="{y(v) + 4:.1f}" text-anchor="end">{v:+.0f}</text>'
                   for v in ticks if abs(y(v) - zero) > 12)
    grid += (f'<line class="zero" x1="{left}" x2="{right}" y1="{zero:.1f}" y2="{zero:.1f}"/>'
             f'<text x="{left - 8}" y="{zero + 4:.1f}" text-anchor="end">0</text>')
    marks = ""
    for key, se, c, name in series:
        mine = [r for r in rows if isinstance(r.get(key), (int, float)) and isinstance(r.get(se), (int, float))]
        if len(mine) > 1:
            upper = [f"{x(at(r)):.1f},{y(r[key] + 1.96 * r[se]):.1f}" for r in mine]
            lower = [f"{x(at(r)):.1f},{y(r[key] - 1.96 * r[se]):.1f}" for r in reversed(mine)]
            if not focused:
                marks += f'<polygon class="band" points="{" ".join(upper + lower)}" style="fill:var(--{c})"/>'
            marks += f'<polyline points="{" ".join(f"{x(at(r)):.1f},{y(r[key]):.1f}" for r in mine)}" style="stroke:var(--{c})"/>'
        for r in mine:
            px, m = x(at(r)), 1.96 * r[se]
            crown = "（冠軍）" if champion_label and r.get("label") == champion_label else ""
            tip = f"{r.get('label', '')}{crown} {name}：{r[key]:+.1f} ± {m:.1f} bb/100 · {zh_when(r['at'])}"
            lo, hi = y(r[key] - m), y(r[key] + m)
            if not latest_ci_only or r is mine[-1]:
                err_class = "err focus-selected" if focused and r is mine[-1] else "err"
                marks += (f'<path class="{err_class}" style="stroke:var(--{c})" d="M{px - 4:.1f} {hi:.1f}H{px + 4:.1f}'
                          f'M{px:.1f} {hi:.1f}V{lo:.1f}M{px - 4:.1f} {lo:.1f}H{px + 4:.1f}"/>')
            marks += f'<circle class="end" style="fill:var(--{c})" cx="{px:.1f}" cy="{y(r[key]):.1f}"><title>{html.escape(tip)}</circle>'
        last = mine[-1]
        lx, ly = x(at(last)), y(last[key])
        if not focused:
            marks += (f'<circle class="latest" style="stroke:var(--{c})" cx="{lx:.1f}" cy="{ly:.1f}" r="9"/>'
                      f'<text class="val" x="{lx:.1f}" y="{ly - 16:.1f}" text-anchor="{"end" if lx > w - 60 else "middle"}">{last[key]:+.0f}</text>')
    name = lambda r: r.get("label", f"v{r.get('version', 0)}").rsplit("-", 1)[-1]  # noqa: E731
    skip = max(1, math.ceil(len(rows) / (5 if narrow else 10)))
    axis = "".join(f'<text class="xl" x="{x(at(r)):.1f}" y="{h - 10}" text-anchor="middle">{html.escape(name(r))}</text>'
                   for i, r in enumerate(rows) if i % skip == 0 or i == len(rows) - 1)
    legend = "".join(f'<span><i class="key {c}"></i>{n}</span>' for _, _, c, n in series)
    note = ("只顯示最新版本 95% 區間；可展開全部" if focused and latest_ci_only else
            "顯示全部 95% 區間，冇截短" if focused else "陰影同短橫線 = 誤差範圍")
    return (f'<figure class="chartcard"><figcaption>{title}</figcaption>'
            f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="每個版本嘅分數">{grid}{marks}{axis}</svg>'
            f'<div class="legend">{legend}<span>{note} · 虛線 = 0（打和）</span></div></figure>')


def reference_chart(rows: list[dict], champion_label: str | None = None) -> str:
    """The scripted-bot scores per version, folded away under the main chart."""
    chart = run_chart(rows, champion_label, CHART_REFERENCE)
    return (f'<details><summary>參考圖：對腳本機械人（TAG、LAG、混合枱等）</summary>{chart}</details>' if chart else "")


def collect_runs(histories: list[tuple[str, list[dict] | None]]) -> dict[int, list[dict]]:
    """Every training run of every history, by table size, oldest first: {"rows", "name", "champion"}.

    A malformed history is left out (and logged) so the rest of the page still publishes."""
    tables: dict[int, list[dict]] = {}
    for name, history in histories:
        try:
            rows = [r for r in history or [] if isinstance(r, dict) and all(k in r for k in ("mean", "se", "at", "version"))
                    and all(isinstance(r[k], (int, float)) for k in ("mean", "se", "at"))]
            if not rows:
                continue
            champ = runs.champion(rows, name)
            for group in runs.runs(rows, name):
                tables.setdefault(runs.table_of(group[-1]), []).append(
                    {"rows": group, "name": runs.run_name(group[-1]), "history": name,
                     "champion": champ["label"] if champ else None})
        except Exception as exc:  # a half-written history must not take the page down with it
            print(f"{name} not shown: {exc!r}", file=sys.stderr)
    for groups in tables.values():
        groups.sort(key=lambda g: g["rows"][-1]["at"])
    return tables


def _when_lines(ts: float) -> str:
    """zh_when split over two lines: Paris, then Singapore."""
    paris, _, sg = zh_when(ts).partition(" · ")
    return f"{paris}<small>{sg}</small>" if sg else paris


def run_card(run: dict, now: float, *, include_charts: bool = True, archived: bool = False) -> str:
    """The newest run of one table: is it training, its latest scores, a chart of its versions, and the details."""
    rows, first, latest = run["rows"], run["rows"][0], run["rows"][-1]
    players = runs.table_of(latest)
    age = (now - latest["at"]) / 60
    pill = ('<span class="pill live">訓練緊</span>' if age < ACTIVE_HOURS * 60
            else f'<span class="pill off">{zh_ago(age)}之後冇新分數，可能停咗</span>')
    if archived:
        pill = '<span class="pill off">歷史紀錄</span>'
    champ = run["champion"] if any(r.get("label") == run["champion"] for r in rows) else None
    crown = f'<p class="plain">冠軍：{html.escape(champ)}（而家訓練時用嚟做對手嘅最強版本）</p>' if champ else ""
    if archived and champ:
        crown = f'<p class="plain">冠軍：{html.escape(champ)}（當時訓練用嘅對手版本）</p>'
    start = ""
    if first.get("run_version") == 0 and latest is not first:
        start = f'起點（{html.escape(first["label"])}，今輪訓練之前）對規則機械人係 {whole(first["mean"])}。'
    elif latest is first and latest.get("run_version") == 0:
        start = "暫時只有起點（今輪訓練之前）嘅分數，訓練後嘅版本評完分就會出現。"
    settings = (f'設定：{html.escape(runs.describe(latest["settings"]))}。'
                if isinstance(latest.get("settings"), dict) else "")
    rate = per_hour(rows)
    done = [f"已訓練 {latest['iterations']:,} 次"] if latest.get("iterations") else []
    if rate:
        done.append(f"{rate_words(rate)}（計埋評分時間，用最近幾個版本計）")
    if latest.get("spots_overridden"):
        done.append(f"學識 {latest['spots_overridden']:,} 個情況")
    how = (f'<details><summary>呢枱點樣訓練？</summary><p class="plain">AI 喺 {players} 人枱學打，每隔大約一個鐘出一個新版本再評分。'
           f'{settings}{start}</p>' + (f'<p class="meta">{" · ".join(done)}</p>' if done else "") + "</details>")
    charts = run_chart(rows, champ) + reference_chart(rows, champ) if include_charts else ""
    return (f'<div class="card" id="run-{players}"><div class="head"><h3>{ZH_TABLE.get(players, f"{players} 人枱")}</h3>{pill}</div>'
            f'<dl class="facts"><div><dt>最新版本</dt><dd><b>{html.escape(latest["label"])}</b></dd></div>'
            + (f'<div title="用最近幾個版本計，包埋評分時間"><dt>訓練速度</dt><dd>{rate_words(rate)}</dd></div>' if rate else "")
            + f'<div><dt>呢輪開始</dt><dd>{_when_lines(first["at"])}</dd></div></dl>'
            f'{score_boxes(latest)}{crown}{charts}{how}'
            f'<p class="meta">最後評分：{zh_when(latest["at"])}（{zh_ago(age)}）</p></div>')


def old_run(run: dict) -> str:
    rows, latest = run["rows"], run["rows"][-1]
    players = runs.table_of(latest)
    champ = run["champion"] if any(r.get("label") == run["champion"] for r in rows) else None
    return (f'<div class="old"><h4>{ZH_TABLE.get(players, f"{players} 人枱")} · {html.escape(run["name"])}</h4>'
            f'<p class="meta">{zh_when(rows[0]["at"])} 至 {zh_when(latest["at"])} · 最後版本 {html.escape(latest["label"])}'
            f'{" · 冠軍 " + html.escape(champ) if champ else ""}</p>{score_boxes(latest)}{run_chart(rows, champ)}'
            f'{reference_chart(rows, champ)}</div>')


def computer_tiles(doc: dict | None, now: float) -> str:
    host = (doc or {}).get("host") or {}
    if not host:
        return ""
    updated = datetime.fromisoformat(doc["updated"]).timestamp() if doc.get("updated") else 0
    stale = (f'<p class="warn">⚠ 訓練電腦 {zh_ago((now - updated) / 60)}之後冇再報告，下面數字可能過時。</p>'
             if updated and (now - updated) / 60 > HOST_STALE_MINUTES else "")
    cpu, total, used = host.get("cpu_percent"), host.get("memory_total_gb"), host.get("memory_used_gb")
    tiles = []
    if isinstance(cpu, (int, float)):
        tiles.append(f'<div class="tile"><span>電腦忙碌程度</span><strong>{cpu:.0f}%</strong>'
                     f'<small>{host.get("cores", "?")} 個核心 · 呢個係成部電腦嘅使用量，唔能夠證明訓練行緊</small>'
                     f'<div class="bar"><i style="width:{min(cpu, 100):.0f}%"></i></div></div>')
    if isinstance(used, (int, float)) and isinstance(total, (int, float)) and total:
        tiles.append(f'<div class="tile"><span>記憶體</span><strong>{used:.1f} / {total:.0f} GB</strong>'
                     f'<small>用滿會令訓練變慢或者停</small><div class="bar"><i style="width:{min(used / total, 1):.0%}"></i></div></div>')
    if isinstance(host.get("uptime_seconds"), (int, float)):
        tiles.append(f'<div class="tile"><span>連續開機</span><strong>{host["uptime_seconds"] / 86400:.1f} 日</strong>'
                     f'<small>Oracle 雲端電腦</small></div>')
    return stale + (f'<div class="tiles">{"".join(tiles)}</div>' if tiles else "")


BOT_NAMES = {"rules": ("規則機械人", "建議工具用嗰套"), "tag": ("TAG 機械人", "緊兇"), "lag": ("LAG 機械人", "鬆兇"),
             "nit": ("Nit 機械人", "好縮"), "station": ("跟注站", "成日跟"), "raiser": ("狂加注機械人", "測試用")}
BOT_COLUMNS = (("vpip", "VPIP"), ("pfr", "PFR"), ("won", "贏"), ("cbet", "C-Bet"),
               ("threebet", "3-bet"), ("wtsd", "WT"), ("wsd", "WSD"),
               # leak checks: no "common range" on these, so they are never coloured
               ("blind_threebet", "盲位 3-bet"), ("fold_to_threebet", "被 3-bet 棄牌"),
               ("fold_to_half_pot", "對半池注棄牌"), ("river_bluff", "河牌詐唬"))
# Rough ranges for a solid human regular (bb/100 trackers' rule of thumb); short-handed play is much looser.
NORMAL = {9: {"vpip": (18, 28), "pfr": (13, 22), "cbet": (50, 75), "threebet": (4, 10), "wtsd": (22, 32), "wsd": (47, 56)},
          6: {"vpip": (22, 30), "pfr": (17, 25), "cbet": (50, 75), "threebet": (6, 12), "wtsd": (24, 33), "wsd": (47, 56)},
          3: {"vpip": (40, 65), "pfr": (30, 50), "cbet": (50, 75), "threebet": (10, 22), "wtsd": (22, 35), "wsd": (47, 57)}}


def strongest(groups: list[dict]) -> tuple[dict, str] | None:
    """The version of one table size whose play stats to show: the champion when it has stats, otherwise the
    version with the best rules + EV score (the headline score; scripted-bot scores are left out)."""
    champs = {g["champion"] for g in groups if g.get("champion")}
    rows = [r for g in groups for r in g["rows"] if isinstance(r.get("stats"), dict)]
    if not rows:
        return None
    for r in reversed(rows):
        if r.get("label") in champs:
            return r, "冠軍"
    def avg(r: dict) -> float:
        got = [r[k] for k in ("mean",) if isinstance(r.get(k), (int, float))]
        return sum(got) / len(got)
    best = max(rows, key=avg)
    return best, "平均分最高"


def hands_words(stats: dict) -> str:
    n = stats.get("hands")
    return f"{n:,.0f} 局" if isinstance(n, (int, float)) else ""


def stat_cells(stats: dict, players: int) -> str:
    """One cell per stat; a value outside a regular's range gets a coloured chip with ▲ (high) or ▼ (low)."""
    cells = []
    for key, _ in BOT_COLUMNS:
        v = stats.get(key)
        if not isinstance(v, (int, float)):
            cells.append('<td class="n"><span class="v na">–</span></td>')
            continue
        lo, hi = NORMAL.get(players, {}).get(key, (None, None))
        kind = " hi" if hi is not None and v > hi else " lo" if lo is not None and v < lo else ""
        cells.append(f'<td class="n"><span class="v{kind}">{v:.1f}%</span></td>')
    return "".join(cells)


def bot_table(players: int, ai: tuple[dict, str] | None, bots: dict | None) -> str:
    """One table size: the strongest AI version first, then every rule opponent. Each header shows a regular's range."""
    norm = NORMAL.get(players, {})
    head = "".join(f'<th class="n">{name}<small>{f"常見 {norm[k][0]}–{norm[k][1]}%" if k in norm else "&nbsp;"}</small></th>'
                   for k, name in BOT_COLUMNS)
    rows = []
    for key, (name, style) in BOT_NAMES.items():
        stats = (bots or {}).get(key)
        if isinstance(stats, dict):
            sub = " · ".join(w for w in (style, hands_words(stats)) if w)
            rows.append(f'<tr><td class="who"><b>{name}</b><small>{sub}</small></td>{stat_cells(stats, players)}</tr>')
    notes = []
    if ai:
        row, why = ai
        sub = " · ".join(w for w in (why, hands_words(row["stats"])) if w)
        ai_row = (f'<tr class="ai"><td class="who"><span class="aitag">AI</span><b>{html.escape(row.get("label") or "")}</b>'
                  f'<small>{sub}</small></td>{stat_cells(row["stats"], players)}</tr>')
        if rows:
            ai_row += f'<tr class="sep"><td colspan="{len(BOT_COLUMNS) + 1}">對手機械人</td></tr>'
        rows.insert(0, ai_row)
        pick = ("佢係冠軍。" if why == "冠軍" else "未有冠軍，所以揀咗對規則機械人分數最高嘅版本。")
        notes.append(f'AI 用 {html.escape(row.get("label") or "")}：{pick}數字喺 {zh_when(row["at"])} 評分時量度。')
    if not rows:
        return ""
    legend = ('<div class="blegend"><span><span class="v hi">偏高</span></span><span><span class="v lo">偏低</span></span>'
              '<span>即係超出表頭灰色細字嘅真人好玩家常見範圍</span><span class="swipe">· 左右掃可以睇晒</span></div>')
    return (f'<div class="card"><div class="head"><h3>{ZH_TABLE.get(players, f"{players} 人枱")}</h3></div>'
            f'<div class="bt"><table class="bots"><thead><tr><th>Bot</th>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>{legend}'
            + (f'<p class="meta">{" ".join(notes)}</p>' if notes else "") + "</div>")


SIZE_WORDS = {"half": "半池", "pot": "一池", "allin": "全下"}
STREET_WORDS = (("flop", "翻牌"), ("turn", "轉牌"), ("river", "河牌"))
TELL_MIN = 30  # uses of a size before its numbers are worth flagging


def size_words(name: str) -> str:
    raise_ = name.startswith("raise-")
    base = name.removeprefix("raise-")
    return ("加注 " if raise_ else "落注 ") + SIZE_WORDS.get(base, base)


def sizing_tells(sizing: dict) -> list[str]:
    """Plain warnings where a size gives the hand away: river bets of one size almost all bluffs or almost never,
    or sizes on one street that win at showdown at very different rates."""
    out = []
    river = sizing.get("river") or {}
    for name, row in river.items():
        b = row.get("bluff")
        if row.get("uses", 0) >= TELL_MIN and isinstance(b, (int, float)) and (b >= 70 or b <= 5):
            out.append(f"河牌{size_words(name)}有 {b:.0f}% 係詐唬：對手可以" + ("見呢個注就跟。" if b >= 70 else "見呢個注就棄牌。"))
    for street, word in STREET_WORDS:
        rows = [(n, r) for n, r in (sizing.get(street) or {}).items()
                if r.get("showdowns", 0) >= TELL_MIN and isinstance(r.get("wsd"), (int, float))]
        if len(rows) >= 2:
            lo, hi = min(rows, key=lambda t: t[1]["wsd"]), max(rows, key=lambda t: t[1]["wsd"])
            if hi[1]["wsd"] - lo[1]["wsd"] >= 30:
                out.append(f"{word}{size_words(hi[0])}攤牌贏 {hi[1]['wsd']:.0f}%，{size_words(lo[0])}只贏 "
                           f"{lo[1]['wsd']:.0f}%：注碼大細透露咗牌力。")
    return out


def sizing_card(players: int, ai: tuple[dict, str] | None) -> str:
    """The AI's bet sizes after the flop, street by street: how often, how often a bluff (river), showdown wins and
    bet-then-fold, so a size that gives the hand away shows."""
    if not ai or not isinstance(ai[0].get("stats"), dict) or not isinstance(ai[0]["stats"].get("sizing"), dict):
        return ""
    row, sizing = ai[0], ai[0]["stats"]["sizing"]
    body = []
    for street, word in STREET_WORDS:
        for i, (name, r) in enumerate((sizing.get(street) or {}).items()):
            cell = lambda v: f"{v:.0f}%" if isinstance(v, (int, float)) else "–"  # noqa: E731
            body.append(f'<tr><td class="who">{word if i == 0 else ""}</td><td>{size_words(name)}</td>'
                        f'<td class="n">{cell(r.get("share"))}<small>{r.get("uses", 0)} 次</small></td>'
                        f'<td class="n">{cell(r.get("bluff"))}</td>'
                        f'<td class="n">{cell(r.get("wsd"))}<small>{r.get("showdowns", 0)} 次攤牌</small></td>'
                        f'<td class="n">{cell(r.get("bet_fold"))}</td></tr>')
    if not body:
        return ""
    tells = sizing_tells(sizing)
    say = ("".join(f"<li>{html.escape(t)}</li>" for t in tells))
    return (f'<div class="card"><div class="head"><h3>{ZH_TABLE.get(players, f"{players} 人枱")}：注碼有冇露底？'
            f'</h3></div><p class="plain">{html.escape(row.get("label") or "")} 翻牌後每種注碼：用幾多（佔嗰條街落注嘅比例）、'
            f'河牌嗰注有幾多係詐唬、俾人跟到攤牌時贏幾多、落注後再被加注而棄牌幾多。'
            f'好嘅打法每種注碼都有大牌同詐唬，攤牌贏率唔會差太遠。</p>'
            f'<div class="bt"><table class="bots"><thead><tr><th>街</th><th>注碼</th><th class="n">用幾多</th>'
            f'<th class="n">河牌詐唬</th><th class="n">攤牌贏</th><th class="n">落注後棄牌</th></tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>'
            + (f'<ul class="plain">{say}</ul>' if tells else
               f'<p class="meta">每種注碼用夠 {TELL_MIN} 次先會判斷；而家冇明顯露底。</p>') + '</div>')


def bots_section(tables: dict[int, list[dict]], bots_doc: dict | None) -> str:
    """Every bot's play stats side by side, per table size, so a leak shows as an odd number."""
    measured = (bots_doc or {}).get("tables") if isinstance(bots_doc, dict) else None
    measured = measured if isinstance(measured, dict) else {}
    sizes = sorted({int(n) for n in measured if str(n).isdigit()} | set(tables), reverse=True)
    cards = []
    for n in sizes:
        try:
            ai = strongest(tables.get(n, []))
            cards.append(bot_table(n, ai, measured.get(str(n))))
            cards.append(sizing_card(n, ai))
        except Exception as exc:  # odd stats must not stop the page
            print(f"bot stats for {n} not shown: {exc!r}", file=sys.stderr)
    cards = [c for c in cards if c]
    if not cards:
        return ""
    when = (f'機械人嗰幾行喺 {zh_when(bots_doc["at"])} 用最新程式量度，每個打 {bots_doc.get("deals", 0):,} 局；程式一改就會自動重新量。'
            if isinstance(bots_doc, dict) and isinstance(bots_doc.get("at"), (int, float)) else "")
    return ('</div><div data-views="bots"><i id="bots"></i><h2 class="group">每個 bot 點打？</h2>'
            '<p class="plain">同撲克 app 一樣嘅數字：每個 bot 輪流坐每個位，其他位都係規則機械人。'
            '有顏色嘅數字即係超出真人好玩家嘅常見範圍，通常就係漏洞所在。'
            f'C-Bet、3-bet、WT、WSD 係「有機會做嗰陣做咗幾多次」。'
            '盲位 3-bet：喺 SB 或 BB 面對一個加注時再加注；被 3-bet 棄牌：自己加注後被再加注時棄牌；'
            '對半池注棄牌：翻牌後面對大約半池嘅注時棄牌；河牌詐唬：河牌落注或加注之中，手牌冇幫到公牌（最多兩對）嘅比例。'
            f'呢四欄冇常見範圍，所以唔會有顏色。{when}</p>' + "".join(cards))


WORDS = (
    ("bb/100", "每打 100 手牌，平均贏（+）或者輸（−）幾多個大盲注。數字越大越好，0 即係打和。"),
    ("± 誤差", "評分只打咗幾千局，有運氣成份。± 後面係誤差範圍：真實數字有 95% 機會喺呢個範圍入面。範圍包埋 0 就係「未分勝負」。"),
    ("點樣比較", ("每局牌都重打兩次：一次 AI 坐，一次換對手坐同一個位，用同一副牌。分數係 AI 比對手坐同一個位多贏幾多，咁就去咗大部分運氣。"
                 "例外：3 人枱對規則機械人嗰個分數兩邊用唔同嘅牌，所以誤差大好多。")),
    ("主要分數", ("對規則機械人。佢會懲罰單一習慣（例如盲位次次 3-bet），所以最接近真實實力。"
                 "其他對手（識反擊嘅 TAG、TAG、LAG、混合枱）嘅分數只係參考：佢哋翻牌後嘅打法固定，"
                 "AI 學識咗就可以食到好大分，唔代表贏到真人好玩家。")),
    ("識反擊嘅 TAG", "同 TAG 機械人一樣，不過被盲位 3-bet 時會照真人好玩家咁跟注或者 4-bet，唔會成日棄牌。翻牌之後就同 TAG 機械人一樣。"),
    ("規則機械人", "用固定出牌表加勝率計算嚟出手嘅電腦玩家，即係網上撲克建議工具用緊嗰套。"),
    ("TAG 機械人", "照「緊兇」教學表寫成嘅電腦玩家：揀牌好嚴，一入池就加注。佢唔識調整，大盲好少防守，被人再加注多數棄牌，所以好易被狂加注嘅打法食住，尤其喺 3 人枱。呢個分數只係參考，唔代表贏到真人好玩家。"),
    ("混合枱", "一枱有齊幾種常見玩家：TAG、亂打嘅 LAG、好縮嘅 nit、成日跟注嘅 calling station。"),
    ("VPIP / PFR", "VPIP：有落錢玩嘅手牌比例（盲注唔計）。PFR：翻牌前主動加注嘅比例。"),
    ("贏", "贏到錢嘅手牌比例（包括對手棄牌）。"),
    ("C-Bet / 3-bet", "C-Bet：翻牌前加注咗，翻牌再落注。3-bet：對手加注之後再加注。"),
    ("WT / WSD", "WT：睇到翻牌之後一路打到開牌嘅比例。WSD：開牌嗰陣贏嘅比例。"),
    ("唔同枱", "3、6、9 人枱嘅數字唔好直接比較：人少嘅枱每個人玩多好多手，贏輸都大好多。"),
)


# The bar the user set (12 Dec) for the AI to replace rules + EV in their study tool, checked on every new version.
REPLACE_TABLES = (6, 9, 3)  # every table size they play or train
REPLACE_DEALS = 10_000  # deals behind the rules + EV and mixed-table scores
REPLACE_STATS = ("vpip", "pfr", "threebet")  # inside a good regular's range (NORMAL)
REPLACE_OWN = 0.95  # share of decisions the AI makes itself (not rules + EV, not the no-row fallback)
REPLACE_STREAK = 3  # versions in a row that pass the other four


def _clear_win(row: dict, prefix: str) -> bool | None:
    mean, se = row.get(f"{prefix}mean"), row.get(f"{prefix}se")
    if not isinstance(mean, (int, float)) or not isinstance(se, (int, float)):
        return None
    return mean - margin(mean, se) > 0


def replace_checks(row: dict, players: int) -> list[tuple[str, bool | None, str]]:
    """The first four criteria for one scored version: (what, passed — None when not measured —, detail)."""
    checks = []
    rules, pool = _clear_win(row, ""), _clear_win(row, "pool_")
    deals = min(row.get("hands") or 0, row.get("pool_hands") or 0)
    if rules is None or pool is None:
        checks.append(("贏 rules+EV 同混合枱", None, "未有混合枱分數"))
    elif not (rules and pool):
        checks.append(("贏 rules+EV 同混合枱", False, "誤差範圍下限未大過 0"))
    else:
        ok = deals >= REPLACE_DEALS
        checks.append(("贏 rules+EV 同混合枱", ok, "明顯贏" if ok else f"明顯贏，但只打咗 {deals:,} 局（要 {REPLACE_DEALS:,}）"))
    mean, se = row.get("raiser_mean"), row.get("raiser_se")
    if isinstance(mean, (int, float)) and isinstance(se, (int, float)):
        ok = mean - margin(mean, se) <= 0
        checks.append(("唔輸俾狂加注 bot", ok, f"狂加注 bot {whole(mean)} bb/100" + ("" if ok else "，明顯贏 AI")))
    else:
        checks.append(("唔輸俾狂加注 bot", None, "未量"))
    stats, norm = row.get("stats"), NORMAL.get(players, {})
    if isinstance(stats, dict) and all(isinstance(stats.get(k), (int, float)) for k in REPLACE_STATS):
        names = dict(BOT_COLUMNS)
        out = [f"{names[k]} {stats[k]:.0f}%（常見 {norm[k][0]}–{norm[k][1]}）" for k in REPLACE_STATS
               if not norm[k][0] <= stats[k] <= norm[k][1]]
        checks.append(("VPIP、PFR、3-bet 喺正常範圍", not out, "、".join(out) if out else "全部喺範圍內"))
    else:
        checks.append(("VPIP、PFR、3-bet 喺正常範圍", None, "未量"))
    own = row.get("own_share")
    if isinstance(own, (int, float)):
        checks.append(("每個位都由 AI 自己打", own >= REPLACE_OWN, f"{own:.0%} 決定由 AI 自己做（要 {REPLACE_OWN:.0%}）"))
    else:
        checks.append(("每個位都由 AI 自己打", None, "未量"))
    return checks


def replace_card(players: int, run: dict | None) -> str:
    """One table size against the five criteria, for its newest version."""
    name = ZH_TABLE.get(players, f"{players} 人枱")
    if run is None:
        return (f'<div class="card"><div class="head"><h3>{name}</h3><span class="pill off">未開始</span></div>'
                f'<p class="plain">呢個枱未有訓練，所以五項都未達標。</p></div>')
    rows = run["rows"]
    latest = rows[-1]
    checks = replace_checks(latest, players)
    streak = 0
    for r in reversed(rows):
        if all(ok for _, ok, _ in replace_checks(r, players)):
            streak += 1
        else:
            break
    checks.append((f"連續 {REPLACE_STREAK} 個版本過關", streak >= REPLACE_STREAK, f"而家連續 {streak} 個"))
    passed = sum(1 for _, ok, _ in checks if ok)
    mark = {True: ('good', '✓'), False: ('bad', '✗'), None: ('even', '–')}
    items = "".join(f'<li><span class="say {mark[ok][0]}">{mark[ok][1]}</span> <b>{what}</b>：{html.escape(detail)}</li>'
                    for what, ok, detail in checks)
    pill = ('<span class="pill live">達標</span>' if passed == len(checks)
            else f'<span class="pill off">{passed}/{len(checks)} 項達標</span>')
    return (f'<div class="card"><div class="head"><h3>{name}</h3>{pill}</div>'
            f'<p class="sub">最新版本 <b>{html.escape(latest.get("label") or run.get("name") or "")}</b></p><ul class="checks">{items}</ul></div>')


def replace_section(tables: dict[int, list[dict]], *, r6_pending: bool = False) -> str:
    cards = []
    for n in REPLACE_TABLES:
        try:
            if n == 6 and r6_pending:
                cards.append('<div class="card"><div class="head"><h3>6人-R6-V1</h3>'
                             '<span class="pill off">首輪評分待核實</span></div>'
                             '<p class="plain">未有新訓練版本嘅驗證分數，Rules + EV 繼續保留。</p></div>')
            else:
                cards.append(replace_card(n, tables[n][-1] if tables.get(n) else None))
        except Exception as exc:  # a half-written score must not stop the page
            print(f"replace checklist for {n} not shown: {exc!r}", file=sys.stderr)
    return ('</div><div data-views="goals"><i id="goals"></i><h2 class="group">幾時可以取代 rules+EV？</h2>'
            '<p class="plain">AI 要喺 6、9、3 人枱全部過晒呢五項，先可以取代建議工具用緊嘅 rules+EV。'
            '每個新版本評完分都會自動再檢查。✓ 過關，✗ 未過，– 未量。</p>' + "".join(c for c in cards if c))


def headline(run: dict) -> str:
    """One table's newest score, large, for the band at the top of the page."""
    latest = run["rows"][-1]
    players = runs.table_of(latest)
    kind, words = judge(latest["mean"], latest["se"])
    say = {"good": f"比規則機械人坐同一個位，每 100 手多贏 {abs(round(latest['mean']))} 個大盲注",
           "bad": f"比規則機械人坐同一個位，每 100 手少贏 {abs(round(latest['mean']))} 個大盲注",
           "even": "同規則機械人差唔多（差距喺誤差之內）"}[kind]
    tag = ""
    return (f'<div class="headline"><div class="t">{ZH_TABLE.get(players, f"{players} 人枱")} · {html.escape(latest["label"])}</div>'
            f'<div class="big">{whole(latest["mean"])}<small>bb/100</small></div><div class="w">{say}{tag}</div></div>')


def focus_score(row: dict, prefix: str = "") -> tuple[float, float, int | None] | None:
    """Return a displayed estimate, 95% half-width, and actual N. The training-weighted score has no own N."""
    mean, se, hands = (row.get(prefix + k) for k in ("mean", "se", "hands"))
    if not all(type(v) in (int, float) and math.isfinite(v) for v in (mean, se)) or se < 0:
        return None
    if prefix != "mix_" and (type(hands) is not int or hands <= 0):
        return None
    return mean, margin(mean, se), None if prefix == "mix_" else hands


FOCUS_OPPONENTS = (
    ("tag_", "TAG"), ("lag_", "LAG"), ("counter_", "Counter TAG"), ("aggro_", "Aggro"),
    ("shover_", "Shover"), ("real_", "RealPool"), ("pool_", "Population／混合枱"),
    ("mix_", "加權訓練組合"), ("replay_", "真實手牌重播"), ("raiser_", "狂加注測試"),
)


def focus_comparable(row: dict, current: dict, prefix: str) -> bool:
    """Like-for-like by recorded settings, benchmark and actual sample, not proof of paired hands."""
    bench, settings = current.get("bench"), current.get("settings")
    if not isinstance(bench, str) or not bench or "|unknown" in bench or row.get("bench") != bench:
        return False
    if not isinstance(settings, dict) or not settings or row.get("settings") != settings:
        return False
    if row.get("score_protocol") != current.get("score_protocol"):
        return False
    a, b = focus_score(row, prefix), focus_score(current, prefix)
    if a is None or b is None or a[2] != b[2]:
        return False
    if prefix == "replay_":
        return bool(current.get("replay_set") and row.get("replay_set") == current["replay_set"])
    if prefix == "mix_":
        prefixes = ("", "tag_", "lag_", "counter_", "aggro_", "shover_", "real_", "pool_")
        return all((focus_score(row, p) or (None,) * 3)[2] == (focus_score(current, p) or (None,) * 3)[2]
                   for p in prefixes)
    return True


def focus_version(row: dict) -> str:
    return row["label"].split("-", 1)[-1]


def focus_incumbent(group: dict, all_groups: list[dict]) -> str | None:
    """Resolve the actual score-time field, not today's latest or highest score, in the same history."""
    latest = group["rows"][-1]
    field = latest.get("field_version")
    if type(field) is not int or field <= 0 or not group.get("history"):
        return None
    match = [r for g in all_groups if g.get("history") == group["history"] for r in g["rows"]
             if r.get("version") == field and r.get("promoted") is True and r["at"] < latest["at"]]
    return focus_version(match[0]) if len(match) == 1 else None


def focus_score_rows(rows: list[dict], prefix: str, current: dict, *, newest_only: bool = False) -> str:
    cells = []
    for r in rows:
        result = focus_score(r, prefix)
        if result is None:
            continue
        m, e, n = result
        highlight = ' class="focus-current"' if r is current and not newest_only else ''
        count = f"{n:,}" if n is not None else "不適用"
        cells.append(f'<tr{highlight}><th scope="row">{html.escape(focus_version(r))}</th>'
                     f'<td>{m:+.1f}</td><td>{m - e:+.1f} 至 {m + e:+.1f}</td><td>{count}</td></tr>')
    return ('<div class="focus-scroll"><table><thead><tr><th>版本</th><th>bb/100</th><th>95% 區間</th>'
            '<th>局數</th></tr></thead><tbody>' + "".join(cells) + '</tbody></table></div>')


def focus_opponents(rows: list[dict], latest: dict) -> str:
    panels = []
    for prefix, title in FOCUS_OPPONENTS:
        result = focus_score(latest, prefix)
        current = f"{result[0]:+.1f}" if result else "未量度"
        prior = [r for r in reversed(rows[:-1]) if r["at"] < latest["at"] and focus_comparable(r, latest, prefix)][:5]
        if prior:
            avg = math.fsum(focus_score(r, prefix)[0] for r in prior) / len(prior)
            average = f"<b>{avg:+.1f} bb/100</b>"
        else:
            average = "<b>未有可比前版</b>"
        note = {"mix_": "按訓練比例加權嘅分數，冇獨立組合局數。", "pool_": "Population 同混合枱係同一個測試。",
                "real_": "根據實際對手記錄模擬，唔係同真人打。",
                "raiser_": "正數代表狂加注測試對手贏。",
                "replay_": "bot 減你嘅實際結果，只比相同手牌集。"}.get(prefix, "")
        panels.append(f'<details name="focus-opponent"><summary>{title} <span>{current}</span></summary>'
                      f'<div class="focus-record"><p>{note}只比記錄設定、測試識別同樣本一致嘅版本。</p>'
                      f'<p class="focus-average">前版平均 · 唔計 {html.escape(focus_version(latest))} '
                      f'<span>{len(prior)} / 5 版</span>{average}</p>'
                      + (focus_score_rows([latest, *prior], prefix, latest) if result else "<p>本版暫未有分數。</p>")
                      + '</div></details>')
    return ('<section class="card focus-opp" aria-label="其他對手同評分"><h3>其他對手同評分</h3>'
            '<p>揀一項睇本版同最多五個可比前版。</p><div class="focus-pills">' + "".join(panels) + '</div></section>')


def focus_chart(rows: list[dict], latest: dict) -> str:
    score = focus_score(latest)
    if score is None:
        return ""
    recent = [r for r in rows[:-1] if r["at"] < latest["at"] and focus_comparable(r, latest, "")][-8:] + [latest]
    lines = (("mean", "se", "c0", "對 Rules + EV"),)
    name = f"對 Rules + EV · 最近 {len(recent)} 次"
    def charts(latest_ci_only: bool) -> str:
        return "".join(f'<div class="focus-chart-{size}">'
                       + run_chart(recent, lines=lines, title=name, focused=True,
                                   latest_ci_only=latest_ci_only, narrow=size == "narrow") + "</div>"
                       for size in ("wide", "narrow"))

    latest_chart, full_chart = charts(True), charts(False)
    return (f'<section class="card focus-trend"><details class="focus-intervals"><summary>全部 95% 區間</summary>'
            f'{full_chart}</details><div class="focus-latest">{latest_chart}</div>'
            '<details><summary>逐版實測分數、信賴區間同局數</summary>'
            f'{focus_score_rows(list(reversed(recent)), "", latest, newest_only=True)}</details></section>')


def focus_page(groups: list[dict], now: float, *, archived: bool = False, show_rules_chart: bool = True) -> str:
    group, rows = groups[-1], groups[-1]["rows"]
    latest = rows[-1]
    incumbent = focus_incumbent(group, groups)
    field = html.escape(incumbent) if incumbent else "未核實"
    version = html.escape(focus_version(latest))
    rules = focus_score(latest)
    if rules is not None:
        m, e, h = rules
        score_html = (f'<strong>{m:+.1f} <small>bb/100</small></strong><p>±{e:.1f} · 95% 信賴區間</p>'
                      f'<progress value="{min(h, REPLACE_DEALS)}" max="{REPLACE_DEALS}" aria-label="Rules + EV 局數"></progress>'
                      f'<p><b>{h:,}</b> / {REPLACE_DEALS:,} 局</p>')
    else:
        score_html = '<strong>未量度</strong><p>未有可核對嘅分數同局數。</p>'
    checks = replace_checks(latest, 6)
    streak = 0
    for r in reversed(rows):
        if not all(ok for _, ok, _ in replace_checks(r, 6)):
            break
        streak += 1
    passed = sum(ok is True for _, ok, _ in checks) + (streak >= REPLACE_STREAK)
    directive = "保留 Rules + EV" if passed < 5 else "仍要核對其他枱"
    reasons = "；".join(detail for _, ok, detail in checks if ok is not True)
    base = focus_score(latest, "rules_base_")
    base_note = (f"{base[0]:+.1f} ±{base[1]:.1f} bb/100（95% 區間），{base[2]:,} 局"
                 if base and base[2] == latest.get("hands") else "未有同牌結果")
    prev = html.escape(focus_version(rows[-2])) if len(rows) > 1 else "未有前版"
    context = "歷史評分 · " if archived or not show_rules_chart else ""
    return (f'<section data-views="overview r6" class="focus"><p class="focus-fresh">6 人枱 · {context}{version} · '
            f'評分：{zh_when(latest["at"])}<br>頁面更新：{zh_when(now)}</p>'
            '<div class="focus-summary">'
            '<article class="card"><h3>今代 vs 現任冠軍</h3>'
            f'<strong>未有同牌結果</strong><p>{version} 對 {field} · 評分當時嘅訓練在位版本</p>'
            '<p>配對差額、95% 區間同局數：—</p></article>'
            f'<article class="card"><h3>對 Rules + EV</h3>{score_html}</article>'
            f'<article class="card"><h3>換版條件 · 6 人枱</h3><strong>{directive}</strong>'
            f'<p><b>{passed} / 5</b> 項達標 · 連續 {streak} / {REPLACE_STREAK} 版</p>'
            f'<p>{html.escape(reasons)}</p></article></div>'
            + (focus_chart(rows, latest) if show_rules_chart else "")
            + focus_opponents(rows, latest)
            + '<details class="big focus-extra"><summary>換版門檻同配對參考</summary>'
            + replace_card(6, group)
            + f'<p>基準 A（唔係現任冠軍）：{base_note}。同牌對上一版（{prev}）：未有已驗證結果。</p>'
            '<p>配對測試要用同一批牌、座位及計分方法，唔能用兩個獨立分數相減代替。頁面更新時間唔代表存檔已驗證。</p>'
            '</details></section>')


def fixed_deals_card(doc: object) -> str:
    """Optional public aggregates only. This diagnostic is never an input to scoring or promotion."""
    if (not isinstance(doc, dict) or set(doc) != {"schema", "panel_id", "as_of", "candidate", "incumbent", "panels"}
            or type(doc["schema"]) is not int or doc["schema"] != 1
            or doc["panel_id"] != "ce09c9032d4f0c602890efabcd3bfab5"):
        return ""
    day, panels = doc["as_of"], doc["panels"]
    if not isinstance(day, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
        return ""
    try:
        datetime.strptime(day, "%Y-%m-%d")
    except ValueError:
        return ""
    names = [doc["candidate"], doc["incumbent"]]
    if not all(isinstance(v, str) and re.fullmatch(r"(?:6人-)?R[1-9][0-9]{0,2}-[vV][1-9][0-9]{0,3}", v) for v in names):
        return ""
    if names[0].removeprefix("6人-").upper() == names[1].removeprefix("6人-").upper():
        return ""
    if not isinstance(panels, dict) or not panels or set(panels) - {"rules", "direct"}:
        return ""
    candidate, incumbent = map(html.escape, names)
    parts = []
    for mode, title in (("rules", "各自對 5 個 Rules+EV 對手"), ("direct", "同枱對打，另加 4 個 Rules+EV 對手")):
        if mode not in panels:
            parts.append(f"<p><b>{title}</b>：暫未有核實結果。</p>")
            continue
        row = panels[mode]
        if (not isinstance(row, dict) or set(row) != {"deals", "candidate", "incumbent", "difference", "ci95"}
                or type(row["deals"]) is not int or row["deals"] != 1000
                or not isinstance(row["ci95"], list) or len(row["ci95"]) != 2):
            return ""
        a, b, diff = row["candidate"], row["incumbent"], row["difference"]
        lo, hi = row["ci95"]
        if (not all(type(x) in (int, float) and -100000 <= x <= 100000 for x in (a, b, diff, lo, hi))
                or not lo <= diff <= hi or abs(a - b - diff) > 0.020001):
            return ""
        parts.append(f"<p><b>{title}</b><br>{candidate} {a:+.2f}；{incumbent} {b:+.2f}。"
                     f"<br>新減舊：<b>{diff:+.2f}</b>（同牌配對 95% 區間：{lo:+.2f} 至 {hi:+.2f}）。</p>")
    return ('<section class="card" data-views="overview r6" aria-labelledby="fixed-1000">'
            '<h2 id="fixed-1000">Same 1,000 Deals · 固定 1,000 局</h2>'
            f'<p>兩個版本重打同一批 1,000 副牌並輪換座位。單位：bb/100（每 100 局嘅大盲注數）。'
            f'更新日期：<time datetime="{day}">{day}</time>。</p>' + "".join(parts)
            + '<p>只用嚟睇改版前後嘅差別；重用舊牌，唔係新牌測試，亦唔會決定升級。模擬對手，未計抽水。</p></section>')


def forward_benchmark_plot(points: list[tuple[str, float, float, float]]) -> str:
    """Compare policies on one cohort; the table below gives the exact numbers."""
    lo = min(0, *(low for _, _, low, _ in points))
    hi = max(0, *(high for _, _, _, high in points))
    pad = (hi - lo) * .08 or 1
    start, end = lo - pad, hi + pad
    w, left, right = 368, 118, 348
    axis = len(points) * 30 + 12

    def x(value: float) -> float:
        return left + (value - start) / (end - start) * (right - left)

    base = 10 ** math.floor(math.log10((end - start) / 4))
    step = base * next(k for k in (1, 2, 2.5, 5, 10) if (end - start) <= 5 * base * k)
    ticks = []
    for i in range(math.ceil(start / step), math.floor(end / step) + 1):
        value = i * step
        px = x(value)
        label = f"{value:+g}" if i else "0"
        ticks.append(f'<line class="{"grid" if i else "zero"}" x1="{px:.2f}" x2="{px:.2f}" y1="8" y2="{axis}"/>'
                     f'<text x="{px:.2f}" y="{axis + 17}" text-anchor="middle" style="font-size:14px">{label}</text>')
    marks = []
    for i, (name, mean, low, high) in enumerate(points):
        y, a, b = 24 + 30 * i, x(low), x(high)
        marks.append(f'<text x="5" y="{y + 5}" style="font-size:15px;fill:var(--ink)">{html.escape(name)}</text>'
                     f'<path class="err" style="stroke:var(--c0);opacity:1" '
                     f'd="M{a:.2f} {y}H{b:.2f}M{a:.2f} {y-4}v8M{b:.2f} {y-4}v8"/>'
                     f'<circle cx="{x(mean):.2f}" cy="{y}" r="4" style="fill:var(--c0)"/>')
    return ('<figure class="chartcard r6-forward-plot" style="margin-inline:0">'
            '<figcaption>同牌比較（bb/100）· 圓點係分數，橫線係 95% 區間，虛線係 0</figcaption>'
            f'<svg viewBox="0 0 {w} {axis + 24}" role="img" aria-label="同牌分數比較；確實數值見下表" '
            f'style="max-height:210px">{"".join(ticks + marks)}</svg></figure>')


def forward_benchmark_card(doc: object) -> str:
    """A separate public comparison. Never feeds official score history or promotion."""
    if (not isinstance(doc, dict)
            or set(doc) not in ({"schema", "deals", "rotations", "checked_prior_layouts", "original", "trained"},
                                {"schema", "deals", "rotations", "checked_prior_layouts", "original", "trained", "v1_retrospective"})
            or type(doc["schema"]) is not int or doc["schema"] != 1
            or type(doc["deals"]) is not int or doc["deals"] != 10_000
            or type(doc["rotations"]) is not int or doc["rotations"] != 6
            or type(doc["checked_prior_layouts"]) is not int or not 1 <= doc["checked_prior_layouts"] <= 100_000_000):
        return ""
    trained = doc["trained"]
    if (not isinstance(trained, dict) or set(trained) != {"version", "traversals_per_seat", "bb100", "ci95"}
            or type(trained["version"]) is not int or not 2 <= trained["version"] <= 9999
            or type(trained["traversals_per_seat"]) is not int or not 1 <= trained["traversals_per_seat"] <= 10**12):
        return ""
    version = trained["version"]
    rows = [
        ("原始凍結 R6-A", "原始 R6-A", doc["original"]),
        (f"訓練後 R6 V{version}（每個座位 {trained['traversals_per_seat']:,} 次走訪）", f"訓練版 V{version}",
         {k: trained[k] for k in ("bb100", "ci95")}),
    ]
    if "v1_retrospective" in doc:
        rows.append(("R6 V1（同牌回看，唔係新牌測試）", "V1 同牌回看", doc["v1_retrospective"]))
    cells, points = [], []
    for label, short, row in rows:
        if (not isinstance(row, dict) or set(row) != {"bb100", "ci95"}
                or not isinstance(row["ci95"], list) or len(row["ci95"]) != 2):
            return ""
        mean = row["bb100"]
        low, high = row["ci95"]
        if not all(type(v) in (int, float) and -60_000 <= v <= 60_000 for v in (mean, low, high)) or not low <= mean <= high:
            return ""
        points.append((short, mean, low, high))
        cells.append(f'<tr><th scope="row">{label}</th><td>{mean:+.2f}</td>'
                     f'<td>{low:+.2f} 至 {high:+.2f}</td></tr>')
    v1_note = ("" if "v1_retrospective" in doc else
               '<p>同一批牌嘅 V1 回看：暫未有核實結果。</p>')
    return (f'<section class="card" data-views="overview r6" aria-labelledby="r6-forward-benchmark">'
            f'<h2 id="r6-forward-benchmark">R6 V{version} · New 10,000-deal benchmark</h2>'
            '<p>原始 R6-A 同訓練版鎖定後先抽 10,000 副牌；六人枱、100 BB、六個座位輪換，'
            '各自對同樣五個固定 Rules+EV 對手。未計抽水。</p>'
            + forward_benchmark_plot(points)
            + '<div class="focus-scroll"><table><thead><tr><th scope="col">版本</th><th scope="col">bb/100</th>'
            '<th scope="col">95% 區間</th></tr></thead><tbody>' + "".join(cells) + '</tbody></table></div>'
            + v1_note + f'<p>同已找回嘅 {doc["checked_prior_layouts"]:,} 副牌核對，冇重疊；較舊紀錄唔齊。'
            '呢批牌同歷史 V1 核實評分用嘅唔同，唔好將兩張卡嘅分數直接比較。</p>'
            '<p>只係模擬評分；唔代表真人對戰結果、升級或部署。</p></section>')


def forward_benchmark_read(path: Path) -> object:
    def distinct(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("duplicate field in forward benchmark")
        return obj

    with path.open("rb") as src:
        raw = src.read(4097)
    if not 0 < len(raw) <= 4096:
        raise ValueError("invalid forward benchmark size")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=distinct)


def r6_cycle_card(doc: object, now: float) -> str:
    """The six-hour live-checkpoint score (r6_cycle.py). Its own card: never official history or promotion."""
    if not isinstance(doc, dict):
        return ""
    from r6_cycle import row_html
    rows, last = doc["rows"], doc["last_attempt"]
    scored = datetime.fromisoformat(rows[-1]["scored_utc"].replace("Z", "+00:00")).timestamp() if rows else None
    warnings = []
    if last["status"] != "ok":
        kind = "跳過咗" if last["status"] == "skipped" else "失敗"
        warnings.append(f'最近一次{kind}（{last["reason"]}）。下面保留上次成功嘅分數。')
    if scored is None:
        warnings.append("未有成功嘅評分。")
    elif now - scored > 8 * 3600:
        warnings.append("上次成功評分已超過 8 個鐘。")
    body = "".join(f'<p class="warn">⚠️ {w}</p>' for w in warnings)
    if rows:
        row = rows[-1]
        boxes = "".join(
            f'<p>{label}<br><b>{row[key]["bb100"]:+.2f} bb/100</b>（95% 區間 '
            f'{row[key]["ci95"][0]:+.2f} 至 {row[key]["ci95"][1]:+.2f}）</p>'
            for key, label in (("difference", "同牌配對差額：訓練版減原始 R6-A"), ("candidate", "訓練緊嘅版本"),
                               ("frozen_r6a", "原始凍結 R6-A")))
        body += (f'<p>上次評分：{zh_when(scored)}</p>{boxes}<div class="focus-scroll"><table><thead><tr>'
                 '<th scope="col">評分時間</th><th scope="col">配對差額</th><th scope="col">訓練版</th>'
                 '<th scope="col">原始 R6-A</th><th scope="col">每座位走訪</th></tr></thead><tbody>'
                 + "".join(row_html(r) for r in reversed(rows[-12:])) + "</tbody></table></div>")
    return ('<section class="card" data-views="overview r6" aria-labelledby="r6-cycle">'
            '<h2 id="r6-cycle">R6 · 每 6 個鐘評分</h2>' + body
            + '<p>訓練照跑，抄一份六個座位嘅存檔；抄完先抽 10,000 副新牌，座位輪換六次，對固定 Rules+EV 對手，'
            '再獨立重新計數。冇重覆牌只係同呢個流程自己嘅紀錄核對過。模擬評分，未計抽水，唔會升級任何版本。</p></section>')


def static_page(data: dict, now: float) -> str:
    """The hosted page from the fetched data (``fetch_static``): what the bot is, how each table's training is going,
    the training computer, and everything that has stopped folded away at the bottom."""
    doc, compare_doc = data.get("doc"), data.get("compare")
    histories = [("exploit-history.json", data.get("exploit")), ("exploit9-history.json", data.get("nine"))]
    others = data.get("others") or {}
    r6_history = "exploit6-r6-history.json"
    # Private checkpoints are not score data. A future, separately approved scorer may publish this dedicated
    # score history; require the locked lineage, protocol and version metadata, never a guess from display labels.
    verified = [r for r in others.get(r6_history) or [] if isinstance(r, dict)
                and r.get("training_lineage") == "r6a-fresh-v1" and r.get("dashboard_verified") is True
                and r.get("score_protocol") == "r6-native-corrected-paired-v1"
                and isinstance(r.get("settings"), dict) and r["settings"].get("players") == 6
                and type(r.get("version")) is int and r["version"] > 0
                and type(r.get("at")) in (int, float) and math.isfinite(r["at"]) and r["at"] >= 1797597741
                and re.fullmatch(r"[a-f0-9]{64}", str(r.get("model_sha256", "")))
                and focus_score(r) is not None and r["hands"] >= REPLACE_DEALS]
    r6_run = None
    public_r6 = data.get("r6_public")
    if public_r6:
        from r6_publish_verified import append_scores
        verified = append_scores(verified, public_r6)
    if verified and len({r["version"] for r in verified}) == len(verified):
        rows = [{**r, "label": f"6人-R6-V{r['version']}"} for r in sorted(verified, key=lambda r: r["version"])]
        r6_run = {"rows": rows, "name": "6人-R6", "history": r6_history, "champion": None}
    histories += sorted((key, rows) for key, rows in others.items() if key != r6_history)
    tables = collect_runs(histories)
    current = sorted(((t, groups[-1]) for t, groups in tables.items()), key=lambda tg: -tg[0])
    # Last verified deployment, not a live heartbeat and never a replacement for a verified score row.
    active_six = ('<section data-views="overview r6" class="card" aria-labelledby="r6-training-status">'
                  '<div class="head"><h2 id="r6-training-status">6人-R6-V1</h2>'
                  '<span class="pill off">首輪評分待核實</span></div>'
                  '<p>最後確認：<time datetime="2026-12-19T03:14:45Z">2026 年 12 月 19 日 11:14（香港時間）</time>，'
                  '當時 R6-A 訓練緊。呢個係核實快照，唔係即時狀態。</p>'
                  '<p>呢個係首輪候選版本名稱，暫未有驗證分數。以下 R5 分數只作歷史參考。</p></section>')
    if r6_run:
        name = r6_run["rows"][-1]["label"]
        history_rows = r6_run["rows"]
        v1 = next((row for row in history_rows if row["version"] == 1), None)
        v1_note = (f'歷史 V1：<b>{v1["mean"]:+.2f} bb/100</b>（另一批牌，唔可以同下面 10,000 局直接比較）。'
                   if v1 is not None else "")
        active_six = (f'<section data-views="overview r6" class="card"><h2 id="r6-training-status">{name}</h2>'
                      f'<p>已有核實評分，唔代表即時訓練狀態。{v1_note}</p></section>'
                      + focus_page([r6_run], now, show_rules_chart=False)
                      + '<details class="card" data-views="overview r6"><summary>核實 Rules + EV 歷史評分</summary>'
                      + focus_score_rows(history_rows, "", history_rows[-1]) + '</details>')
    if public_r6 and public_r6["milestone"]:
        from r6_publish_verified import MILESTONES
        mark = public_r6["milestone"]
        stamp = datetime.fromtimestamp(mark["at"], timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        active_six += ('<section class="card" data-views="overview r6"><h3>核實進度快照</h3>'
                       f'<p>{MILESTONES[mark["stage"]]}（{stamp}）。唔係即時狀態，亦唔係評分。</p></section>')
    focus = focus_page(tables[6], now, archived=True) if tables.get(6) else ""
    other = "".join(run_card(run, now) for t, run in current if t != 6)
    cards = f'<div data-views="r9 r3" class="runs">{other}</div>'
    if focus:
        compact = run_card(tables[6][-1], now, include_charts=False, archived=True)
        cards = ('<details data-views="overview r6" class="big focus-history"><summary>R5 歷史評分同設定</summary>'
                 f'{focus}<div class="runs">{compact}</div></details>' + cards)
    scored_tables = {t: groups for t, groups in tables.items() if t != 6}
    if r6_run:
        scored_tables[6] = [r6_run]
    older = [run for t, groups in sorted(tables.items(), key=lambda tg: -tg[0]) for run in reversed(groups[:-1])]
    words = "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in WORDS)
    try:
        computer = computer_tiles(doc, now)
    except Exception as exc:  # a partly written stats.json must not stop the page
        print(f"computer not shown: {exc!r}", file=sys.stderr)
        computer = ""
    pool = (doc or {}).get("pool") or {}
    shared = (f'<p class="plain">以前幾部電腦一齊訓練一個「共用」3 人枱機械人（最後版本 '
              f'{runs.shared_label(int(pool["version"]))}），佢自己同自己打嚟學。後來改咗直接針對規則機械人同 TAG 玩家訓練，'
              f'所以呢套已經停咗。下面係當時嘅技術紀錄（英文）。</p>' if pool.get("version") is not None else
              '<p class="plain">以前用嘅「自我對打」訓練，已經停咗。下面係當時嘅技術紀錄（英文）。</p>')
    try:
        rulesets = rulesets_tab(compare_doc, now)
    except Exception as exc:  # a half-written comparison must not stop the rest of the page
        print(f"rulesets not shown: {exc!r}", file=sys.stderr)
        rulesets = rulesets_tab(None, now)
    machines = machines_tab(data.get("entries") or [], [], now, "")
    archive = ("".join(old_run(r) for r in older)
               + f'<div class="old"><h4>舊系統：自我對打共用機械人</h4>{shared}'
               f'<details><summary>同規則機械人嘅詳細比較</summary><div class="archive">{rulesets}</div></details>'
               f'<details><summary>邊部電腦貢獻咗訓練</summary><div class="archive">{machines}</div></details></div>')
    return ('<!doctype html><html lang="zh-Hant-HK"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<script>try{var t=localStorage.getItem("theme");document.documentElement.dataset.theme=t==="light"||t==="dark"?t:"system"}catch(e){document.documentElement.dataset.theme="system"}</script>'
            f'<title>撲克 AI 訓練進度</title><style>{PAGE_STYLE}{FOCUS_STYLE if focus or r6_run else ""}</style>'
            '<nav class="rail" id="rail" aria-label="導覽"><span class="logo" aria-hidden="true">♠</span><button type="button" data-view="overview" aria-label="概覽" title="概覽"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 11l9-8 9 8v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/></svg></button><button type="button" data-view="r6" aria-label="6 人枱" title="6 人枱"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="5" cy="7" r="2.5"/><circle cx="12" cy="5" r="2.5"/><circle cx="19" cy="7" r="2.5"/><circle cx="5" cy="17" r="2.5"/><circle cx="12" cy="19" r="2.5"/><circle cx="19" cy="17" r="2.5"/></svg></button><button type="button" data-view="r9" aria-label="9 人枱" title="9 人枱"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg></button><button type="button" data-view="r3" aria-label="3 人枱" title="3 人枱"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="6" r="3"/><circle cx="6" cy="17" r="3"/><circle cx="18" cy="17" r="3"/></svg></button><button type="button" data-view="goals" aria-label="達標條件" title="達標條件"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/></svg></button><button type="button" data-view="bots" aria-label="對手比較" title="對手比較"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 20V10M12 20V4M18 20v-7"/></svg></button><button type="button" data-view="archive" aria-label="電腦與舊紀錄" title="電腦與舊紀錄"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 4h18v4H3zM5 8v12h14V8M10 12h4"/></svg></button><span class="grow"></span><a href="../poker-advisor/dist/" aria-label="撲克建議工具"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 17L17 7M8 7h9v9"/></svg></a><button type="button" class="theme" id="themeBtn" aria-label="Theme: system" data-t="system"><svg class="i-system" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/></svg><svg class="i-light" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg><svg class="i-dark" viewBox="0 0 24 24" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg></button></nav><script>(function(){let v="overview";try{v=localStorage.getItem("dashView")||v}catch(e){}if(!Array.prototype.some.call(document.querySelectorAll("#rail [data-view]"),function(b){return b.dataset.view===v}))v="overview";function set(x){document.body.dataset.view=x;document.querySelectorAll("#rail [data-view]").forEach(function(b){if(b.dataset.view===x)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current")});try{localStorage.setItem("dashView",x)}catch(e){}}document.getElementById("rail").addEventListener("click",function(e){const b=e.target.closest("[data-view]");if(b){set(b.dataset.view);scrollTo(0,0)}});set(v)})()</script><script>(function(){var K="theme",O=["system","light","dark"],N={theme:"佈景主題",next:"撳一下轉做",system:"跟隨系統",light:"淺色",dark:"深色"},b=document.getElementById("themeBtn");function cur(){try{var t=localStorage.getItem(K);return O.indexOf(t)<0?"system":t}catch(e){return "system"}}function show(t){document.documentElement.dataset.theme=t;b.dataset.t=t;b.setAttribute("aria-label",N.theme+": "+N[t]);b.title=b.getAttribute("aria-label")+" ("+N.next+" "+N[O[(O.indexOf(t)+1)%3]]+")"}b.addEventListener("click",function(){var t=O[(O.indexOf(cur())+1)%3];try{localStorage.setItem(K,t)}catch(e){}show(t)});show(cur())})()</script><header class="top" id="top" data-views="overview r6"><div><h1>撲克 AI 訓練進度</h1>'
            '<p class="lead">我哋喺一部雲端電腦度訓練一個德州撲克 AI。每個版本會同幾種固定對手打幾千局嚟評分，'
            '新版本要等分數獨立核實咗先會喺度出現，冇固定幾耐出一次。大數字係最新版本對規則機械人嘅成績：正數即係贏，越大越好。</p>'
            f'<div class="heads">{"" if focus else "".join(headline(run) for t, run in current if t != 6)}</div>'
            f'<p class="stamp">更新時間：{zh_when(now)} · 每 10 分鐘自動更新（頁面更新時間唔代表訓練行緊，亦唔代表有新分數） · <a href="../poker-advisor/dist/">撲克建議工具</a></p>'
            '</div></header><main><p class="warn" id="stale" hidden></p>'
            + active_six
            + forward_benchmark_card(data.get("r6_forward"))
            + r6_cycle_card(data.get("r6_cycle"), now)
            + fixed_deals_card(data.get("fixed1000"))
            + f'<div data-views="overview r6 r9 r3"><i id="now"></i>'
            + cards
            + replace_section(scored_tables, r6_pending=r6_run is None)
            + bots_section(scored_tables, data.get("bots"))
            + f'<details class="big"><summary>點睇啲數字？</summary><dl class="words">{words}</dl></details></div><div data-views="archive">'
            + (f'<i id="machines"></i><h2 class="group">訓練電腦</h2>{computer}' if computer else "")
            + f'<i id="archive"></i><h2 class="group">舊紀錄</h2><details class="big"><summary>已經停咗嘅訓練（{len(older) + 1} 項）</summary>{archive}</details>'
            + "</div></main>" + PAGE_SCRIPT + STALE_SCRIPT)


def fetch_static() -> dict:
    """Everything the hosted page shows, read from the cotrain-data release.

    Raises if the ledger cannot be read, so a hosted copy is never replaced by an empty page; every other part may
    be missing (``None`` or empty) and the page still publishes."""
    import tempfile
    from multiway_cfr.cotrain import workflow
    from multiway_cfr.cotrain.__main__ import DEFAULT_REPO, TAG
    from multiway_cfr.cotrain.github import GitHubError, Release, find_token
    data: dict = {"doc": None, "compare": None, "exploit": [], "nine": [], "others": {}}
    with tempfile.TemporaryDirectory() as work:
        release = Release(os.environ.get("COTRAIN_REPO", DEFAULT_REPO), TAG, find_token())
        try:
            data["entries"] = workflow.ledger_snapshot(release, Path(work))
        except GitHubError as exc:
            if "has not been started" not in str(exc):  # no release yet just means nobody has contributed
                raise
            data["entries"] = []
        try:
            from multiway_cfr.cotrain import stats as stats_tool
            data["doc"] = stats_tool.fetch(release, Path(work))
        except (GitHubError, OSError):
            pass
        try:
            from multiway_cfr.cotrain import rulesets as rulesets_tool
            data["compare"] = rulesets_tool.fetch(release, Path(work))
        except (GitHubError, OSError):
            pass
        from multiway_cfr import exploit
        for key, players in (("exploit", 3), ("nine", 9)):
            try:
                data[key] = exploit.fetch_history(release, Path(work), players)
            except (GitHubError, OSError, ValueError):
                pass
        try:
            for name in exploit.other_histories(release):
                data["others"][name] = exploit.fetch_history(release, Path(work), name=name)
        except Exception as exc:  # a side run must never stop the page from publishing
            print(f"other runs not shown: {exc!r}", file=sys.stderr)
        # Separate optional release asset: no raw deals, and never added to the training histories.
        try:
            name = "fixed-1000-regression-summary.json"
            asset = release.assets().get(name)
            if asset and type(asset.get("size")) is int and 0 < asset["size"] <= 4096:
                path = Path(work) / name
                release.download(asset, path)
                data["fixed1000"] = json.loads(path.read_text(encoding="utf-8"))
        except (GitHubError, OSError, ValueError, RecursionError):
            pass
    return data


def split_quiet_services(doc: object, now: float) -> object:
    """A copy of stats.json where ``now_running`` holds only services that reported recently.

    The others move to ``not_reporting``: an old status file does not show that a service is running."""
    if not isinstance(doc, dict) or "now_running" not in doc:
        return doc
    entries = doc["now_running"] if isinstance(doc["now_running"], list) else []
    live, quiet = [], []
    for entry in entries:
        at = entry.get("updated_at") if isinstance(entry, dict) else None
        fresh = type(at) in (int, float) and abs(now - at) <= HOST_STALE_MINUTES * 60
        (live if fresh else quiet).append(entry)
    return {**doc, "now_running": live, "not_reporting": quiet}


def render_static(out: Path, entries_out: Path | None = None, stats_out: Path | None = None,
                  bots_in: Path | None = None) -> None:
    """The hosted page, built from the GitHub release alone (times in Paris and Singapore).

    `entries_out` also gets the raw ledger as JSON, to tell whether anything changed; `stats_out` the stats.json."""
    data = fetch_static()
    try:
        from r6_publish_verified import state_read
        data["r6_public"] = state_read(ROOT.parent / "dashboard/r6-verified.json")
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        print("verified R6 supplement not shown", file=sys.stderr)
    try:
        data["r6_forward"] = forward_benchmark_read(ROOT.parent / "dashboard/r6-forward-benchmark.json")
    except (OSError, ValueError, RecursionError):
        pass  # Optional public card, not part of the verified score history.
    try:
        from r6_cycle import read_public
        data["r6_cycle"] = read_public(ROOT.parent / "dashboard/r6-cycle-scores.json")
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        pass  # not installed yet, or invalid: no card
    if bots_in:  # the rule bots' play stats, measured by multiway_cfr.botstats (may be missing or half written)
        try:
            data["bots"] = json.loads(bots_in.read_text())
        except (OSError, ValueError) as exc:
            print(f"bot stats not shown: {exc!r}", file=sys.stderr)
    from simple_page import read_experiments, simple_page
    notes = read_experiments(ROOT.parent / "dashboard/experiments.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    # The long technical page stays readable beside the short front page.
    out.with_name("details.html").write_text(static_page(data, time.time()))
    out.write_text(simple_page(data.get("r6_cycle"), notes, time.time()))
    if entries_out:
        entries_out.write_text(json.dumps(data["entries"], indent=1, sort_keys=True) + "\n")
    if stats_out and data.get("doc"):
        stats_out.write_text(json.dumps(split_quiet_services(data["doc"], time.time()), indent=1, sort_keys=True) + "\n")


def main() -> None:
    if "--static" in sys.argv:
        arg = sys.argv.index("--static") + 1
        if arg >= len(sys.argv):
            sys.exit("usage: monitor.py --static OUT.html [--entries OUT.json] [--stats OUT.json] [--bot-stats IN.json]")
        extra = Path(sys.argv[sys.argv.index("--entries") + 1]) if "--entries" in sys.argv else None
        stats_out = Path(sys.argv[sys.argv.index("--stats") + 1]) if "--stats" in sys.argv else None
        bots_in = Path(sys.argv[sys.argv.index("--bot-stats") + 1]) if "--bot-stats" in sys.argv else None
        render_static(Path(sys.argv[arg]), extra, stats_out, bots_in)
        return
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
