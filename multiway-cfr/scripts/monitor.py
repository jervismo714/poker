"""Write runs/dashboard.html from the training log every few seconds (stdlib only).

    python3 scripts/monitor.py            # loop
    python3 scripts/monitor.py --once
    python3 scripts/monitor.py --static OUT.html   # contributions only, read from GitHub; for hosting (see dashboard.yml)
"""

from __future__ import annotations

import html
import json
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


SLUMBOT_STALE_DAYS = 7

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


def strength(table: str, rows: list[dict], unit: str = "iterations this run") -> str:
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
        return f'<section><h2>Strength index (0 to 100)</h2><p>{explain}</p><p>No score yet.</p></section>'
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
    return (f'<section><h2>Strength index (0 to 100)</h2><div class="score">{score:.0f}'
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
section{margin-bottom:12px}.score{font-size:48px;font-weight:600}.score small{font-size:14px;font-weight:400;color:var(--muted)}svg{width:100%;height:auto}
polyline{fill:none;stroke:var(--line);stroke-width:2;stroke-linejoin:round}
.end{fill:var(--line);stroke:var(--card);stroke-width:2}.hit{fill:transparent;r:10px}.hit:hover{fill:var(--line)}.end{r:6px;cursor:pointer}.end:hover{r:9px}
#tip{position:fixed;display:none;pointer-events:none;background:var(--ink);color:var(--bg);padding:6px 9px;border-radius:6px;font-size:13px;max-width:320px;z-index:9}
.grid{stroke:var(--grid)}.zero{stroke:var(--muted);stroke-dasharray:4 3}.err{stroke:var(--line);stroke-width:1.5;fill:none}text{fill:var(--muted);font-size:11px}
nav{display:flex;gap:8px;margin:0 0 12px}nav a{padding:6px 14px;border-radius:8px;border:1px solid var(--grid);color:var(--ink);text-decoration:none;background:var(--card)}
nav a.on{background:var(--ink);color:var(--bg)}.tab{display:none}.tab.on{display:block}
table{width:100%;border-collapse:collapse;margin-top:6px}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--grid);vertical-align:top}
th{color:var(--muted);font-weight:500}.n{text-align:right;font-variant-numeric:tabular-nums}small{color:var(--muted)}.empty{margin:0}
.key{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px}.legend{display:flex;gap:14px;flex-wrap:wrap;margin-bottom:6px}
:root{--c0:#2a78d6;--c1:#d9730d;--c2:#1a9a85;--c3:#9a5bd6}
@media (prefers-color-scheme:dark){:root{--c0:#3987e5;--c1:#f0913a;--c2:#2ec4a9;--c3:#b583e8}}
.c0{background:var(--c0);fill:var(--c0)}.c1{background:var(--c1);fill:var(--c1)}.c2{background:var(--c2);fill:var(--c2)}.c3{background:var(--c3);fill:var(--c3)}
.cell:hover{opacity:.7}
.bar{height:8px;border-radius:4px;background:var(--grid);margin-top:6px}.bar i{display:block;height:8px;border-radius:4px;background:var(--line)}
"""


SCRIPT = """<div id="tip"></div><noscript><style>.tab{display:block}</style></noscript><script>
const showTab = () => {
  const name = location.hash === '#machines' || !document.getElementById('overview') ? 'machines' : 'overview';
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


STALE_MINUTES = 45  # publisher ticks every 5 minutes; a long silence means it stopped


def shared_bot_age(pool: dict, now: float) -> str:
    """" · updated 14:00 Paris · 21:00 Singapore (31 min ago)": when the shared bot last changed (its version's creation time)."""
    if not pool.get("created"):
        return ""
    created = datetime.fromisoformat(pool["created"])
    return f" · updated {both(created)} ({ago((now - created.timestamp()) / 60)} ago)"


WARM_CURVE = ROOT.parent / "dashboard" / "warm-curve.json"  # written by scripts/warm_curve.py --publish
WARM_COLORS = {"warm": "var(--line)", "cold": "#c97b1a"}
WARM_LABELS = {"warm": "Warm start (from the EV model)", "cold": "Cold start (from nothing)"}


def warm_start_section(curve: dict | None) -> str:
    """Learning curves of EV-warm-started vs cold-started training, scored against the rules + EV model.

    y is bb/100 of the bot minus the rules agent on the same deals (0 = as good as the EV model), x is iterations."""
    title = "Warm start vs cold start: how far behind (or ahead of) the EV model"
    streams = {k: v for k, v in ((curve or {}).get("streams") or {}).items() if v}
    if not streams:
        return f'<section><h2>{title}</h2><p class="empty">No warm-start run has been scored yet.</p></section>'
    rows = [p for pts in streams.values() for p in pts]
    w, h, left, bottom = 640, 220, 58, 22
    lows = [p["botMinusRules"] - 1.96 * p["se"] for p in rows] + [0.0]
    highs = [p["botMinusRules"] + 1.96 * p["se"] for p in rows] + [0.0]
    pad = (max(highs) - min(lows)) * 0.12 or 1
    y0, y1 = min(lows) - pad, max(highs) + pad
    x1 = max(p["iterations"] for p in rows) or 1

    def x(v: float) -> float:
        return left + 8 + v / x1 * (w - left - 26)

    def y(v: float) -> float:
        return 8 + (y1 - v) / (y1 - y0) * (h - bottom - 8)

    grid = "".join(f'<line class="grid" x1="{left}" x2="{w - 10}" y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
                   f'<text x="{left - 8}" y="{y(v) + 4:.1f}" text-anchor="end">{v:+.0f}</text>'
                   for v in (y0 + pad, 0.0, y1 - pad)) + f'<line class="zero" x1="{left}" x2="{w - 10}" y1="{y(0):.1f}" y2="{y(0):.1f}"/>'
    body, legend = "", []
    for name, pts in streams.items():
        color = WARM_COLORS.get(name, "var(--muted)")
        line = " ".join(f"{x(p['iterations']):.1f},{y(p['botMinusRules']):.1f}" for p in pts)
        bars = "".join(
            f'<line class="err" style="stroke:{color}" x1="{x(p["iterations"]):.1f}" x2="{x(p["iterations"]):.1f}" '
            f'y1="{y(p["botMinusRules"] - 1.96 * p["se"]):.1f}" y2="{y(p["botMinusRules"] + 1.96 * p["se"]):.1f}"/>'
            f'<circle cx="{x(p["iterations"]):.1f}" cy="{y(p["botMinusRules"]):.1f}" r="4" fill="{color}">'
            f'<title>{p["iterations"]:,} iterations: {p["botMinusRules"]:+.0f} ± {1.96 * p["se"]:.0f} bb/100</title></circle>'
            for p in pts)
        body += f'<polyline points="{line}" style="stroke:{color}"/>{bars}'
        last = pts[-1]
        legend.append(f'<span style="color:{color}">●</span> {html.escape(WARM_LABELS.get(name, name))}: '
                      f'{last["botMinusRules"]:+.0f} ± {1.96 * last["se"]:.0f} after {last["iterations"]:,} iterations')
    return (f'<section><h2>{title}</h2><p>bb/100 of the bot minus the rules + EV model on the same deals, 95% range; '
            f'0 means as good as the EV model. {"; ".join(legend)}.</p>'
            f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{title}">{grid}{body}'
            f'<text x="{left}" y="{h - 4}">0</text><text x="{w - 10}" y="{h - 4}" text-anchor="end">{x1:,} iterations</text></svg></section>')


def load_warm_curve(path: Path = WARM_CURVE) -> dict | None:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def overview_tab(doc: dict | None, now: float) -> str:
    """Strength and host figures of the shared bot from stats.json (published by `cotrain.py stats`)."""
    if not doc:
        return ('<section><h2>Strength and host</h2><p class="empty">No stats published yet. They appear once '
                "<code>python cotrain.py stats --every 5</code> is running on a training computer.</p></section>")
    pool, host = doc.get("pool") or {}, doc.get("host") or {}
    strength_doc = doc.get("strength") or {}
    history = [{**r, "table": "2 TAG"} for r in strength_doc.get("history") or []]
    updated = datetime.fromisoformat(doc["updated"]).timestamp() if doc.get("updated") else 0
    age = (now - updated) / 60 if updated else None
    stale = (f'<p class="empty">⚠ The training computer last reported {duration(age)} ago; the host figures may be out of date.</p>'
             if age is not None and age > STALE_MINUTES else "")
    samples = [(s["at"], s) for s in doc.get("host_history") or []]
    t0 = samples[0][0] if samples else 0

    def series(key: str) -> list[tuple[float, float]]:
        return [((at - t0) / 60, s[key]) for at, s in samples]

    tag = history[-1] if history else None
    slumbot = doc.get("slumbot") or {}
    slumbot_age = (now - slumbot["at"]) / 60 if slumbot.get("at") else None
    anchor_version = (strength_doc.get("anchor") or {}).get("version")
    shown, low, high = score_range(tag, anchor_version) if tag else (None, None, None)
    slumbot_old = slumbot_age is not None and slumbot_age > SLUMBOT_STALE_DAYS * 1440
    tiles = "".join([
        tile("Strength index", f"{shown:.0f}" if tag else "–", f"range {low:.0f} to {high:.0f}" if tag else "not scored yet"),
        tile("Against 2 tight players", f"{tag['mean']:+.0f}" if tag else "Not run yet",
             f"± {1.96 * tag['se']:.0f} bb/100" if tag else ""),
        tile("Against Slumbot (heads-up)", f"{slumbot['bb100']:+.0f}" if slumbot else "Not run yet",
             f"± {1.96 * slumbot['se']:.0f} bb/100 · {ago(slumbot_age)} ago" + (" · OLD" if slumbot_old else "") if slumbot else "needs the Mac benchmark"),
        tile("Shared bot", f"v{int(pool['version'])}" if pool.get("version") is not None else "–", f"{pool.get('iterations', 0):,} iterations" + shared_bot_age(pool, now)),
        tile("Situations learned", f"{pool.get('infosets', 0) / 1e6:.2f} M", f"cap {CAP / 1e6:.1f} M"),
        tile("CPU", f"{host['cpu_percent']:.0f} %" if host else "–", f"{host.get('cores', '?')} cores" if host else ""),
        tile("Memory", f"{host['memory_used_gb']:.1f} GB" if host else "–",
             f"of {host['memory_total_gb']:.0f} GB" if host else ""),
        tile("Swap", f"{host['swap_used_gb']:.1f} GB" if host else "–", "in use"),
        tile("Uptime", duration(host["uptime_seconds"] / 60) if host else "–", "training computer"),
    ])
    tables = strength_doc.get("tables") or []
    rows = "".join(f'<tr><td>{html.escape(r["table"])}</td><td class="n">{r["mean"]:+.0f} ± {1.96 * r["se"]:.0f}</td>'
                   f'<td class="n">{r["hands"]:,}</td></tr>' if "mean" in r else
                   f'<tr><td>{html.escape(r["table"])}</td><td class="n" colspan="2">skipped: {html.escape(str(r["skipped"]))}</td></tr>'
                   for r in tables)
    if slumbot:
        rows += (f'<tr><td>vs Slumbot, heads-up ({html.escape(slumbot["bot"])}) · {ago(slumbot_age)} ago{" · OLD" if slumbot_old else ""}</td>'
                 f'<td class="n">{slumbot["bb100"]:+.0f} ± {1.96 * slumbot["se"]:.0f}</td><td class="n">{slumbot["hands"]:,}</td></tr>')
    anchor = strength_doc.get("anchor")
    skipped_anchor = next((r for r in tables if r.get("role") == "anchor" and "skipped" in r), None)
    note = (f" The anchor is v{anchor['version']} ({html.escape(anchor['source'])}); it never changes, so these rows stay comparable."
            if anchor and not skipped_anchor else
            f" The anchor was not played ({html.escape(str(skipped_anchor['skipped']))}), so that part of the index counts as break-even."
            if skipped_anchor else "")
    breakdown = ("<table><thead><tr><th>Opponents</th><th class=\"n\">bb/100</th><th class=\"n\">Hands</th></tr></thead><tbody>"
                 + rows + "</tbody></table>") if rows else ""
    heads_up = (f"Slumbot plays heads-up, so it tests the separate heads-up Hold'em bot, not this 3-player bot: "
                f"{strength_index.SLUMBOT_LOW:.0f} bb/100 scores 0 and +{strength_index.SLUMBOT_HIGH:.0f} scores 100"
                + (f" (now {strength_index.slumbot_points(slumbot['bb100']):.0f})." if slumbot else "."))
    by_table = (f"<section><h2>Strength by opponent</h2><p>Latest shared version against each fixed opponent.{note}</p>"
                f"{breakdown}<p>{heads_up}</p></section>" if rows else "")
    unit = "iterations in the shared bot"
    window = "of readings (last 24 h at most)"
    return (stale + score_card(history, unit, anchor_version) + f'<div class="tiles">{tiles}</div>' + strength("2 TAG", history, unit) + by_table
            + warm_start_section(load_warm_curve())
            + chart("CPU used on the training computer (%)", series("cpu_percent"), lambda v: f"{v:.0f}%", window, 100)
            + chart("Memory used (GB)", series("memory_used_gb"), lambda v: f"{v:.1f} GB", window)
            + chart("Swap used (GB)", series("swap_used_gb"), lambda v: f"{v:.1f} GB", window))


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


STALE_SCRIPT = """<script>
// The hosted page warns when the publisher (the timer on the training VM) has gone quiet for over 20 minutes.
fetch('last-publish.json?t=' + Date.now(), {cache: 'no-store'}).then(r => r.json()).then(d => {
  const mins = (Date.now() / 1000 - d.ts) / 60, bad = d.status !== 'ok';
  if (mins < 20 && !bad) return;
  const note = document.getElementById('stale');
  note.textContent = '\u26a0 ' + (bad ? 'The last dashboard build failed (' + d.detail + '). ' : '') +
    (mins >= 20 ? 'The publisher last ran ' + Math.round(mins) + ' minutes ago, so these figures may be out of date.' : '');
  note.hidden = false;
}).catch(() => {});
</script>"""


def render_static(out: Path, entries_out: Path | None = None, stats_out: Path | None = None) -> None:
    """A self-contained page of the shared co-training ledger, with no local run needed (times in Paris and Singapore).

    Reads the contributions straight from the GitHub release; raises if it cannot, so a hosted copy is never
    replaced by an empty page. `entries_out` also gets the raw ledger as JSON, to tell whether anything changed."""
    import tempfile
    from multiway_cfr.cotrain import workflow
    from multiway_cfr.cotrain.__main__ import DEFAULT_REPO, TAG
    from multiway_cfr.cotrain.github import GitHubError, Release, find_token
    with tempfile.TemporaryDirectory() as work:
        release = Release(os.environ.get("COTRAIN_REPO", DEFAULT_REPO), TAG, find_token())
        try:
            entries = workflow.ledger_snapshot(release, Path(work))
        except GitHubError as exc:
            if "has not been started" not in str(exc):  # no release yet just means nobody has contributed
                raise
            entries = []
        try:
            from multiway_cfr.cotrain import stats as stats_tool
            doc = stats_tool.fetch(release, Path(work))
        except (GitHubError, OSError):
            doc = None  # the ledger page must still publish
    now = time.time()
    body = machines_tab(entries, [], now, "")
    try:
        overview = overview_tab(doc, now)
    except Exception as exc:  # partly filled stats.json: the ledger page must still publish
        print(f"stats not shown: {exc!r}", file=sys.stderr)
        doc, overview = None, overview_tab(None, now)
    stamp = both(now, date=True)
    script = SCRIPT.replace("setInterval(() => { if (Date.now() - moved > 15000) location.reload(); }, 15000);", "")
    page = ('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>Co-training dashboard</title><style>{STYLE}</style><main><h1>3-player bot co-training</h1>"
            '<p class="empty" id="stale" hidden></p>'
            f"<p>The shared bot's strength, its training computer and who trains it, read from GitHub · updated {stamp} · "
            '<a href="../poker-advisor/dist/">Poker advisor</a></p>'
            '<nav><a href="#overview">Overview</a><a href="#machines">Machines</a></nav>'
            f'<div class="tab on" id="overview">{overview}</div><div class="tab" id="machines">{body}</div></main>' + script + STALE_SCRIPT)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page)
    if entries_out:
        entries_out.write_text(json.dumps(entries, indent=1, sort_keys=True) + "\n")
    if stats_out and doc:
        stats_out.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")


def main() -> None:
    if "--static" in sys.argv:
        arg = sys.argv.index("--static") + 1
        if arg >= len(sys.argv):
            sys.exit("usage: monitor.py --static OUT.html [--entries OUT.json] [--stats OUT.json]")
        extra = Path(sys.argv[sys.argv.index("--entries") + 1]) if "--entries" in sys.argv else None
        stats_out = Path(sys.argv[sys.argv.index("--stats") + 1]) if "--stats" in sys.argv else None
        render_static(Path(sys.argv[arg]), extra, stats_out)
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
