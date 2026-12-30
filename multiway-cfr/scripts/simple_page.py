"""The dashboard's front page: where the bot stands, in plain English. Everything longer is in details.html."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

GOAL = 15.0
RECENT = 12
HKT = timezone(timedelta(hours=8))
SERIES = (("frozen_r6a", "Best bot (R6-A)", "a"), ("candidate", "Bot in training", "b"))


def stamp(value: str | float) -> datetime:
    if isinstance(value, str):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    return datetime.fromtimestamp(value, timezone.utc)


def when(value: datetime) -> str:
    local = value.astimezone(HKT)
    return f"{local.day} {local:%b}, {local:%H:%M} HKT"


def day(value: datetime) -> str:
    local = value.astimezone(HKT)
    return f"{local.day} {local:%b}"


def read_experiments(path: Path) -> dict | None:
    """The hand-kept notes (dashboard/experiments.json); ``None`` when missing or malformed."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        stamp(doc["updated"])
        if doc["now"] is not None:
            str(doc["now"]["text"]), stamp(doc["now"]["until"])
        for row in doc["rows"]:
            stamp(row["date"]), str(row["title"]), str(row["result"]), str(row["verdict"])
        return doc
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return None


def score_card(rows: list[dict], key: str, name: str, css: str) -> str:
    scores = [r[key]["bb100"] for r in rows[-RECENT:]]
    average = sum(scores) / len(scores)
    hits = sum(s >= GOAL for s in scores)
    if average >= GOAL:
        verdict, tone = "Above the goal", "good"
    elif average > 0:
        verdict, tone = "Winning, but below the goal", "warn"
    else:
        verdict, tone = "Not winning", "bad"
    return (f'<div class="card score"><h3><i class="dot {css}"></i>{name}</h3><p class="big">{average:+.0f}</p>'
            f'<p class="{tone}"><b>{verdict}</b></p><p class="muted">Average of the last {len(scores)} checks. '
            f'{hits} of {len(scores)} reached +{GOAL:.0f}. Latest: {scores[-1]:+.0f}.</p></div>')


def chart(rows: list[dict]) -> str:
    width, height, left, right, top, bottom = 640, 270, 56, 12, 12, 30
    values = [r[key]["bb100"] for r in rows for key, _, _ in SERIES] + [0.0, GOAL]
    low, high = min(values) // 10 * 10, -(-max(values) // 10) * 10
    times = [stamp(r["scored_utc"]).timestamp() for r in rows]
    span = (times[-1] - times[0]) or 1.0

    def x(t: float) -> float:
        return left + (t - times[0]) / span * (width - left - right)

    def y(v: float) -> float:
        return top + (high - v) / ((high - low) or 1) * (height - top - bottom)

    parts = []
    for tick in range(int(low), int(high) + 1, 10):
        parts.append(f'<line class="grid" x1="{left}" x2="{width - right}" y1="{y(tick):.1f}" y2="{y(tick):.1f}"/>'
                     f'<text x="{left - 6}" y="{y(tick) + 4:.1f}" text-anchor="end">{format(tick, "+d") if tick else 0}</text>')
    parts.append(f'<line class="goal" x1="{left}" x2="{width - right}" y1="{y(GOAL):.1f}" y2="{y(GOAL):.1f}"/>'
                 f'<text class="goaltext" x="{width - right}" y="{y(GOAL) - 5:.1f}" text-anchor="end">goal +{GOAL:.0f}</text>')
    for key, name, css in SERIES:
        points = [(x(t), y(r[key]["bb100"]), r) for t, r in zip(times, rows)]
        path = " ".join(f"{px:.1f},{py:.1f}" for px, py, _ in points)
        parts.append(f'<polyline class="line {css}" points="{path}"/>')
        parts += [f'<circle class="pt {css}" cx="{px:.1f}" cy="{py:.1f}" r="3"><title>{name}, '
                  f'{when(stamp(r["scored_utc"]))}: {r[key]["bb100"]:+.1f}</title></circle>' for px, py, r in points]
    parts.append(f'<text x="{left}" y="{height - 6}">{day(stamp(rows[0]["scored_utc"]))}</text>'
                 f'<text x="{width - right}" y="{height - 6}" text-anchor="end">{day(stamp(rows[-1]["scored_utc"]))}</text>')
    legend = "".join(f'<span><i class="dot {css}"></i>{name}</span>' for _, name, css in SERIES)
    return (f'<div class="card"><p class="legend">{legend}</p><svg viewBox="0 0 {width} {height}" role="img" '
            f'aria-label="Scores against Rules+EV over time">{"".join(parts)}</svg></div>')


def table(rows: list[dict]) -> str:
    body = "".join(
        f'<tr><td>{when(stamp(r["scored_utc"]))}</td><td>{r["frozen_r6a"]["bb100"]:+.1f}</td>'
        f'<td>{r["candidate"]["bb100"]:+.1f}</td></tr>' for r in reversed(rows[-RECENT:]))
    return ('<details class="card"><summary>Show the numbers</summary><table><thead><tr><th>Checked</th>'
            f'<th>Best bot</th><th>In training</th></tr></thead><tbody>{body}</tbody></table></details>')


def now_section(cycle: dict | None, notes: dict | None, now: float) -> str:
    lines = []
    note = (notes or {}).get("now")
    if note and now <= stamp(note["until"]).timestamp():
        lines.append(f'<p>{escape(note["text"])}</p><p class="muted">Written {when(stamp(notes["updated"]))}.</p>')
    last = (cycle or {}).get("last_attempt")
    if last:
        at = when(stamp(last["utc"]))
        if last["status"] == "ok":
            lines.append(f"<p>Training was running at the last automatic check ({at}).</p>")
        elif last["reason"] == "trainer-not-running":
            lines.append(f"<p>Training was paused at the last automatic check ({at}), so no new score was taken.</p>")
        else:
            lines.append(f'<p class="warn">The last automatic check ({at}) did not produce a score.</p>')
    if not lines:
        lines.append("<p>No recent information.</p>")
    return f'<h2>What is happening now</h2><div class="card">{"".join(lines)}</div>'


def experiments_section(notes: dict | None) -> str:
    if not notes or not notes["rows"]:
        return ""
    items = "".join(
        f'<li><p class="muted">{day(stamp(r["date"]))}</p><p><b>{escape(r["title"])}</b></p>'
        f'<p>{escape(r["result"])}. {escape(r["verdict"])}.</p></li>' for r in notes["rows"])
    return ('<h2>Latest experiments</h2><div class="card"><ul>' + items + '</ul><p class="muted">These are one-off '
            'practice tests. Each used its own cards, so their numbers do not compare with the chart above.</p></div>')


STYLE = """
:root{color-scheme:light dark;--bg:#f6f6f4;--card:#fff;--ink:#17181a;--muted:#62666d;--line:#e2e2de;
--a:#2a6fdb;--b:#d9730d;--good:#157f3b;--warn:#9a5b00;--bad:#b3261e}
@media (prefers-color-scheme:dark){:root{--bg:#121314;--card:#1c1e20;--ink:#eceded;--muted:#a0a5ad;--line:#303336;
--a:#6ea8ff;--b:#ffa45c;--good:#5fd08a;--warn:#f0b455;--bad:#ff8a80}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,-apple-system,sans-serif}
main{max-width:720px;margin:0 auto;padding:24px 16px 48px}h1{font-size:26px;margin:0 0 8px}h2{font-size:19px;margin:32px 0 10px}
h3{font-size:15px;margin:0}p{margin:6px 0}a{color:var(--a)}.muted{color:var(--muted);font-size:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;margin:12px 0;overflow-x:auto}
.scores{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px}.scores .card{margin:0}
.big{font-size:52px;font-weight:700;line-height:1.1;margin:8px 0 0}.good{color:var(--good)}.warn{color:var(--warn)}.bad{color:var(--bad)}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;background:var(--a)}.dot.b{background:var(--b)}
.legend span{margin-right:16px;font-size:14px}svg{width:100%;height:auto;min-width:300px}svg text{fill:var(--muted);font-size:12px}
.grid{stroke:var(--line)}.goal{stroke:var(--good);stroke-width:2;stroke-dasharray:6 4}svg .goaltext{fill:var(--good)}
.line{fill:none;stroke-width:2;stroke:var(--a)}.line.b{stroke:var(--b)}.pt{fill:var(--a)}.pt.b{fill:var(--b)}
table{width:100%;border-collapse:collapse;font-size:14px;margin-top:10px}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line)}
summary{cursor:pointer}@media (max-width:520px){svg text{font-size:20px}}ul{list-style:none;margin:0;padding:0}li{padding:10px 0;border-bottom:1px solid var(--line)}li p{margin:2px 0}
"""

# The VM publisher writes last-publish.json every 10 minutes; say so when it stops or fails.
STALE = """<script>fetch("last-publish.json",{cache:"no-store"}).then(function(r){return r.json()}).then(function(s){
var old=Date.now()/1000-s.ts>1200;if(old||s.status!=="ok"){var e=document.getElementById("stale");e.hidden=false;
e.textContent=old?"This page has not updated for over 20 minutes. The numbers may be out of date.":
"The last page update failed. The numbers may be out of date."}}).catch(function(){})</script>"""


def simple_page(cycle: dict | None, notes: dict | None, now: float) -> str:
    rows = (cycle or {}).get("rows") or []
    if rows:
        cards = "".join(score_card(rows, *series) for series in SERIES)
        scored = stamp(rows[-1]["scored_utc"])
        old = (f'<p class="warn">No new score since {when(scored)}.</p>' if now - scored.timestamp() > 8 * 3600 else "")
        scores = (f'<h2>Score against Rules+EV</h2><p class="muted">Latest check: {when(scored)}.</p>{old}'
                  f'<div class="scores">{cards}</div><h2>Over time</h2>{chart(rows)}{table(rows)}')
    else:
        scores = "<h2>Score against Rules+EV</h2><p>No score available yet.</p>"
    return ('<!doctype html><html lang="en"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>Poker AI progress</title><style>{STYLE}</style><main><h1>Poker AI progress</h1>'
            f'<p><b>Goal:</b> a bot that beats Rules+EV, the advisor built from fixed rules, by at least +{GOAL:.0f} '
            'every time it is checked.</p><p class="muted">Scores are big blinds won per 100 hands. 0 is break-even. '
            'They come from simulated 6-player games with no rake, not from real people.</p>'
            '<p class="warn" id="stale" hidden></p>'
            f'{scores}{now_section(cycle, notes, now)}{experiments_section(notes)}'
            f'<p class="muted">Page built {when(stamp(now))}. <a href="details.html">Full technical history (in Chinese)</a> · '
            f'<a href="../poker-advisor/dist/">Poker advisor</a></p></main>{STALE}')
