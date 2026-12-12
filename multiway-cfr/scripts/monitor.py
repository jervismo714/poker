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


SERVICE_NAMES = {"exploit": "Trainer vs rules + EV", "trainer": "Self-play trainer", "champion": "Champion runner", "rulesets": "Rulesets scorer"}
SERVICE_STALE_MINUTES = 15  # services refresh their status every minute while alive


def _detail(d: dict) -> str:
    parts = []
    if d.get("version") is not None:
        parts.append(f"shared v{d['version']}")
    if "warm_start" in d:
        parts.append("warm-started from the rules + EV model" if d["warm_start"] else "self-play only, not warm-started from the rules + EV model")
    if d.get("base_iterations") is not None:
        parts.append(f"{d['base_iterations']:,} iterations")
    if d.get("situations"):
        parts.append(f"{d['situations']:,} situations")
    if d.get("workers"):
        parts.append(f"{d['workers']} workers")
    if d.get("challenger") is not None:
        parts.append(f"challenger v{d['challenger']} vs " + (f"champion v{d['champion']}" if d.get("champion") is not None else "no champion yet"))
    if d.get("bot") is not None:
        parts.append(f"bot v{d['bot']}")
    if d.get("deals"):
        parts.append(f"{d['deals']:,} deals so far")
    return " · ".join(parts)


def _cpu(s: dict) -> str:
    """Rough share of the machine: ``cpu_percent`` counts 100 per busy core."""
    pct, cores = s.get("cpu_percent"), s.get("cores")
    if s.get("cpu_unavailable"):
        return "not measured on this computer"
    if pct is None or not cores:
        return "measuring…"
    return f"~{min(pct / cores, 100):.0f}% of the machine<br><small>{pct / 100:.1f} of {cores} cores</small>"


def now_running(doc: dict, now: float) -> str:
    """What each service on the training computer is doing, from the status files it writes (stats.json `now_running`)."""
    rows = ""
    # Silence is measured up to when stats.json was written, not page-build time: a stats publish that is busy
    # scoring a new version must not make every service look stopped (its own staleness has the banner above).
    snapshot = datetime.fromisoformat(doc["updated"]).timestamp() if doc.get("updated") else now
    for s in sorted(doc.get("now_running") or [], key=lambda x: x.get("service", "")):
        seen = (snapshot - s["updated_at"]) / 60
        paused = bool(s.get("paused"))  # written by hand when a service is switched off on purpose; a restart overwrites it
        dead = paused or seen > SERVICE_STALE_MINUTES
        state = ('<span class="empty">paused on purpose</span>' if paused
                 else f'<span class="empty">⚠ no sign of life for {ago(seen)}, it may have stopped</span>' if dead
                 else f"in this phase {duration((now - s.get('started_at', s['updated_at'])) / 60)}")
        name = html.escape(SERVICE_NAMES.get(s["service"], str(s["service"])))
        cpu = _cpu(s) if not dead else "–"
        rows += (f"<tr><td>{name}</td><td>{html.escape(str(s['phase']))}<br><small>{html.escape(_detail(s.get('detail') or {}))}</small></td>"
                 f"<td>{state}</td><td>{cpu}</td></tr>")
    if not rows:
        return ""
    return f"<section><h2>Services on the training computer</h2><table><tr><th>Service</th><th>Doing</th><th>Since</th><th>CPU</th></tr>{rows}</table></section>"


def captioned(section: str, text: str) -> str:
    """``section`` with a plain-language line under its heading saying what the chart means."""
    return section.replace("</h2>", f'</h2><p class="caption">{text}</p>', 1)


def verdict(edge: dict) -> tuple[str, str]:
    """The headline in words, and a style class: losing, winning or about even against the rules + EV bot."""
    mean, margin = edge["mean"], 1.96 * edge["se"]
    if mean + margin < 0:
        return f"Losing {abs(mean):.0f} big blinds per 100 hands to the rules + EV bot", "bad"
    if mean - margin > 0:
        return f"Winning {mean:.0f} big blinds per 100 hands against the rules + EV bot", "good"
    return "Roughly level with the rules + EV bot (the gap is within the margin of error)", ""


def edge_chart(history: list[dict], exploit: list[dict] | None = None) -> str:
    """Edge over the rules + EV bot per scored version: date on x, bb/100 on y, 95% band, 0 line, teal above 0 and orange below."""
    title = "Gap to the rules + EV bot over time"
    rows = sorted((h for h in history if "mean" in h and "at" in h), key=lambda h: h["at"])
    if not rows:
        return ""
    extra = sorted((h for h in exploit or [] if "mean" in h and "at" in h), key=lambda h: h["at"])
    w, h, left, bottom = 640, 220, 58, 26
    lows = [r["mean"] - 1.96 * r["se"] for r in rows + extra] + [0.0]
    highs = [r["mean"] + 1.96 * r["se"] for r in rows + extra] + [0.0]
    pad = (max(highs) - min(lows)) * 0.1 or 1
    y0, y1 = min(lows) - pad, max(highs) + pad
    times = [r["at"] for r in rows + extra]
    t0, t1 = min(times), max(times)
    span = max(t1 - t0, 3600.0)

    def x(t: float) -> float:
        return left + 8 + (t - t0) / span * (w - left - 26)

    def y(v: float) -> float:
        return 8 + (y1 - v) / (y1 - y0) * (h - bottom - 8)

    zero, right = y(0), w - 10
    grid = "".join(f'<line class="grid" x1="{left}" x2="{right}" y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
                   f'<text x="{left - 8}" y="{y(v) + 4:.1f}" text-anchor="end">{v:+.0f}</text>'
                   for v in (y0 + pad, y1 - pad) if abs(y(v) - zero) > 14)
    grid += (f'<line class="zero" x1="{left}" x2="{right}" y1="{zero:.1f}" y2="{zero:.1f}"/>'
             f'<text x="{left - 8}" y="{zero + 4:.1f}" text-anchor="end">0</text>')
    pts = [(x(r["at"]), y(r["mean"])) for r in rows]
    line = " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
    upper = [f"{x(r['at']):.1f},{y(r['mean'] + 1.96 * r['se']):.1f}" for r in rows]
    lower = [f"{x(r['at']):.1f},{y(r['mean'] - 1.96 * r['se']):.1f}" for r in reversed(rows)]
    band = f'<polygon points="{" ".join(upper + lower)}"/>' if len(rows) > 1 else ""
    clips = (f'<clipPath id="above"><rect x="0" y="0" width="{w}" height="{zero:.1f}"/></clipPath>'
             f'<clipPath id="below"><rect x="0" y="{zero:.1f}" width="{w}" height="{h}"/></clipPath>')

    def painted(clip: str, color: str) -> str:
        return (f'<g clip-path="url(#{clip})"><g class="band" style="fill:{color}">{band}</g>'
                f'<polyline points="{line}" style="stroke:{color}"/></g>')

    marks = ""
    for r, (px, py) in zip(rows, pts):
        color = "var(--c2)" if r["mean"] >= 0 else "var(--c1)"
        tip = (f"{runs.shared_label(r['version'])}: {r['mean']:+.0f} ± {1.96 * r['se']:.0f} bb/100 (95% range), "
               f"{r['hands']:,} deals each way, {both(r['at'], date=True)}")
        marks += (f'<line class="err" style="stroke:{color}" x1="{px:.1f}" x2="{px:.1f}" y1="{y(r["mean"] - 1.96 * r["se"]):.1f}" '
                  f'y2="{y(r["mean"] + 1.96 * r["se"]):.1f}"/>'
                  f'<circle class="end" style="fill:{color}" cx="{px:.1f}" cy="{py:.1f}"><title>{tip}</title></circle>')
    note = ""
    if extra:  # the bot trained directly against rules + EV: its own line, purple, so it is not read as a shared version
        for run in sorted({r.get("run", 1) for r in extra}):  # one line per training run, never joined across runs
            path = " ".join(f"{x(r['at']):.1f},{y(r['mean']):.1f}" for r in extra if r.get("run", 1) == run)
            marks += f'<polyline points="{path}" style="stroke:var(--c3)"/>'
        for r in extra:
            tip = (f"{r.get('label') or 'exploit v' + str(r['version'])}: {r['mean']:+.0f} ± {1.96 * r['se']:.0f} bb/100 (95% range), "
                   f"{r['iterations']:,} training hands, {both(r['at'], date=True)}")
            marks += (f'<line class="err" style="stroke:var(--c3)" x1="{x(r["at"]):.1f}" x2="{x(r["at"]):.1f}" '
                      f'y1="{y(r["mean"] - 1.96 * r["se"]):.1f}" y2="{y(r["mean"] + 1.96 * r["se"]):.1f}"/>'
                      f'<circle class="end" style="fill:var(--c3)" cx="{x(r["at"]):.1f}" cy="{y(r["mean"]):.1f}" r="4"><title>{tip}</title></circle>')
        last = extra[-1]
        note = (f' Purple is the new bot trained directly against rules + EV (v0 is its starting point): '
                f'latest {last.get("label") or "exploit v" + str(last["version"])} {last["mean"]:+.0f} ± {1.96 * last["se"]:.0f} bb/100.')
    days = sorted({datetime.fromtimestamp(r["at"], PARIS).date() for r in rows + extra})
    axis = (f'<text x="{left}" y="{h - 6}">{datetime.fromtimestamp(t0, PARIS):%b %d}</text>'
            + (f'<text x="{right}" y="{h - 6}" text-anchor="end">{datetime.fromtimestamp(t1, PARIS):%b %d}</text>' if len(days) > 1 else ""))
    latest = rows[-1]
    first = "" if len(rows) > 1 else " Only one version has been scored so far; the line grows as more are."
    return (f'<section><h2>{title}</h2><p class="caption">Each dot is one version of the shared bot against the rules + EV bot. '
            f'The shaded band is the 95% range. Above the dashed 0 line the bot is winning (teal); below it, losing (orange). '
            f'Latest {latest["mean"]:+.0f} bb/100.{first}{note}</p>'
            f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{title}"><defs>{clips}</defs>{grid}'
            f'{painted("above", "var(--c2)")}{painted("below", "var(--c1)")}{marks}{axis}</svg></section>')


def headline_card(compare_doc: dict | None, workers: int | None = None, exploit: list[dict] | None = None) -> str:
    """The headline strength figure: the bot's edge over the rules + EV bot in bb/100 (rulesets.json)."""
    title = "Versus the rules + EV bot"
    trained = [h for h in exploit or [] if h.get("version") and "mean" in h]  # v0 is the untrained starting point
    if trained:
        labelled = runs.assign([h for h in exploit or [] if "mean" in h and "at" in h], "exploit-history.json")
        return exploit_headline(max((h for h in labelled if h.get("version")), key=lambda h: h["at"]), compare_doc, labelled)
    head = (compare_doc or {}).get("head_to_head")
    how = f'<details class="how"><summary>How this is measured</summary><p>{strength_index.explain_headline()}</p></details>'
    if not head:
        return (f'<section><h2>{title}</h2><p class="empty">No comparison yet. It appears once '
                "<code>python cotrain.py rulesets --every 60</code> is running on a training computer.</p></section>")
    edge = head["edge"]
    words, kind = verdict(edge)
    chart = edge_chart(compare_doc.get("edge_history") or [], exploit)
    note = f" · trained with {workers} workers" if workers else ""
    return (f'<section><h2>{title}</h2><div class="verdict {kind}">{words}</div>'
            f'<p class="plain">Smaller losses are better. 0 means a tie; above 0 means the bot is winning.</p>'
            f'<p class="empty"><small>{edge["mean"]:+.0f} ± {1.96 * edge["se"]:.0f} bb/100 (95% range) · {runs.shared_label(compare_doc["version"])} · '
            f'{head["hands"]:,} deals each way{note}</small></p>{how}</section>{chart}')


def exploit_headline(latest: dict, compare_doc: dict | None, exploit: list[dict]) -> str:
    """The headline once the bot trained directly against rules + EV has a score: it replaces the paused self-play bot."""
    words, kind = verdict(latest)
    old = (compare_doc or {}).get("head_to_head")
    before = (f' The earlier self-play bot ({runs.shared_label(compare_doc["version"])}, now paused) scored {old["edge"]["mean"]:+.0f}.' if old else "")
    chart = edge_chart((compare_doc or {}).get("edge_history") or [], exploit)
    return (f'<section><h2>Versus the rules + EV bot</h2><div class="verdict {kind}">{words}</div>'
            f'<p class="plain">3-player table. This bot trained against rules + EV itself, so the number does not say '
            f'how it does against people.{before}</p>'
            f'<p class="empty"><small>{latest["mean"]:+.0f} ± {1.96 * latest["se"]:.0f} bb/100 (95% range) · {html.escape(latest.get("label") or "exploit v" + str(latest["version"]))} · '
            f'{latest["hands"]:,} deals each way · scored {both(latest["at"], date=True)}</small></p></section>{chart}')


NINE_STALE_HOURS = 3  # the 9-seat trainer scores about once an hour


def nine_max_verdict(latest: dict) -> tuple[str, str]:
    """The 9-seat score in words: it is the gain over rules + EV playing the same seat on the same deals."""
    mean, margin = latest["mean"], 1.96 * latest["se"]
    if mean - margin > 0:
        return f"{mean:.0f} big blinds per 100 hands better than the rules + EV bot in the same seat", "good"
    if mean + margin < 0:
        return f"{abs(mean):.0f} big blinds per 100 hands worse than the rules + EV bot in the same seat", "bad"
    return "Level with the rules + EV bot in the same seat (the gap is within the margin of error)", ""


def version_chart(rows: list[dict], title: str) -> str:
    """bb/100 per scored version (version on x), with 95% error bars and a dashed 0 line."""
    w, h, left, bottom = 640, 200, 58, 26
    lows = [r["mean"] - 1.96 * r["se"] for r in rows] + [0.0]
    highs = [r["mean"] + 1.96 * r["se"] for r in rows] + [0.0]
    pad = (max(highs) - min(lows)) * 0.1 or 1
    y0, y1 = min(lows) - pad, max(highs) + pad
    at = lambda r: r.get("run_version", r["version"])  # noqa: E731  (position within its run)
    name = lambda r: r.get("label", f"v{r['version']}")  # noqa: E731
    v0, v1 = at(rows[0]), at(rows[-1])
    span = max(v1 - v0, 1)

    def x(v: float) -> float:
        return left + 8 + (v - v0) / span * (w - left - 26)

    def y(v: float) -> float:
        return 8 + (y1 - v) / (y1 - y0) * (h - bottom - 8)

    zero, right = y(0), w - 10
    grid = "".join(f'<line class="grid" x1="{left}" x2="{right}" y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
                   f'<text x="{left - 8}" y="{y(v) + 4:.1f}" text-anchor="end">{v:+.0f}</text>'
                   for v in (y0 + pad, y1 - pad) if abs(y(v) - zero) > 14)
    grid += (f'<line class="zero" x1="{left}" x2="{right}" y1="{zero:.1f}" y2="{zero:.1f}"/>'
             f'<text x="{left - 8}" y="{zero + 4:.1f}" text-anchor="end">0</text>')
    line = " ".join(f"{x(at(r)):.1f},{y(r['mean']):.1f}" for r in rows)
    marks = f'<polyline points="{line}" style="stroke:var(--c0)"/>' if len(rows) > 1 else ""
    for r in rows:
        px, color = x(at(r)), "var(--c2)" if r["mean"] >= 0 else "var(--c1)"
        tip = (f"{name(r)}{' (' + runs.CHAMPION_MARK + ')' if r.get('champion') else ''}: {r['mean']:+.1f} ± {1.96 * r['se']:.1f} bb/100 (95% range), "
               f"{r.get('iterations', 0):,} training traversals, {both(r['at'], date=True)}")
        marks += (f'<line class="err" style="stroke:{color}" x1="{px:.1f}" x2="{px:.1f}" '
                  f'y1="{y(r["mean"] - 1.96 * r["se"]):.1f}" y2="{y(r["mean"] + 1.96 * r["se"]):.1f}"/>'
                  f'<circle class="end" style="fill:{color}" cx="{px:.1f}" cy="{y(r["mean"]):.1f}"><title>{tip}</title></circle>')
    axis = (f'<text x="{x(v0):.1f}" y="{h - 6}" text-anchor="start">{html.escape(name(rows[0]))}</text>'
            + (f'<text x="{x(v1):.1f}" y="{h - 6}" text-anchor="end">{html.escape(name(rows[-1]))}</text>' if v1 != v0 else ""))
    return f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{title}">{grid}{marks}{axis}</svg>'


def rule_table_lines(entry: dict) -> str:
    """The scores against the rule players (TAG regulars, mixed table) and how the bot plays, when recorded."""
    parts = []
    for key, label in (("tag", "a table of TAG regulars"), ("pool", "a mixed table (TAG, LAG, nit, calling station)")):
        if f"{key}_mean" in entry and f"{key}_se" in entry:
            parts.append(f'Against {label}: {entry[f"{key}_mean"]:+.1f} ± {1.96 * entry[f"{key}_se"]:.1f} bb/100 '
                         f'(95% range, {entry.get(f"{key}_hands", 0):,} deals).')
    stats = entry.get("stats")
    if isinstance(stats, dict):
        def f(k: str) -> str:
            v = stats.get(k)
            return "-" if v is None else f"{v:.0f}%"
        parts.append(f'How it plays: VPIP {f("vpip")}, PFR {f("pfr")}, 3-bet {f("threebet")}, c-bet {f("cbet")}, '
                     f'went to showdown {f("wtsd")}, won at showdown {f("wsd")}.')
    return "".join(f'<p class="plain">{html.escape(p)}</p>' for p in parts)


def nine_max_card(history: list[dict] | None, now: float, name: str = "exploit9-history.json") -> str:
    """A trainer's scores, one section per training run (``runs``), newest run first.

    Empty when there is no score yet or the history is malformed, so the rest of the page still publishes."""
    try:
        return runs_card(history, now, name)
    except Exception as exc:  # a half-written history must not take the overview down with it
        print(f"{name} not shown: {exc!r}", file=sys.stderr)
        return ""


def other_runs(others: dict[str, list[dict]] | None, now: float) -> str:
    """Runs kept in their own histories (``exploit.py --history``), such as the 3-player TAG run."""
    return "".join(nine_max_card(history, now, name) for name, history in sorted((others or {}).items()))


def runs_card(history: list[dict] | None, now: float, name: str) -> str:
    rows = [r for r in history or [] if "mean" in r and "se" in r and "at" in r and "version" in r]
    if not rows:
        return ""
    groups = runs.runs(rows, name)
    champ = runs.champion(rows, name)
    out = [run_section(group, now, champ, newest=(group is groups[-1])) for group in reversed(groups)]
    earlier = "".join(out[1:])
    table = f"{runs.table_of(rows[-1])}人"
    return out[0] + (f'<details class="more"><summary>Earlier {table} runs</summary>{earlier}</details>' if earlier else "")


def run_section(group: list[dict], now: float, champ: dict | None, newest: bool) -> str:
    """One training run: its name, start date and main settings, its latest score and a chart of only its versions."""
    first, latest = group[0], group[-1]
    players = runs.table_of(latest)
    title = (f"At a {players}-player table · {runs.run_name(latest)} · started {both(first['at'], date=True)} · "
             f"{runs.describe(latest.get('settings'))}")
    rows = [{**r, "champion": champ is not None and r["label"] == champ["label"]} for r in group]
    crown = ""
    if champ is not None and any(r["champion"] for r in rows):
        crown = f'<p class="plain">{runs.CHAMPION_MARK}: {html.escape(champ["label"])} (the bot the trainer now plays against).</p>'
    verdict_box = ""
    if players > 3 and newest:
        words, kind = nine_max_verdict(latest)
        verdict_box = f'<div class="verdict {kind}">{words}</div>'
    age = (now - latest["at"]) / 60
    stale = (f'<p class="empty">⚠ The last {players}-player score ({html.escape(latest["label"])}) is {duration(age)} old; '
             f'the trainer scores about every hour.</p>' if newest and age > NINE_STALE_HOURS * 60 else "")
    start = (f' The starting point ({html.escape(first["label"])}, before any training) scored {first["mean"]:+.0f}.'
             if first.get("run_version") == 0 and latest is not first else "")
    how = (f'<p class="plain">The 3-player bot plays when the hand is folded to the button, the base bot plays everywhere '
           f'else, and spots learned at {players} seats override both. Each score replays the same deals with rules + EV in '
           f'that seat, so the number is how much more it wins than rules + EV would.{start}</p>' if players > 3 else
           f'<p class="plain">Against rules + EV at a 3-player table, on the same deals every time.{start}</p>')
    spots = f' · {latest["spots_overridden"]:,} spots learned' if latest.get("spots_overridden") else ""
    return (f'<section><h2>{html.escape(title)}</h2>{verdict_box}{rule_table_lines(latest)}{crown}{how}{stale}'
            f'<p class="empty"><small>{html.escape(latest["label"])}: {latest["mean"]:+.1f} ± {1.96 * latest["se"]:.1f} bb/100 '
            f'(95% range) · {latest.get("hands", 0):,} deals · {latest.get("iterations", 0):,} training traversals{spots} · '
            f'scored {both(latest["at"], date=True)}</small></p>'
            f'<p class="caption">Each dot is one version of this run only; a new run starts whenever the settings change. '
            f'The vertical lines are the 95% range; above the dashed 0 line it beats rules + EV.</p>'
            f'{version_chart(rows, html.escape(title))}</section>')


def overview_tab(doc: dict | None, now: float, compare_doc: dict | None = None, exploit: list[dict] | None = None,
                 nine: list[dict] | None = None, others: dict[str, list[dict]] | None = None) -> str:
    """Strength and host figures of the shared bot from stats.json (published by `cotrain.py stats`)."""
    if not doc:
        return ('<section><h2>Strength and host</h2><p class="empty">No stats published yet. They appear once '
                "<code>python cotrain.py stats --every 5</code> is running on a training computer.</p></section>"
                + nine_max_card(nine, now) + other_runs(others, now))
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
    hard = {r["role"]: r for r in (strength_doc.get("tables") or []) if r.get("role") in ("attacker", "offtree") and "mean" in r}
    status_tiles = "".join([
        tile("Shared bot", runs.shared_label(int(pool["version"])) if pool.get("version") is not None else "–", f"{pool.get('iterations', 0):,} iterations" + shared_bot_age(pool, now)),
        tile("Situations learned", f"{pool.get('infosets', 0) / 1e6:.2f} M", f"cap {CAP / 1e6:.1f} M"),
        tile("Computer busy", f"{host['cpu_percent']:.0f} %" if host else "–", f"{host.get('cores', '?')} cores" if host else ""),
        tile("Memory used", f"{host['memory_used_gb']:.1f} GB" if host else "–",
             f"of {host['memory_total_gb']:.0f} GB" if host else ""),
    ])
    tiles = "".join([
        tile("Older index (0 to 100)", f"{shown:.0f}" if tag else "–", f"range {low:.0f} to {high:.0f}" if tag else "not scored yet"),
        tile("Against 2 tight players", f"{tag['mean']:+.0f}" if tag else "Not run yet",
             f"± {1.96 * tag['se']:.0f} bb/100" if tag else ""),
        tile("Against Slumbot (heads-up)", f"{slumbot['bb100']:+.0f}" if slumbot else "Not run yet",
             f"± {1.96 * slumbot['se']:.0f} bb/100 · {ago(slumbot_age)} ago" + (" · OLD" if slumbot_old else "") if slumbot else "needs the Mac benchmark"),
        tile("Against its best attacker", f"{hard['attacker']['mean']:+.0f}" if "attacker" in hard else "Not run yet",
             f"± {1.96 * hard['attacker']['se']:.0f} bb/100 · a trained exploiter" if "attacker" in hard else ""),
        tile("Against odd bet sizes", f"{hard['offtree']['mean']:+.0f}" if "offtree" in hard else "Not run yet",
             f"± {1.96 * hard['offtree']['se']:.0f} bb/100 · 1/3 pot to 2x pot" if "offtree" in hard else ""),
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
    harder = (" The best attacker is a bot trained for a few minutes only to beat this version, so the score is a "
              "lower bound on how exploitable it is (negative is expected). The odd-size bots raise to sizes the bot never "
              "trained on. Both are shown apart from the index. All-in hands are scored by equity, not by the cards that fell."
              if hard else "")
    by_table = (f"<section><h2>Strength by opponent</h2><p>Latest shared version against each fixed opponent.{note}{harder}</p>"
                f"{breakdown}<p>{heads_up}</p></section>" if rows else "")
    unit = "iterations in the shared bot"
    window = "of readings (last 24 h at most)"
    trainer = next((x for x in doc.get("now_running") or [] if x.get("service") == "trainer"), {})
    workers = (trainer.get("detail") or {}).get("workers")
    return (stale
            + '<h2 class="group">How strong is the bot</h2>'
            + headline_card(compare_doc, workers if isinstance(workers, int) else None, exploit)
            + nine_max_card(nine, now) + other_runs(others, now)
            + '<h2 class="group">What is running now</h2>'
            + now_running(doc, now) + f'<div class="tiles">{status_tiles}</div>'
            + '<details class="more"><summary>Behind the scenes: older measures and computer load</summary>'
            + f'<div class="tiles">{tiles}</div>'
            + score_card(history, unit, anchor_version)
            + captioned(strength("2 TAG", history, unit), "Winning rate against two tight, steady opponents. Higher is better; the vertical lines show the uncertainty.")
            + by_table
            + warm_start_section(load_warm_curve())
            + captioned(chart("How busy the training computer was (%)", series("cpu_percent"), lambda v: f"{v:.0f}%", window, 100),
                        "Near the top means the computer is using everything it has, which is what we want while training.")
            + captioned(chart("Memory in use (GB)", series("memory_used_gb"), lambda v: f"{v:.1f} GB", window),
                        "If this reaches the computer's limit, training slows down or stops.")
            + captioned(chart("Swap in use (GB)", series("swap_used_gb"), lambda v: f"{v:.1f} GB", window),
                        "Memory spilling onto the disk. Anything above 0 makes training slower.")
            + "</details>")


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
        try:
            from multiway_cfr.cotrain import rulesets as rulesets_tool
            compare_doc = rulesets_tool.fetch(release, Path(work))
        except (GitHubError, OSError):
            compare_doc = None
        try:
            from multiway_cfr.exploit import fetch_history
            exploit_history = fetch_history(release, Path(work))
        except (GitHubError, OSError, ValueError):
            exploit_history = []
        try:
            nine_history = fetch_history(release, Path(work), 9)
        except (GitHubError, OSError, ValueError):
            nine_history = []
        others: dict[str, list[dict]] = {}
        try:
            from multiway_cfr.exploit import other_histories
            for name in other_histories(release):
                others[name] = fetch_history(release, Path(work), name=name)
        except Exception as exc:  # a side run must never stop the page from publishing
            print(f"other runs not shown: {exc!r}", file=sys.stderr)
    now = time.time()
    body = machines_tab(entries, [], now, "")
    try:
        overview = overview_tab(doc, now, compare_doc, exploit_history, nine_history, others)
    except Exception as exc:  # partly filled stats.json: the ledger page must still publish
        print(f"stats not shown: {exc!r}", file=sys.stderr)
        doc, overview = None, overview_tab(None, now, compare_doc, nine=nine_history, others=others)
    try:
        rulesets = rulesets_tab(compare_doc, now)
    except Exception as exc:  # a half-written comparison must not stop the rest of the page
        print(f"rulesets not shown: {exc!r}", file=sys.stderr)
        rulesets = rulesets_tab(None, now)
    stamp = both(now, date=True)
    script = SCRIPT.replace("setInterval(() => { if (Date.now() - moved > 15000) location.reload(); }, 15000);", "")
    page = ('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>Co-training dashboard</title><style>{STYLE}</style><main><h1>3-player bot co-training</h1>"
            '<p class="empty" id="stale" hidden></p>'
            f"<p>The shared bot's strength, its training computer and who trains it, read from GitHub · updated {stamp} · "
            '<a href="../poker-advisor/dist/">Poker advisor</a></p>'
            '<nav><a href="#overview">Overview</a><a href="#rulesets">Rulesets</a><a href="#machines">Machines</a></nav>'
            f'<div class="tab on" id="overview">{overview}</div><div class="tab" id="rulesets">{rulesets}</div>'
            f'<div class="tab" id="machines">{body}</div></main>' + script + STALE_SCRIPT)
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
