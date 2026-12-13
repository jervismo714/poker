const {groupRows, cumulative} = require('./review.js');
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
  lines.push(`Hero walks excluded: ${s.walks}, unknown: ${s.unknown}`);
  if (!review.opponents.length) lines.push('Opponent actions not recorded in this log.');
  for (const g of review.opponents) {
    const stats = Object.entries(g.stats).map(([m, v]) => `${m} ${v.n}/${v.opp} (+${v.unknown} unknown)`);
    lines.push(`${g.id || 'Unattributed'} · ${g.hands} hands, walks excluded: ${g.walks} · ${stats.join(' · ')} · won: not recorded`);
  }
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
  const netCell = r.net === null ? `<span class="${r.check ? 'warn' : 'muted'}" title="${esc(r.netWhy)}">${r.check ? 'needs check' : 'n/a'}</span>` : `<span class="${r.net > 0 ? 'win' : r.net < 0 ? 'loss' : ''}">${signed(r.net)}</span>${r.estimated ? '<span class="muted" title="from the last stack seen in the hand">*</span>' : ''}${r.method ? `<div class="muted m">${esc(r.method)}</div>` : ''}`;
  return `<tr data-tags="${tags.join(' ')}">
  <td>${r.n}${r.opponents?.length ? `<details><summary>Keys</summary>${esc(r.uid)}${r.opponents.map(p => '<div>' + esc(p.k) + ' ' + esc(p.id || '?') + '</div>').join('')}</details>` : ''}<div class="muted">${time(r.t0)}</div></td>
  <td>${esc(r.position || '?')}${r.position && !r.positionSure ? '<span class="muted" title="dealer button not seen">?</span>' : ''}</td>
  <td>${cardsHtml(pairs(r.hole))}</td>
  <td>${r.boardSeen ? cardsHtml(r.board) : '<span class="muted">no flop</span>'}${r.incomplete ? `<div class="warn">card ${r.missing.join(', ')} not read</div>` : ''}</td>
  <td>${netCell}</td>
  <td>${lines}${shown}${r.folded ? `<div class="muted">folded on the ${esc(r.folded)}</div>` : ''}</td>
</tr>`;
}

function listItems(rows, fn) { return rows.length ? `<ul>${rows.map((r) => `<li>${fn(r)}</li>`).join('')}</ul>` : '<p class="muted">None.</p>'; }

const quote = value => "'" + String(value).replaceAll("'", "'\\''") + "'";

function controls(review, g) {
  if (!review.target) return '';
  const base = 'npm run review -- ' + quote(review.target) + (review.out ? ' --out ' + quote(review.out) : '');
  const inputs = ['hands', 'vpip', 'pfr', 'won'].map(name => {
    const value = g.manual?.[name === 'hands' ? name : name + 'Pct'] ?? '';
    return `<label>${name} <input name="${name}" type="number" min="0" ${name === 'hands' ? 'step="1"' : 'step="0.01" max="100"'} value="${esc(value)}"></label>`;
  }).join(' ');
  return `<details><summary>Edit or clear ${review.scope} snapshot</summary>
  <form data-base="${esc(base)}" data-id="${esc(quote(g.id))}">
  <fieldset><legend>Leave missing values blank</legend>${inputs}
  <input type="hidden" name="scope" value="${review.scope}">
  <label>Verify every <input type="number" name="interval" min="10" max="20" required value="${review.every}"> hands</label>
  <select aria-label="Operation" name="operation"><option value="set">Set</option><option value="clear">Clear</option><option value="review">Review only</option></select>
  <button>Prepare command</button></fieldset>
  <label>Run from poker-advisor and reload this report
  <textarea readonly rows="3">${esc(base)} --scope ${review.scope} --verify-every ${review.every} --snapshot ${esc(quote(g.id))} hands=N vpip=P pfr=P won=P</textarea></label>
  </form><p>Switch scope by running <code>${esc(base)} --scope ${review.scope === 'session' ? 'table' : 'session'} --verify-every ${review.every}</code></p></details>`;
}

function opponentSection(review) {
  if (!review.opponents?.length) return '<h2>Opponents, offline</h2><p>Opponent actions not recorded in this log.</p>';
  const manual = v => v == null ? '—' : esc(v) + '%';
  return `<h2>Opponents, offline</h2>
  <p>Manual values are entered by hand from the table's profile and not combined with observed counts.
  Observed percentages require 20 known opportunities. AF shows bets and raises over calls.</p>
  <p>Cards shown at showdown are only the hands that got there; they are not this player's range.</p>
  ${review.opponents.map(g => {
    const m = g.manual;
    const label = g.id || 'Unattributed (session totals)';
    const rows = [['VPIP', 'vpip'], ['PFR', 'pfr'], ['3-bet', 'threeBet'], ['C-bet', 'cbet'], ['AF', 'af']].map(([label, key]) => {
      const s = g.stats[key];
      return `<tr><th>${label}</th><td>${manual(m?.[key + 'Pct'])}</td><td>${s.n}/${s.opp} (+${s.unknown} unknown) ${s.pct === null ? '' : s.pct + '%'}</td></tr>`;
    }).join('');
    return `<h3>${esc(label)}</h3>
    <table><tr><th>Stat</th><th>Manual · ${esc(review.scope || 'session')} ${m ? date(m.at) : ''}</th><th>Observed · walks excluded: ${g.walks}</th></tr>
    <tr><th>Hands</th><td>${esc(m?.hands ?? '—')}</td><td>${g.hands}</td></tr>${rows}
    <tr><th>Won %</th><td>${manual(m?.wonPct)}</td><td>not recorded</td></tr></table>
    ${m ? `<p>Verified at hand ${esc(m.asOf.uid)} / ${date(m.asOf.t0)}; ${g.since} distinct completed hands observed since.</p>` : ''}
    ${g.id ? controls(review, g) : ''}
    ${g.id ? listItems([...g.lines], ([key, l]) => `${esc(key)}: ${l.hands} ${key.endsWith(' unknown') ? 'unknown' : 'known'}, shown ${l.classes.length} ${esc(l.classes.join(', '))}`) : ''}`;
  }).join('')}`;
}


// The functions below are written into the page as well (String(fn)), so they may only use each other.
const slimRow = (r) => ({n: r.n, check: r.check, t0: r.t0, position: r.position, net: r.net, estimated: r.estimated, unit: r.unit, bb: r.bb, vpip: r.vpip,
  pfr: r.pfr, threeBet: r.threeBet, walk: r.walk, session: r.session, players: r.players});

function filterRows(rows, f) {
  const day = (t) => { const d = new Date(t); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
  return rows.filter((r) => (!f.from || (r.t0 && day(r.t0) >= f.from)) && (!f.to || (r.t0 && day(r.t0) <= f.to)) &&
    (!f.size || r.players === +f.size) && (!f.stake || r.bb === +f.stake));
}

function tableHtml(res, by, adv, label) {
  const E = (x) => String(x == null ? '' : x).replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const sg = (x) => (x > 0 ? '+' : '') + x;
  const unk = (why) => '<span class="muted" title="' + E(why) + '">unknown</span>';
  const pc = (v, g) => (v === null ? unk('no hands with this information') : v + '%');
  const mark = (g) => (g.estimatedUsed && g.estimated ? '<span class="muted" title="' + g.estimated + ' result(s) estimated from the last stack seen in the hand">*</span>' : '');
  const money = (v, g, why) => (v === null ? unk(why) : sg(v) + mark(g));
  const cols = [
    ['Hands', (g) => g.hands], ['Hands won', (g) => (g.counted ? g.won + ' of ' + g.counted : unk('no hand with a result'))],
    ['Profit (chips)', (g) => money(g.profitChips, g, g.counted ? 'chips need the "1 BB =" setting' : 'no hand with a result')],
    ['Profit (BB)', (g) => money(g.profitBB, g, g.counted ? 'big blinds need the "1 BB =" setting' : 'no hand with a result')],
    ['bb/100', (g) => (g.bb100 === null ? unk('needs big blinds and a hand with a result') : sg(g.bb100))],
    ['VPIP', (g) => pc(g.vpipPct)], ['PFR', (g) => pc(g.pfrPct)],
    ...(adv ? [['3-bet', (g) => pc(g.threeBetPct)], ['With result', (g) => g.counted], ['Needs check', (g) => g.needsCheck], ['Walks', (g) => g.walks], ['Unknown', (g) => g.unknown],
      ['Estimated', (g) => (g.estimated ? g.estimated + (g.estimatedUsed ? ' used' : ' left out') : 0)]] : []),
  ];
  const row = (g, total) => {
    if (!g.hands) return '<tr class="empty"><th scope="row">' + E(g.key) + '</th><td>0</td>' + cols.slice(1).map(() => '<td class="muted">–</td>').join('') + '</tr>';
    const cls = total ? 'total' : g.counted >= 20 && g.profitBB > 0 ? 'up' : g.counted >= 20 && g.profitBB < 0 ? 'down' : '';
    return '<tr class="' + cls + '"' + (!total && g.counted < 20 ? ' title="small sample: fewer than 20 hands with a result"' : '') + '><th scope="row">' + E(g.key) + '</th>' + cols.map(([, f]) => '<td>' + f(g) + '</td>').join('') + '</tr>';
  };
  return '<table class="grid"><thead><tr><th scope="col">' + E(label) + '</th>' + cols.map(([h]) => '<th scope="col">' + h + '</th>').join('') + '</tr></thead><tbody>' +
    res.groups.map((g) => row(g)).join('') + row(res.total, true) + '</tbody></table>';
}

function overviewHtml(rows, res, estimated) {
  const t = res.total, E = (x) => String(x).replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const sg = (x) => (x > 0 ? '+' : '') + x;
  const u = (v, why) => (v === null ? '<span class="muted" title="' + E(why) + '">unknown</span>' : v);
  const p = (v) => u(v === null ? null : v + '%', 'no hands with this information');
  const sessions = new Set(rows.map((r) => r.session || 'unknown')).size;
  const list = [
    ['Hands', t.hands], ['Hands with a result', t.counted], ['Hands won', t.counted ? t.won + ' (' + Math.round((100 * t.won) / t.counted) + '%)' : u(null, 'no hand with a result')],
    ['Sessions', sessions], ['VPIP', p(t.vpipPct)], ['PFR', p(t.pfrPct)], ['3-bet', p(t.threeBetPct)],
    ['Profit (BB)', u(t.profitBB === null ? null : sg(t.profitBB), 'needs big blinds (the "1 BB =" setting) and a hand with a result')],
    ['Profit (chips)', u(t.profitChips === null ? null : sg(t.profitChips), 'needs the "1 BB =" setting on a big-blind log, or a chips log')],
    ['bb/100', u(t.bb100 === null ? null : sg(t.bb100), 'needs big blinds and a hand with a result')],
    ['Estimated results', t.estimated + (estimated ? ' (included)' : ' (left out)')],
    ['Needs check', t.needsCheck ? '<span class="warn" title="the stack change and the chips put in disagree: left out, see the hand list">' + t.needsCheck + ' hand(s)</span>' : 0],
  ];
  return '<dl class="kv">' + list.map(([k, v]) => '<div><dt>' + k + '</dt><dd>' + v + '</dd></div>').join('') + '</dl>';
}

function chartSvg(points, unit) {
  if (!points.length) return '<p class="muted">No hand with a result in this selection: nothing to plot.</p>';
  const W = 640, H = 240, L = 44, R = 12, T = 12, B = 28;
  const ys = points.map((q) => q.cum).concat(0), lo = Math.min(...ys), hi = Math.max(...ys), span = hi - lo || 1;
  const X = (n) => L + ((W - L - R) * (points.length > 1 ? n - 1 : 0.5)) / Math.max(points.length - 1, 1);
  const Y = (v) => T + ((H - T - B) * (hi - v)) / span;
  const line = points.map((q, i) => (i ? 'L' : 'M') + X(q.n).toFixed(1) + ' ' + Y(q.cum).toFixed(1)).join('');
  const area = line + 'L' + X(points[points.length - 1].n).toFixed(1) + ' ' + Y(0).toFixed(1) + 'L' + X(1).toFixed(1) + ' ' + Y(0).toFixed(1) + 'Z';
  const y0 = Y(0).toFixed(1), tick = (v) => '<text x="' + (L - 6) + '" y="' + (Y(v) + 4).toFixed(1) + '" text-anchor="end">' + +v.toFixed(1) + '</text>';
  return '<svg class="chart" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="Cumulative profit in ' + unit + ' against hands played, ending at ' + points[points.length - 1].cum + '" data-pts="' + points.map((q) => q.cum).join(',') + '">' +
    '<defs><clipPath id="cu"><rect x="0" y="0" width="' + W + '" height="' + y0 + '"/></clipPath><clipPath id="cd"><rect x="0" y="' + y0 + '" width="' + W + '" height="' + H + '"/></clipPath></defs>' +
    '<path d="' + area + '" fill="var(--good)" fill-opacity=".16" clip-path="url(#cu)"/><path d="' + area + '" fill="var(--bad)" fill-opacity=".16" clip-path="url(#cd)"/>' +
    '<line x1="' + L + '" x2="' + (W - R) + '" y1="' + y0 + '" y2="' + y0 + '" stroke="var(--dim)" stroke-dasharray="4 4"/>' + tick(hi) + tick(lo) + (lo < 0 && hi > 0 ? tick(0) : '') +
    '<path d="' + line + '" fill="none" stroke="var(--text)" stroke-width="2" stroke-linejoin="round"/>' +
    '<text x="' + L + '" y="' + (H - 8) + '">hand 1</text><text x="' + (W - R) + '" y="' + (H - 8) + '" text-anchor="end">' + points.length + ' hands with a result</text>' +
    '<line class="cursor" y1="' + T + '" y2="' + (H - B) + '" stroke="var(--dim)" visibility="hidden"/></svg>';
}

const ICONS = {
  overview: '<rect x="3" y="3" width="7" height="9"/><rect x="14" y="3" width="7" height="5"/><rect x="14" y="12" width="7" height="9"/><rect x="3" y="16" width="7" height="5"/>',
  positions: '<path d="M3 3v18h18"/><path d="M7 16v-5M12 16V7M17 16v-3"/>',
  opponents: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
  hands: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
};
const rail = ([id, label]) => `<a href="#${id}" aria-label="${label}" title="${label}"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[id]}</svg><span>${label}</span></a>`;

const CSS = `
:root{color-scheme:dark;--bg:#070708;--card:#0f0f12;--line:#26262c;--text:#f5f5f7;--dim:#9a9aa6;--good:#5be3a0;--bad:#ff8a8a;--warn:#fbbf24;--field:#0a0a0c;--sheet:#15151a;--win:var(--good);--loss:var(--bad);--muted:var(--dim)}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.5 'Fira Sans',system-ui,sans-serif;padding:16px 16px 16px 92px}
h1{font-size:20px;margin:0 0 2px}h2{font-size:15px;margin:0 0 12px}h3{overflow-wrap:anywhere}
.num,td,.kv dd,svg text{font-family:'Fira Code',ui-monospace,monospace;font-variant-numeric:tabular-nums}
.rail{position:fixed;left:12px;top:12px;bottom:12px;width:64px;background:var(--card);border:1px solid var(--line);border-radius:32px;display:flex;flex-direction:column;align-items:center;gap:6px;padding:10px 0}
.rail a{width:44px;height:44px;display:grid;place-items:center;border-radius:22px;color:var(--dim);text-decoration:none}
.rail a:hover{background:var(--sheet);color:var(--text)}.rail a span{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
:focus-visible{outline:2px solid var(--warn);outline-offset:2px}
.layout{display:grid;grid-template-columns:260px minmax(0,1fr);gap:16px;margin-top:14px;align-items:start}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;margin-bottom:16px;min-width:0}
.fpanel{position:sticky;top:12px}.fpanel summary{font-weight:600;cursor:pointer;min-height:44px;display:flex;align-items:center}
label{display:block;margin:10px 0 0;color:var(--dim);font-size:12px}
input,select,textarea,button{font:inherit;color:var(--text);background:var(--field);border:1px solid var(--line);border-radius:8px;padding:8px 10px;min-height:44px}
label input,label select{display:block;width:100%;margin-top:4px}label.check{display:flex;gap:8px;align-items:center;color:var(--text)}label.check input{width:20px;min-height:20px;margin:0}
textarea{width:100%}form input{width:6em}fieldset{margin:8px 0;border:1px solid var(--line);border-radius:8px}summary{cursor:pointer}
button{cursor:pointer}button:hover{background:var(--sheet)}.fpanel button{width:100%;margin-top:14px}
.kv{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:0 24px;margin:0}.kv div{display:flex;justify-content:space-between;gap:12px;border-bottom:1px solid var(--line);padding:8px 0}.kv dt{color:var(--dim)}.kv dd{margin:0;text-align:right}
.seg{display:inline-flex;border:1px solid var(--line);border-radius:10px;overflow:hidden;margin:0 8px 10px 0}.seg button{border:0;border-radius:0;background:transparent;color:var(--dim);padding:0 14px}.seg button[aria-pressed=true]{background:var(--sheet);color:var(--text);box-shadow:inset 0 -2px var(--text)}.seg button:disabled{opacity:.5;cursor:not-allowed}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid var(--line);padding:8px;text-align:left;vertical-align:top}th{color:var(--dim);font-weight:500}
.grid td,.grid thead th:not(:first-child){text-align:right;white-space:nowrap}.grid tbody th{color:var(--text);font-weight:600}.grid tr.up{background:rgba(91,227,160,.08)}.grid tr.down{background:rgba(255,138,138,.08)}.grid tr.total{font-weight:700;border-top:2px solid var(--line)}.grid tr.empty{color:var(--dim)}
.muted{color:var(--dim)}.win{color:var(--good)}.loss{color:var(--bad)}.warn{color:var(--warn)}.m{font-size:11px}
.chart{width:100%;height:auto;max-height:280px}.chart text{fill:var(--dim);font-size:11px}
.card.hand{display:inline-block;background:var(--sheet);border-radius:4px;padding:0 4px;margin-right:2px;font-weight:600}.card.hand.red{color:var(--bad)}
span.card{display:inline-block;background:var(--sheet);border-radius:4px;padding:0 4px;margin-right:2px;font-weight:600;border:0;margin-bottom:0;min-width:0}span.card.red{color:var(--bad)}span.card.unread{color:var(--warn)}
.diff{color:var(--warn)}.filters button{margin-right:6px;min-height:36px;border-radius:18px;padding:0 12px}.filters button.on{border-color:var(--text)}tr.hl{outline:2px solid var(--warn)}
code{overflow-wrap:anywhere}a{color:var(--text)}
@media (max-width:900px){.layout{grid-template-columns:1fr}.fpanel{position:static}}
@media (max-width:767px){body{padding:12px 12px 88px}.rail{top:auto;left:8px;right:8px;bottom:8px;width:auto;height:60px;flex-direction:row;justify-content:space-around;border-radius:30px;z-index:5}}
@media (prefers-reduced-motion:reduce){html{scroll-behavior:auto}*{transition:none!important;animation:none!important}}
`;

const PAGE_JS = `
const rows = JSON.parse(document.getElementById('rows').textContent);
const S = {by: 'position', adv: false, est: false, from: '', to: '', size: '', stake: ''};
const LABEL = {position: 'Position', session: 'Session', date: 'Date'};
const $ = (id) => document.getElementById(id);
function paint() {
  const sel = filterRows(rows, S), res = groupRows(sel, S.by, {estimated: S.est});
  $('overview').innerHTML = overviewHtml(sel, res, S.est);
  $('grouped').innerHTML = tableHtml(res, S.by, S.adv, LABEL[S.by]);
  $('chart').innerHTML = chartSvg(cumulative(sel, {estimated: S.est}), res.total.unit === 'BB' ? 'BB' : res.total.unit === 'mixed' ? 'mixed units' : 'chips');
  document.querySelectorAll('[data-by]').forEach((b) => b.setAttribute('aria-pressed', b.dataset.by === S.by));
  document.querySelectorAll('[data-adv]').forEach((b) => b.setAttribute('aria-pressed', (b.dataset.adv === '1') === S.adv));
  const svg = $('chart').querySelector('svg');
  if (svg) svg.onpointermove = (e) => {
    const pts = svg.dataset.pts.split(','), box = svg.getBoundingClientRect();
    const i = Math.max(0, Math.min(pts.length - 1, Math.round(((e.clientX - box.left) / box.width * 640 - 44) / 584 * (pts.length - 1))));
    $('readout').textContent = 'Hand ' + (i + 1) + ' with a result: cumulative ' + (pts[i] > 0 ? '+' : '') + pts[i];
  };
}
document.querySelectorAll('[data-by]').forEach((b) => b.onclick = () => { S.by = b.dataset.by; paint(); });
document.querySelectorAll('[data-adv]').forEach((b) => b.onclick = () => { S.adv = b.dataset.adv === '1'; paint(); });
for (const k of ['from', 'to', 'size', 'stake']) $('f-' + k).onchange = (e) => { S[k] = e.target.value; paint(); };
$('f-est').onchange = (e) => { S.est = e.target.checked; paint(); };
$('f-clear').onclick = () => { Object.assign(S, {from: '', to: '', size: '', stake: '', est: false}); document.querySelectorAll('.fpanel input,.fpanel select').forEach((x) => { x.checked = false; x.value = ''; }); paint(); };
if (innerWidth < 768) $('fpanel').open = false;
`;

function htmlReport(review, file) {
  const s = review.summary, u = esc(s.unit);
  const slim = review.hands.map(slimRow);
  const sizes = [...new Set(slim.map((r) => r.players).filter(Boolean))].sort((a, b) => a - b);
  const stakes = [...new Set(slim.map((r) => r.bb).filter(Boolean))].sort((a, b) => a - b);
  const res = groupRows(slim, 'position', {});
  const handRef = (r) => `<a href="#" data-goto="${r.n}">#${r.n}</a> ${cardsHtml(pairs(r.hole))}`;
  const json = JSON.stringify(slim).replace(/</g, '\\u003c');
  const fns = [filterRows, groupRows, cumulative, tableHtml, overviewHtml, chartSvg].map(String).join('\n');
  return `<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Session review ${esc(date(s.start))}</title>
<style>${CSS}</style></head><body>
<nav class="rail" aria-label="Report sections">${[['overview', 'Overview'], ['positions', 'Positions'], ['opponents', 'Opponents'], ['hands', 'Hands']].map(rail).join('')}</nav>
<main>
<h1>Session review</h1>
<div class="muted">${esc(date(s.start))} to ${esc(time(s.end))} · ${esc(file)}</div>
${review.reminders?.length ? '<h2>Verification reminders</h2>' + listItems(review.reminders, p => (p.fresh ? '<strong>New</strong> ' : '') + esc(p.id) + ' · ' + p.reason + ' · ' + p.hands + ' completed hands') : ''}
<div class="layout">
<details class="card fpanel" id="fpanel" open><summary>Filters</summary>
  <label>Player<select disabled aria-label="Player"><option>Hero</option></select></label>
  <label>From<input type="date" id="f-from"></label><label>To<input type="date" id="f-to"></label>
  <label>Table size<select id="f-size"><option value="">All</option>${sizes.map((n) => `<option value="${n}">${n} players</option>`).join('')}</select></label>
  <label>Stake (big blind)<select id="f-stake" ${stakes.length ? '' : 'disabled title="not recorded in this log"'}><option value="">${stakes.length ? 'All' : 'not recorded'}</option>${stakes.map((n) => `<option value="${n}">${n} chips</option>`).join('')}</select></label>
  <label class="check"><input type="checkbox" id="f-est"> Include estimated results</label>
  <button type="button" id="f-clear">Clear filters</button>
</details>
<div>
<section class="card" id="overview-card" aria-labelledby="t-ov"><h2 id="t-ov">Overview</h2><div id="overview">${overviewHtml(slim, res, false)}</div>
${s.incomplete ? `<p class="warn">${s.incomplete} hand(s) have board cards that were never read; they show as ?? and are marked incomplete.</p>` : ''}
<p class="muted">Walks excluded from VPIP and PFR. A figure that cannot be told from the log shows unknown, never 0. Results marked * are estimated from the last stack seen.</p></section>
<section class="card" aria-labelledby="t-ch"><h2 id="t-ch">Cumulative profit vs hands</h2>
<p id="readout" class="muted" aria-live="polite">Hover or move across the chart to read a hand.</p>
<div id="chart">${chartSvg(cumulative(slim), s.unit === 'BB' ? 'BB' : 'chips')}</div>
<details><summary>Values as a table</summary><div class="scroll"><table><tr><th>Hand with a result</th><th>Cumulative</th></tr>${cumulative(slim).map((q) => `<tr><td>${q.n}</td><td>${signed(q.cum)}</td></tr>`).join('')}</table></div></details></section>
<section class="card" id="positions" aria-labelledby="t-gr"><h2 id="t-gr">Results</h2>
<div class="seg" role="group" aria-label="Group by"><button type="button" data-by="position" aria-pressed="true">By Position</button><button type="button" data-by="session" aria-pressed="false">By Session</button><button type="button" data-by="date" aria-pressed="false">By Date</button><button type="button" disabled title="needs a table id, which the log does not record">By Table</button></div>
<div class="seg" role="group" aria-label="Columns"><button type="button" data-adv="0" aria-pressed="true">Basic</button><button type="button" data-adv="1" aria-pressed="false">Advanced</button></div>
<div class="scroll" id="grouped">${tableHtml(res, 'position', false, 'Position')}</div>
<p class="muted">MP = HJ and LJ, EP = UTG and earlier. Rows are tinted only from 20 hands with a result. All-in-adjusted results and opponent win rates are not recorded.</p></section>
</div></div>
<h2>Biggest losses</h2>${listItems(s.biggestLosses, (r) => `${handRef(r)} <span class="loss">${signed(r.net)}</span>`)}
<h2>Biggest wins</h2>${listItems(s.biggestWins, (r) => `${handRef(r)} <span class="win">${signed(r.net)}</span>`)}
<h2>Lost at showdown</h2>${listItems(s.showdownLosses, (r) => `${handRef(r)} lost to ${r.shown.map((o) => cardsHtml(pairs(o.cards))).join(' / ')} on ${cardsHtml(r.board)} <span class="loss">${signed(r.net)}</span>`)}
<h2>Played differently from the advice</h2>${listItems(s.differs, (r) => `${handRef(r)} ${r.streets.filter((x) => x.differs).map((x) => `${esc(x.street)}: you ${esc(x.did.toLowerCase())}, advice ${esc(x.headline || x.advised)}`).join('; ')} <span class="${r.net > 0 ? 'win' : r.net < 0 ? 'loss' : 'muted'}">${signed(r.net)}</span>`)}
<div id="opponents">${opponentSection(review)}</div>
<h2 id="hands">All hands</h2>
<div class="filters"><button class="on" data-f="">All</button><button data-f="lost">Lost</button><button data-f="differs">Differs from advice</button><button data-f="showdown">Showdown</button><button data-f="incomplete">Incomplete</button></div>
<div class="scroll"><table id="hands-table"><tr><th>#</th><th>Pos</th><th>Hand</th><th>Board</th><th>Net ${u}</th><th>Streets</th></tr>
${review.hands.map(handRow).join('\n')}
</table></div>
<p class="muted">What you did is worked out from the chips seen in front of you, so a quick call can be missed (shown as "not seen"). Result method: exact = stack read after the payout settled; stack-delta = next hand's starting stack; action-based = folded, minus the chips put in; * estimated = last stack seen. Advice is what the overlay showed on your turn.</p>
</main>
<script type="application/json" id="rows">${json}</script>
<script>
${fns}
${PAGE_JS}
document.querySelectorAll('form[data-base]').forEach(form => form.onsubmit = e => {
  e.preventDefault();
  const data = new FormData(form);
  let command = form.dataset.base + ' --scope ' + data.get('scope') + ' --verify-every ' + Number(data.get('interval'));
  const op = data.get('operation');
  if (op === 'clear') command += ' --snapshot-clear ' + form.dataset.id;
  if (op === 'set') {
    const fields = ['hands','vpip','pfr','won'].filter(k => data.get(k));
    command = fields.length ? command + ' --snapshot ' + form.dataset.id + ' ' + fields.map(k => k + '=' + data.get(k)).join(' ') : 'Enter at least one stat.';
  }
  const output = form.querySelector('textarea');
  output.value = command;
  output.select();
});
document.querySelectorAll('.filters button').forEach((b) => b.onclick = () => {
  document.querySelectorAll('.filters button').forEach((x) => x.classList.toggle('on', x === b));
  document.querySelectorAll('#hands-table tr[data-tags]').forEach((tr) => { tr.style.display = !b.dataset.f || tr.dataset.tags.split(' ').includes(b.dataset.f) ? '' : 'none'; });
});
document.querySelectorAll('[data-goto]').forEach((a) => a.onclick = (e) => {
  e.preventDefault();
  const tr = document.querySelectorAll('#hands-table tr[data-tags]')[a.dataset.goto - 1];
  if (!tr) return;
  document.querySelectorAll('tr.hl').forEach((x) => x.classList.remove('hl'));
  tr.style.display = ''; tr.classList.add('hl'); tr.scrollIntoView({block: 'center'});
});
</script>
</body></html>
`;
}

module.exports = {textSummary, htmlReport, tableHtml};
