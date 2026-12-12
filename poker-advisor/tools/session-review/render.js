// Renders a session review (review.js) as a short terminal summary and a self-contained HTML page.
const SUITS = {s: '♠', h: '♥', d: '♦', c: '♣'};
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (ch) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[ch]));
const signed = (x) => (x === null || x === undefined ? 'n/a' : `${x > 0 ? '+' : ''}${x}`);
const time = (t) => (t ? new Date(t).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'}) : '');
const date = (t) => (t ? new Date(t).toLocaleString([], {year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'}) : '');

/** "As Kd" as plain text, "??" for a card that was never read. */
const plain = (cards) => cards.map((c) => c || '??').join(' ');
const pairs = (s) => (s ? s.match(/../g) : []);

function cardHtml(c) {
  if (!c) return '<span class="card unread" title="never read">??</span>';
  const suit = c[1];
  return `<span class="card ${suit === 'h' || suit === 'd' ? 'red' : ''}">${esc(c[0])}${SUITS[suit] || esc(suit)}</span>`;
}
const cardsHtml = (cards) => cards.map(cardHtml).join('');

function textSummary(review, file) {
  const s = review.summary, u = s.unit;
  const lines = [
    `Session review: ${file}`,
    `${s.hands} hands (${s.counted} with a result read), ${date(s.start)} to ${time(s.end)}`,
    `Net: ${signed(s.net)} ${u}${s.bb100 !== null ? `   (${signed(s.bb100)} bb/100)` : ''}   won ${s.won}, lost ${s.lost}`,
    `VPIP ${s.vpipPct ?? 'n/a'}%   PFR ${s.pfrPct ?? 'n/a'}%`,
  ];
  if (s.biggestLosses.length) lines.push(`Biggest losses: ${s.biggestLosses.map((r) => `#${r.n} ${plain(pairs(r.hole))} ${signed(r.net)}`).join(', ')}`);
  if (s.showdownLosses.length) lines.push(`Lost at showdown: ${s.showdownLosses.map((r) => `#${r.n} ${plain(pairs(r.hole))} vs ${r.shown.map((o) => plain(pairs(o.cards))).join(' / ')}`).join(', ')}`);
  if (s.differs.length) lines.push(`Played differently from the advice: ${s.differs.length} hand(s)`);
  if (s.incomplete) lines.push(`${s.incomplete} hand(s) have board cards that were never read (shown as ??)`);
  if (review.skipped) lines.push(`${review.skipped} line(s) in the log could not be read and were skipped`);
  return lines.join('\n');
}

function handRow(r) {
  const tags = [r.incomplete && 'incomplete', r.differs && 'differs', r.net !== null && r.net < 0 && 'lost', r.showdown && 'showdown'].filter(Boolean);
  const lines = r.streets.map((s) => `<div class="${s.differs ? 'diff' : ''}">${esc(s.street)}: you ${esc(s.did ? s.did.toLowerCase() : 'not seen')}${s.advised ? `, advice ${esc(s.headline || s.advised)}` : ''}</div>`).join('');
  const shown = r.shown.map((o) => `<div>Player ${esc(o.seat)} showed ${cardsHtml(pairs(o.cards))}</div>`).join('');
  const netCell = r.net === null ? `<span class="muted" title="${esc(r.netWhy)}">n/a</span>` : `<span class="${r.net > 0 ? 'win' : r.net < 0 ? 'loss' : ''}">${signed(r.net)}</span>${r.estimated ? '<span class="muted" title="from the last stack seen in the hand">*</span>' : ''}`;
  return `<tr data-tags="${tags.join(' ')}">
  <td>${r.n}<div class="muted">${time(r.t0)}</div></td>
  <td>${esc(r.position || '?')}${r.position && !r.positionSure ? '<span class="muted" title="dealer button not seen">?</span>' : ''}</td>
  <td>${cardsHtml(pairs(r.hole))}</td>
  <td>${r.boardSeen ? cardsHtml(r.board) : '<span class="muted">no flop</span>'}${r.incomplete ? `<div class="warn">card ${r.missing.join(', ')} not read</div>` : ''}</td>
  <td>${netCell}</td>
  <td>${lines}${shown}${r.folded ? `<div class="muted">folded on the ${esc(r.folded)}</div>` : ''}</td>
</tr>`;
}

function listItems(rows, fn) { return rows.length ? `<ul>${rows.map((r) => `<li>${fn(r)}</li>`).join('')}</ul>` : '<p class="muted">None.</p>'; }

function htmlReport(review, file) {
  const s = review.summary, u = esc(s.unit);
  const pos = Object.entries(s.byPosition).sort((a, b) => b[1].hands - a[1].hands)
    .map(([k, p]) => `<tr><td>${esc(k)}</td><td>${p.hands}</td><td>${p.vpipPct ?? ''}%</td><td>${p.pfrPct ?? ''}%</td><td class="${p.net > 0 ? 'win' : p.net < 0 ? 'loss' : ''}">${signed(p.net)}</td></tr>`).join('');
  const handRef = (r) => `<a href="#" data-goto="${r.n}">#${r.n}</a> ${cardsHtml(pairs(r.hole))}`;
  return `<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Session review ${esc(date(s.start))}</title>
<style>
:root{color-scheme:light dark;--bg:#fff;--fg:#1d1d1f;--muted:#6e6e73;--line:#e5e5ea;--win:#1a7f37;--loss:#c62828;--warn:#b26a00;--card:#f5f5f7}
@media (prefers-color-scheme:dark){:root{--bg:#1c1c1e;--fg:#f2f2f7;--muted:#9a9aa0;--line:#38383a;--win:#4ac26b;--loss:#ff6b6b;--warn:#ffb340;--card:#2c2c2e}}
body{font:14px/1.45 -apple-system,system-ui,sans-serif;background:var(--bg);color:var(--fg);margin:0;padding:20px;max-width:1100px}
h1{font-size:20px;margin:0 0 4px}h2{font-size:16px;margin:24px 0 8px}
.muted{color:var(--muted)}.win{color:var(--win)}.loss{color:var(--loss)}.warn{color:var(--warn);font-size:12px}
.tiles{display:flex;flex-wrap:wrap;gap:10px;margin:14px 0}.tile{background:var(--card);border-radius:10px;padding:10px 14px;min-width:120px}
.tile b{display:block;font-size:22px}
table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
.card{display:inline-block;background:var(--card);border-radius:4px;padding:0 4px;margin-right:2px;font-weight:600}.card.red{color:var(--loss)}.card.unread{color:var(--warn)}
.diff{color:var(--warn)}.filters button{margin-right:6px;padding:4px 10px;border-radius:14px;border:1px solid var(--line);background:var(--card);color:var(--fg);cursor:pointer}
.filters button.on{border-color:var(--fg)}tr.hl{outline:2px solid var(--warn)}
</style></head><body>
<h1>Session review</h1>
<div class="muted">${esc(date(s.start))} to ${esc(time(s.end))} · ${esc(file)}</div>
<div class="tiles">
  <div class="tile"><span class="muted">Net</span><b class="${s.net > 0 ? 'win' : s.net < 0 ? 'loss' : ''}">${signed(s.net)} ${u}</b></div>
  <div class="tile"><span class="muted">bb/100</span><b>${s.bb100 === null ? 'n/a' : signed(s.bb100)}</b></div>
  <div class="tile"><span class="muted">Hands</span><b>${s.hands}</b><span class="muted">${s.counted} with result</span></div>
  <div class="tile"><span class="muted">VPIP / PFR</span><b>${s.vpipPct ?? 'n/a'}% / ${s.pfrPct ?? 'n/a'}%</b></div>
  <div class="tile"><span class="muted">Won / lost</span><b>${s.won} / ${s.lost}</b></div>
</div>
${s.incomplete ? `<p class="warn">${s.incomplete} hand(s) have board cards that were never read; they show as ?? and are marked incomplete.</p>` : ''}
${s.bb100 === null && s.counted ? '<p class="warn">Results are not in big blinds (chips table without the "1 BB =" setting), so bb/100 is not shown.</p>' : ''}
<h2>By position</h2>
<table><tr><th>Position</th><th>Hands</th><th>VPIP</th><th>PFR</th><th>Net ${u}</th></tr>${pos}</table>
<h2>Biggest losses</h2>${listItems(s.biggestLosses, (r) => `${handRef(r)} <span class="loss">${signed(r.net)}</span>`)}
<h2>Biggest wins</h2>${listItems(s.biggestWins, (r) => `${handRef(r)} <span class="win">${signed(r.net)}</span>`)}
<h2>Lost at showdown</h2>${listItems(s.showdownLosses, (r) => `${handRef(r)} lost to ${r.shown.map((o) => cardsHtml(pairs(o.cards))).join(' / ')} on ${cardsHtml(r.board)} <span class="loss">${signed(r.net)}</span>`)}
<h2>Played differently from the advice</h2>${listItems(s.differs, (r) => `${handRef(r)} ${r.streets.filter((x) => x.differs).map((x) => `${esc(x.street)}: you ${esc(x.did.toLowerCase())}, advice ${esc(x.headline || x.advised)}`).join('; ')} <span class="${r.net > 0 ? 'win' : r.net < 0 ? 'loss' : 'muted'}">${signed(r.net)}</span>`)}
<h2>All hands</h2>
<div class="filters"><button class="on" data-f="">All</button><button data-f="lost">Lost</button><button data-f="differs">Differs from advice</button><button data-f="showdown">Showdown</button><button data-f="incomplete">Incomplete</button></div>
<table id="hands"><tr><th>#</th><th>Pos</th><th>Hand</th><th>Board</th><th>Net ${u}</th><th>Streets</th></tr>
${review.hands.map(handRow).join('\n')}
</table>
<p class="muted">What you did is worked out from the chips seen in front of you, so a quick call can be missed (shown as "not seen"). * = result from the last stack seen in the hand. Advice is what the overlay showed on your turn.</p>
<script>
document.querySelectorAll('.filters button').forEach((b) => b.onclick = () => {
  document.querySelectorAll('.filters button').forEach((x) => x.classList.toggle('on', x === b));
  document.querySelectorAll('#hands tr[data-tags]').forEach((tr) => { tr.style.display = !b.dataset.f || tr.dataset.tags.split(' ').includes(b.dataset.f) ? '' : 'none'; });
});
document.querySelectorAll('[data-goto]').forEach((a) => a.onclick = (e) => {
  e.preventDefault();
  const tr = document.querySelectorAll('#hands tr[data-tags]')[a.dataset.goto - 1];
  if (!tr) return;
  document.querySelectorAll('tr.hl').forEach((x) => x.classList.remove('hl'));
  tr.style.display = ''; tr.classList.add('hl'); tr.scrollIntoView({block: 'center'});
});
</script>
</body></html>
`;
}

module.exports = {textSummary, htmlReport};
