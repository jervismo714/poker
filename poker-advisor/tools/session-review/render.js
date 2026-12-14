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

function exclusions(s) {
  return `Excluded from totals and rankings: ${s.estimated} estimated, ${s.needsCheck} need checking, ${s.hands - s.counted - s.estimated - s.needsCheck} unavailable.`;
}

function textSummary(review, file) {
  const s = review.summary, u = s.unit;
  const lines = [
    `Session review: ${file}`,
    `${s.hands} hands (${s.counted} counted), ${date(s.start)} to ${time(s.end)}`,
    exclusions(s),
    u === 'mixed' ? 'Net: unavailable (mixed units). Wins and losses are not ranked across units.' :
      s.net === null ? 'Net: unavailable (no counted results)' : `Net: ${signed(s.net)} ${u}${s.bb100 !== null ? `   (${signed(s.bb100)} bb/100)` : ''}   won ${s.won}, lost ${s.lost}`,
    `VPIP ${s.vpipPct ?? 'n/a'}%   PFR ${s.pfrPct ?? 'n/a'}%`,
  ];
  lines.push(`Hero walks excluded: ${s.walks}, unknown: ${s.unknown}`);
  if (!review.opponents.length) lines.push('Opponent actions not recorded in this log.');
  for (const g of review.opponents) {
    const stats = Object.entries(g.stats).map(([m, v]) => `${m} ${v.n}/${v.opp} (+${v.unknown} unknown)`);
    lines.push(`${g.id || 'Unattributed'} · ${g.hands} hands, walks excluded: ${g.walks} · ${stats.join(' · ')} · won: not recorded`);
  }
  if (s.biggestLosses.length) lines.push(`Biggest losses: ${s.biggestLosses.map((r) => `#${r.n} ${plain(pairs(r.hole))} ${signed(r.net)} ${r.unit}`).join(', ')}`);
  if (s.showdownLosses.length) lines.push(`Lost at showdown: ${s.showdownLosses.map((r) => `#${r.n} ${plain(pairs(r.hole))} vs ${r.shown.map((o) => plain(pairs(o.cards))).join(' / ')}`).join(', ')}`);
  if (s.differs.length) lines.push(`Played differently from the advice: ${s.differs.length} hand(s)`);
  const stale = review.hands.filter((r) => r.streets.some((x) => x.stale)).length;
  if (stale) lines.push(`${stale} hand(s) have advice that was not updated for the bet you faced; it is not compared`);
  const inferred = review.hands.filter((r) => r.streets.some((x) => x.inferred)).length;
  if (inferred) lines.push(`${inferred} hand(s) have a call read from the chips that went in, not from chips seen in front of you`);
  if (s.incomplete) lines.push(`${s.incomplete} hand(s) have board cards that were never read (shown as ??)`);
  if (review.skipped) lines.push(`${review.skipped} line(s) in the log could not be read and were skipped`);
  if (review.chart) {
    const who = `the ${review.chart.players}-max bot${review.chart.label ? ' ' + review.chart.label : ''}`;
    const list = s.botDiffers.map((r) => `#${r.n} ${plain(pairs(r.hole))} ${r.bot.spot}: you ${r.bot.did}, bot ${r.bot.advice}`);
    lines.push(`Preflop next to ${who}: ${s.botChecked} spot(s) compared, ${s.botDiffers.length} played differently${list.length ? ': ' + list.join('; ') : ''}`);
  }
  if (review.joined) lines.push(`${review.joined} part(s) of hands the recorder split in two were joined to their hand`);
  return lines.join('\n');
}

function resultHtml(r) {
  if (r.net === null) return `<span class="${r.check ? 'warn' : 'muted'}" title="${esc(r.netWhy)}">${r.check ? 'needs check' : 'n/a'}</span>`;
  return `<span class="${r.net > 0 ? 'win' : r.net < 0 ? 'loss' : ''}">${signed(r.net)} ${esc(r.unit)}</span>${r.estimated ? '<span class="muted">* estimated</span>' : ''}`;
}

function handRow(r) {
  const tags = [r.incomplete && 'incomplete', r.differs && 'differs', r.net !== null && r.net < 0 && 'lost', r.showdown && 'showdown'].filter(Boolean);
  const lines = r.streets.map((s) => `<div class="${s.differs ? 'diff' : ''}">${esc(s.street)}: you ${esc(s.did ? s.did.toLowerCase() : 'not seen')}${s.inferred ? ' <span class="muted">(from the chips that went in)</span>' : ''}${s.advised ? `, advice ${esc(s.headline || s.advised)}` : ''}${s.stale ? ' <span class="muted">(advice not updated for the bet you faced, not compared)</span>' : ''}</div>`).join('');
  const bot = r.bot ? `<div class="${r.bot.differs ? 'diff' : ''}">bot (${esc(r.bot.spot)}): ${esc(r.bot.advice)}${r.bot.learned ? '' : ' <span class="muted">(base, not trained)</span>'}</div>` : '';
  const shown = r.shown.map((o) => `<div>Player ${esc(o.seat)} showed ${cardsHtml(pairs(o.cards))}</div>`).join('');
  const netCell = resultHtml(r) + (r.method && !r.estimated && !r.check ? `<div class="muted m">${esc(r.method)}</div>` : '');
  return `<tr data-tags="${tags.join(' ')}">
  <td>${r.n}${r.opponents?.length ? `<details><summary>Keys</summary>${esc(r.uid)}${r.opponents.map(p => '<div>' + esc(p.k) + ' ' + esc(p.id || '?') + '</div>').join('')}</details>` : ''}<div class="muted">${time(r.t0)}</div></td>
  <td>${esc(r.position || '?')}${r.position && !r.positionSure ? '<span class="muted" title="dealer button not seen">?</span>' : ''}</td>
  <td>${cardsHtml(pairs(r.hole))}</td>
  <td>${r.boardSeen ? cardsHtml(r.board) : '<span class="muted">no flop</span>'}${r.incomplete ? `<div class="warn">card ${r.missing.join(', ')} not read</div>` : ''}</td>
  <td>${netCell}</td>
  <td>${lines}${bot}${shown}${r.folded ? `<div class="muted">folded on the ${esc(r.folded)}</div>` : ''}</td>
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

/** Manual snapshot, verification note and correct/clear controls for one player (the page shows it in the detail panel). */
function manualHtml(review, g) {
  const m = g.manual, manual = v => v == null ? '—' : esc(v) + '%';
  const rows = [['VPIP', 'vpip'], ['PFR', 'pfr'], ['3-bet', 'threeBet'], ['C-bet', 'cbet'], ['AF', 'af']].map(([label, key]) =>
    `<tr><th scope="row" class="l">${label}</th><td>${manual(m?.[key + 'Pct'])}</td></tr>`).join('');
  return `<section class="manual"><h4>Manual snapshot · ${esc(review.scope || 'session')} ${m ? esc(date(m.at)) : ''}</h4>
  <p class="muted">Entered by hand from the table's profile; never combined with the observed counts.</p>
  <table class="kvt"><tr><th scope="row" class="l">Hands</th><td>${esc(m?.hands ?? '—')}</td></tr>${rows}<tr><th scope="row" class="l">Won %</th><td>${manual(m?.wonPct)} <span class="muted">(observed: not recorded)</span></td></tr></table>
  ${m ? `<p>Verified at hand ${esc(m.asOf.uid)} / ${esc(date(m.asOf.t0))}; ${g.since} distinct completed hands observed since.</p>` : ''}
  ${g.id ? controls(review, g) : ''}</section>`;
}

function opponentView(review, rows) {
  if (!rows.length) return '<p class="muted">Opponent actions not recorded in this log.</p>';
  const meta = {};
  review.opponents.forEach((g, i) => {
    if (!g.id) return;   // unattributed observations have no manual snapshot or controls
    const due = review.reminders?.find(p => p.id === g.id);
    meta[g.id] = {tpl: i, manual: Boolean(g.manual), verify: due ? due.reason + ' · ' + due.hands + ' completed hands' : null};
  });
  const slim = rows.map(slimOpp), sort = {key: 'hands', dir: -1};
  return `<p class="muted">Select a player for shown hands, lines and the manual controls. Observed percentages need 20 known opportunities; unknown means not recorded, never 0. Cards shown at showdown are only the hands that got there; they are not this player's range.</p>
  <div class="scroll" id="otable">${oppTableHtml(sortOpp(aggregateOpp(slim), 'hands', -1), sort, meta)}</div>
  <section class="card detail" id="opp-detail" aria-live="polite" hidden></section>
  <script type="application/json" id="orows">${JSON.stringify(slim).replace(/</g, '\\u003c')}</script>
  <script type="application/json" id="ometa">${JSON.stringify(meta).replace(/</g, '\\u003c')}</script>
  ${review.opponents.map((g, i) => g.id ? `<template id="opp-tpl-${i}">${manualHtml(review, g)}</template>` : '').join('')}`;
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
  const money = (v, g, why) => (v === null ? unk(g.unit === 'mixed' ? 'mixed units' : why) : sg(v) + mark(g));
  const cols = [
    ['Hands', (g) => g.hands], ['Hands won', (g) => (g.counted ? g.won + ' of ' + g.counted : unk('no hand with a result'))],
    ['Profit (chips)', (g) => money(g.profitChips, g, g.counted ? 'chips need the "1 BB =" setting' : 'no hand with a result')],
    ['Profit (BB)', (g) => money(g.profitBB, g, g.counted ? 'big blinds need the "1 BB =" setting' : 'no hand with a result')],
    ['bb/100', (g) => (g.bb100 === null ? unk('needs big blinds and a hand with a result') : sg(g.bb100) + mark(g))],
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
    ['Unavailable results', t.hands - t.counted - t.needsCheck - (estimated ? 0 : t.estimated)],
    ['Estimated results', t.estimated + (estimated ? ' (included)' : ' (left out)')],
    ['Needs check', t.needsCheck ? '<span class="warn" title="uncertain stack or inconsistent result: left out, see the hand list">' + t.needsCheck + ' hand(s)</span>' : 0],
  ];
  return '<dl class="kv">' + list.map(([k, v]) => '<div><dt>' + k + '</dt><dd>' + v + '</dd></div>').join('') + '</dl>';
}

function chartSvg(points, unit) {
  if (unit === 'mixed') return '<p class="warn">These results use different units (big blinds and chips). To see cumulative profit, filter to hands that use one unit.</p>';
  unit = unit === 'BB' ? 'BB' : 'chips';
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

function chartHtml(rows, unit, estimated = false) {
  const points = unit === 'mixed' ? [] : cumulative(rows, {estimated});
  const plot = chartSvg(points, unit);
  if (!points.length) return plot;
  return `<p id="readout" class="muted" aria-live="polite">Hover or move across the chart to read a hand.</p>
    ${plot}
    <details><summary>Values as a table</summary><div class="scroll"><table><tr><th>Hand with a result</th><th>Cumulative</th></tr>${points.map((q) => `<tr><td>${q.n}</td><td>${(q.cum > 0 ? '+' : '') + q.cum}</td></tr>`).join('')}</table></div></details>`;
}

// Opponent view helpers: also written into the page, so they only use each other.
const slimOpp = (r) => ({id: r.id || '', uid: r.uid, t0: r.t0, players: r.players || null, bb: r.bb || null, pos: r.pos, line: r.line, cls: r.cls, shown: r.shown,
  fixed: (r.revision || 0) > 0, v: ['vpip', 'pfr', 'threeBet', 'cbet', 'af'].map((m) => [r.stats[m].n, r.stats[m].opp, r.stats[m].unknown])});

/** One entry per player from the (filtered) rows; stats are sums, a percentage only from 20 known opportunities. */
function aggregateOpp(rows) {
  const names = ['vpip', 'pfr', 'threeBet', 'cbet', 'af'], map = new Map();
  for (const r of rows) {
    if (!map.has(r.id)) map.set(r.id, {id: r.id, hands: 0, walks: 0, showdowns: 0, fixed: 0, stats: {}, classes: {}, lines: {}, recent: []});
    const g = map.get(r.id);
    g.hands++; if (r.line === 'walk') g.walks++; if (r.fixed) g.fixed++;
    names.forEach((m, i) => {
      const s = g.stats[m] || (g.stats[m] = {n: 0, opp: 0, unknown: 0});
      s.n += r.v[i][0]; s.opp += r.v[i][1]; s.unknown += r.v[i][2];
    });
    const key = (r.pos || '?') + ' ' + r.line;
    const l = g.lines[key] || (g.lines[key] = {hands: 0, shown: 0});
    l.hands++;
    if (r.cls) { g.showdowns++; l.shown++; (g.classes[r.cls] || (g.classes[r.cls] = [])).push(r.shown); }
    g.recent.push({t0: r.t0, pos: r.pos, line: r.line, cls: r.cls, shown: r.shown});
  }
  for (const g of map.values()) {
    for (const m of names) g.stats[m].pct = g.stats[m].opp >= 20 && m !== 'af' ? Math.round((100 * g.stats[m].n) / g.stats[m].opp) : null;
    g.recent.sort((a, b) => b.t0 - a.t0);
    g.sample = g.hands >= 100 ? 'large' : g.hands >= 20 ? 'medium' : 'small';
  }
  return [...map.values()];
}

/**
 * Sort key: a number (or text for the player), null when unknown. Unknown always sorts last, in both directions: that includes
 * the Unattributed bucket, which is not a player. Fold to 3-bet (never recorded), Manual and Verify (status markers) have no sort.
 */
function sortOpp(list, key, dir) {
  const val = (g) => (key === 'id' ? g.id || null : key === 'hands' || key === 'showdowns' ? g[key] : key === 'sample' ? ['small', 'medium', 'large'].indexOf(g.sample)
    : g.stats[key] && g.stats[key].opp ? g.stats[key].n / g.stats[key].opp : null);
  return [...list].sort((a, b) => {
    const x = val(a), y = val(b);
    if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1;
    return (x < y ? -1 : x > y ? 1 : 0) * dir || (a.id < b.id ? -1 : 1);
  });
}

function oppTableHtml(list, sort, meta) {
  const E = (x) => String(x == null ? '' : x).replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const short = (id) => (!id ? 'Unattributed' : id.length > 20 ? id.slice(0, 9) + '…' + id.slice(-6) : id);
  const stat = (g, m) => {
    const s = g.stats[m];
    if (!s.opp) return '<span class="muted" title="' + (s.unknown ? s.unknown + ' hand(s) could not be told' : 'no opportunities seen') + '">unknown</span>';
    const thin = s.pct === null;
    return '<span class="' + (thin ? 'thin' : '') + '" title="' + s.n + ' of ' + s.opp + ' opportunities' + (s.unknown ? ', ' + s.unknown + ' unknown' : '') + (thin ? '; fewer than 20, so no percentage' : '') + '">' +
      (thin ? s.n + '/' + s.opp : s.pct + '%') + '</span><div class="muted sub">' + s.n + '/' + s.opp + (s.unknown ? ' +' + s.unknown + '?' : '') + '</div>';
  };
  const heads = [['id', 'Player', 1], ['hands', 'Hands seen'], ['vpip', 'VPIP'], ['pfr', 'PFR'], ['threeBet', '3-bet'], ['cbet', 'C-bet'], [null, 'Fold to 3-bet'], ['showdowns', 'Showdowns'], [null, 'Manual'], [null, 'Verify'], ['sample', 'Sample']];
  const th = ([k, label, left]) => k ? '<th scope="col" aria-sort="' + (sort.key === k ? (sort.dir > 0 ? 'ascending' : 'descending') : 'none') + '"' + (left ? ' class="l"' : '') + '><button type="button" class="sortb" data-sort="' + k + '">' + label + (sort.key === k ? (sort.dir > 0 ? ' ▲' : ' ▼') : '') + '</button></th>' : '<th scope="col">' + label + '</th>';
  const row = (g) => {
    const m = (meta && meta[g.id]) || {};
    const manual = [g.fixed ? g.fixed + ' fixed' : '', m.manual ? 'snapshot' : ''].filter(Boolean).join(' · ');
    return '<tr class="orow" tabindex="0" data-opp="' + E(g.id) + '"><th scope="row" class="l"><span class="pid" title="' + E(g.id || 'Unattributed') + '">' + E(short(g.id)) + '</span></th><td>' + g.hands + (g.walks ? '<div class="muted sub">' + g.walks + ' walks</div>' : '') + '</td>' +
      ['vpip', 'pfr', 'threeBet', 'cbet'].map((k) => '<td>' + stat(g, k) + '</td>').join('') +
      '<td><span class="muted" title="not recorded by the logger">unknown</span></td><td>' + g.showdowns + '</td>' +
      '<td>' + (manual ? '<span class="tag" title="hands with a manual correction, or a manual snapshot, exist for this player">' + E(manual) + '</span>' : '<span class="muted">–</span>') + '</td>' +
      '<td>' + (m.verify ? '<span class="tag warnb" title="' + E(m.verify) + '">verify</span>' : '<span class="muted">–</span>') + '</td>' +
      '<td><span class="badge ' + g.sample + '" title="' + g.hands + ' hands seen">' + g.sample + '</span></td></tr>';
  };
  return '<table class="grid otable"><thead><tr>' + heads.map(th).join('') + '</tr></thead><tbody>' + list.map(row).join('') + '</tbody></table>';
}

function oppDetailHtml(g, meta) {
  const E = (x) => String(x == null ? '' : x).replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const pairs = (c) => String(c).match(/../g) || [];
  const stat = (m, label) => {
    const s = g.stats[m];
    return '<tr><th scope="row" class="l">' + label + '</th><td>' + (s.opp ? s.n + '/' + s.opp + (s.pct === null ? '' : ' · ' + s.pct + '%') : '<span class="muted">unknown</span>') + (s.unknown ? ' <span class="muted">(+' + s.unknown + ' unknown)</span>' : '') + '</td></tr>';
  };
  const classes = Object.entries(g.classes).sort((a, b) => b[1].length - a[1].length || (a[0] < b[0] ? -1 : 1));
  const lines = Object.entries(g.lines).sort((a, b) => b[1].hands - a[1].hands || (a[0] < b[0] ? -1 : 1));
  const when = (t) => (t ? new Date(t).toLocaleString([], {month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'}) : '');
  return '<div class="dhead"><h3>' + E(g.id || 'Unattributed (session totals)') + '</h3><span class="badge ' + g.sample + '">' + g.sample + ' sample · ' + g.hands + ' hands</span>' +
    '<button type="button" class="closeb" data-close="1" aria-label="Close player details">Close</button></div>' +
    '<div class="dgrid"><section><h4>Observed stats</h4><table class="kvt">' + stat('vpip', 'VPIP') + stat('pfr', 'PFR') + stat('threeBet', '3-bet') + stat('cbet', 'C-bet') + stat('af', 'AF (bets+raises / calls)') +
    '<tr><th scope="row" class="l">Fold to 3-bet</th><td><span class="muted">unknown (not recorded)</span></td></tr><tr><th scope="row" class="l">Walks excluded</th><td>' + g.walks + '</td></tr></table>' +
    '<p class="muted">Percentages need 20 known opportunities. Cards shown are only the hands that reached showdown, not this player\'s range.</p></section>' +
    '<section><h4>Shown hands by type</h4>' + (classes.length ? '<ul class="plain">' + classes.map(([c, list]) => '<li><b>' + E(c) + '</b> ×' + list.length + ' <span class="muted">' + list.map((x) => pairs(x).map(E).join(' ')).join(' · ') + '</span></li>').join('') + '</ul>' : '<p class="muted">No showdown hands for this player in the current selection.</p>') + '</section>' +
    '<section><h4>Lines</h4><div class="capped"><table class="kvt"><tr><th class="l">Position · line</th><th>Hands</th><th>Shown</th></tr>' + lines.map(([k, l]) => '<tr><td class="l">' + E(k) + '</td><td>' + l.hands + '</td><td>' + l.shown + '</td></tr>').join('') + '</table></div></section>' +
    '<section><h4>Recent hands</h4><ul class="plain capped">' + g.recent.slice(0, 15).map((r) => '<li><span class="muted">' + E(when(r.t0)) + '</span> ' + E(r.pos || '?') + ' · ' + E(r.line) + (r.cls ? ' · showed ' + E(r.cls) : '') + '</li>').join('') + '</ul></section></div>';
}

const ICONS = {
  overview: '<rect x="3" y="3" width="7" height="9"/><rect x="14" y="3" width="7" height="5"/><rect x="14" y="12" width="7" height="9"/><rect x="3" y="16" width="7" height="5"/>',
  positions: '<path d="M3 3v18h18"/><path d="M7 16v-5M12 16V7M17 16v-3"/>',
  opponents: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
  hands: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
};
const rail = ([id, label], i) => `<button type="button" data-view="${id}" aria-label="${label}" title="${label}"${i ? '' : ' class="on" aria-current="page"'}><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[id]}</svg><span>${label}</span></button>`;

const THEME_HEAD = `<script>try{var t=localStorage.getItem("theme");document.documentElement.dataset.theme=t==="light"||t==="dark"?t:"system"}catch(e){document.documentElement.dataset.theme="system"}</script>`;
const THEME_BTN = `<button type="button" class="theme" id="themeBtn" aria-pressed="mixed" aria-label="Theme: system" data-t="system"><svg class="i-system" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/></svg><svg class="i-light" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg><svg class="i-dark" viewBox="0 0 24 24" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg></button>`;
const THEME_JS = `<script>(function(){var K="theme",O=["system","light","dark"],N={theme:"Theme",next:"click for",system:"System",light:"Light",dark:"Dark"},b=document.getElementById("themeBtn");function cur(){try{var t=localStorage.getItem(K);return O.indexOf(t)<0?"system":t}catch(e){return "system"}}function show(t){document.documentElement.dataset.theme=t;b.dataset.t=t;b.setAttribute("aria-pressed",t==="dark"?"true":t==="light"?"false":"mixed");b.setAttribute("aria-label",N.theme+": "+N[t]);b.title=b.getAttribute("aria-label")+" ("+N.next+" "+N[O[(O.indexOf(t)+1)%3]]+")"}b.addEventListener("click",function(){var t=O[(O.indexOf(cur())+1)%3];try{localStorage.setItem(K,t)}catch(e){}show(t)});show(cur())})()</script>`;

const CSS = `
:root{color-scheme:dark;--bg:#070708;--card:#0f0f12;--line:#26262c;--text:#f5f5f7;--dim:#9a9aa6;--good:#5be3a0;--bad:#ff8a8a;--warn:#fbbf24;--field:#0a0a0c;--sheet:#15151a;--win:var(--good);--loss:var(--bad);--muted:var(--dim)}
.theme svg{display:none;fill:none;stroke:currentColor;stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round;width:22px;height:22px}.theme[data-t=system] .i-system,.theme[data-t=light] .i-light,.theme[data-t=dark] .i-dark{display:block}
.rail .theme{border:0;background:none;padding:0;cursor:pointer;display:grid;place-items:center;width:44px;height:44px;border-radius:14px;color:var(--dim);margin-top:auto}.rail .theme:hover{background:var(--sheet);color:var(--text)}
:root[data-theme=light]{--bg:#f4f5f8;--card:#fff;--line:#d9dee8;--text:#0f172a;--dim:#55607a;--good:#15803d;--bad:#b91c1c;--warn:#a16207;--field:#f1f3f7;--sheet:#f7f8fb;color-scheme:light}
@media (prefers-color-scheme:light){:root[data-theme=system]{--bg:#f4f5f8;--card:#fff;--line:#d9dee8;--text:#0f172a;--dim:#55607a;--good:#15803d;--bad:#b91c1c;--warn:#a16207;--field:#f1f3f7;--sheet:#f7f8fb;color-scheme:light}}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.5 'Fira Sans',system-ui,sans-serif;padding:16px 16px 16px 92px}
h1{font-size:20px;margin:0 0 2px}h2{font-size:15px;margin:0 0 12px}h3{overflow-wrap:anywhere}
.num,td,.kv dd,svg text{font-family:'Fira Code',ui-monospace,monospace;font-variant-numeric:tabular-nums}
.rail{position:fixed;left:12px;top:12px;bottom:12px;width:64px;background:var(--card);border:1px solid var(--line);border-radius:32px;display:flex;flex-direction:column;align-items:center;gap:6px;padding:10px 0}
.rail button{width:44px;height:44px;display:grid;place-items:center;border:0;padding:0;border-radius:14px;background:transparent;color:var(--dim);min-height:44px}
.rail button:hover{background:var(--sheet);color:var(--text)}.rail button.on{background:var(--text);color:var(--bg)}.rail button span{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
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
.diff{color:var(--warn)}.filters button{margin-right:8px;min-width:44px;min-height:44px;border-radius:18px;padding:0 12px}.filters button.on{border-color:var(--text)}tr.hl{outline:2px solid var(--warn)}
code{overflow-wrap:anywhere}a{color:var(--text)}
body[data-view="overview"] [data-views]:not([data-views~="overview"]),body[data-view="positions"] [data-views]:not([data-views~="positions"]),body[data-view="opponents"] [data-views]:not([data-views~="opponents"]),body[data-view="hands"] [data-views]:not([data-views~="hands"]){display:none}
.l{text-align:left!important}.sub{font-size:11px;line-height:1.2}.thin{color:var(--dim)}.sortb{all:unset;cursor:pointer;color:inherit;padding:10px 0;min-height:24px;box-sizing:border-box}.sortb:focus-visible{outline:2px solid var(--warn);outline-offset:2px}
.orow{cursor:pointer}.orow:hover,.orow.sel{background:var(--sheet)}.orow th .pid{font-family:'Fira Code',ui-monospace,monospace}
.otable{font-size:13px}.otable td,.otable th{padding:8px 5px;vertical-align:middle}.otable .tag{padding:1px 6px;font-size:11px}.tag{display:inline-block;border:1px solid var(--line);border-radius:999px;padding:1px 8px;font-size:12px;white-space:nowrap}.tag.warnb{border-color:var(--warn);color:var(--warn)}
.badge{display:inline-block;border:1px solid var(--line);border-radius:999px;padding:1px 10px;font-size:12px;font-family:'Fira Sans',system-ui,sans-serif}.badge.small{border-color:var(--warn);color:var(--warn)}.badge.large{border-color:var(--good);color:var(--good)}
.detail{margin-top:16px;background:var(--sheet)}.dhead{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin-bottom:12px}.dhead h3{margin:0;font-size:16px}.closeb{margin-left:auto}
.dgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:16px 24px}h4{margin:0 0 8px;font-size:13px;color:var(--dim);font-weight:600}
.capped{max-height:320px;overflow:auto}.kvt{width:100%}.kvt td,.kvt th{padding:6px 8px;font-weight:400}ul.plain{list-style:none;margin:0;padding:0}ul.plain li{padding:4px 0;border-bottom:1px solid var(--line)}
@media (max-width:900px){.layout{grid-template-columns:1fr}.fpanel{position:static}}
@media (max-width:767px){body{padding:12px 12px 88px}.rail .theme{margin-top:0}.rail{top:auto;left:8px;right:8px;bottom:8px;width:auto;height:60px;flex-direction:row;justify-content:space-around;border-radius:30px;z-index:5}}
body[data-view="hands"] .layout{display:none}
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
  paintOpp();
  $('chart').innerHTML = chartHtml(sel, res.total.unit, S.est);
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
$('f-clear').onclick = () => { Object.assign(S, {from: '', to: '', size: '', stake: '', est: false}); document.querySelectorAll('.fpanel input,.fpanel select').forEach((x) => { if (x.disabled) return; x.checked = false; x.value = ''; }); paint(); };
const orows = $('orows') ? JSON.parse($('orows').textContent) : [], ometa = $('ometa') ? JSON.parse($('ometa').textContent) : {};
const O = {key: 'hands', dir: -1, open: null, list: []};
function paintOpp() {
  if (!$('otable')) return;
  O.list = aggregateOpp(filterRows(orows, S));
  $('otable').innerHTML = oppTableHtml(sortOpp(O.list, O.key, O.dir), O, ometa);
  const g = O.open === null ? null : O.list.find((x) => x.id === O.open);
  const box = $('opp-detail');
  if (!g) { box.hidden = true; box.innerHTML = ''; return; }
  box.hidden = false;
  box.innerHTML = oppDetailHtml(g, ometa);
  const tpl = ometa[g.id] && $('opp-tpl-' + ometa[g.id].tpl);
  if (tpl) box.appendChild(tpl.content.cloneNode(true));
  document.querySelectorAll('.orow').forEach((r) => r.classList.toggle('sel', r.dataset.opp === g.id));
}
function openOpp(id, scroll) { O.open = id; paintOpp(); if (scroll) $('opp-detail').scrollIntoView({block: 'nearest'}); }
if ($('otable')) {
  $('otable').onclick = (e) => {
    const b = e.target.closest('[data-sort]'), r = e.target.closest('.orow');
    if (b) { O.dir = O.key === b.dataset.sort ? -O.dir : (b.dataset.sort === 'id' ? 1 : -1); O.key = b.dataset.sort; paintOpp(); $('otable').querySelector('[data-sort="' + O.key + '"]').focus(); }
    else if (r) openOpp(r.dataset.opp, true);
  };
  $('otable').onkeydown = (e) => { const r = e.target.closest('.orow'); if (r && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); openOpp(r.dataset.opp, true); } };
  $('opp-detail').onclick = (e) => { if (e.target.closest('[data-close]')) { O.open = null; paintOpp(); } };
}
function view(v) {
  if (!['overview', 'positions', 'opponents', 'hands'].includes(v)) v = 'overview';
  document.body.dataset.view = v;
  document.querySelectorAll('.rail [data-view]').forEach((b) => { b.classList.toggle('on', b.dataset.view === v); if (b.dataset.view === v) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current'); });
}
document.querySelectorAll('.rail [data-view]').forEach((b) => b.onclick = () => { view(b.dataset.view); history.replaceState(null, '', '#' + b.dataset.view); scrollTo(0, 0); });
view(location.hash.slice(1));
if (innerWidth < 768) $('fpanel').open = false;
`;

function htmlReport(review, file) {
  const s = review.summary;
  const slim = review.hands.map(slimRow);
  const sizes = [...new Set(slim.map((r) => r.players).filter(Boolean))].sort((a, b) => a - b);
  const stakes = [...new Set(slim.map((r) => r.bb).filter(Boolean))].sort((a, b) => a - b);
  const res = groupRows(slim, 'position', {});
  const handRef = (r) => `<a href="#" data-goto="${r.n}">#${r.n}</a> ${cardsHtml(pairs(r.hole))}`;
  const json = JSON.stringify(slim).replace(/</g, '\\u003c');
  const fns = [filterRows, groupRows, cumulative, tableHtml, overviewHtml, chartSvg, chartHtml, aggregateOpp, sortOpp, oppTableHtml, oppDetailHtml].map(String).join('\n');
  return `<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Session review ${esc(date(s.start))}</title>
${THEME_HEAD}<style>${CSS}</style></head><body data-view="overview">
<nav class="rail" aria-label="Report sections">${[['overview', 'Overview'], ['positions', 'Positions'], ['opponents', 'Opponents'], ['hands', 'Hands']].map(rail).join('')}${THEME_BTN}</nav>
<main>
<h1>Session review</h1>
<div class="muted">${esc(date(s.start))} to ${esc(time(s.end))} · ${esc(file)}</div>
<div class="layout" data-views="overview positions opponents">
<details class="card fpanel" id="fpanel" open><summary>Filters</summary>
  <label>Player<select disabled aria-label="Player"><option>Hero</option></select></label>
  <label>From<input type="date" id="f-from"></label><label>To<input type="date" id="f-to"></label>
  <label>Table size<select id="f-size"><option value="">All</option>${sizes.map((n) => `<option value="${n}">${n} players</option>`).join('')}</select></label>
  <label>Stake (big blind)<select id="f-stake" ${stakes.length ? '' : 'disabled title="not recorded in this log"'}><option value="">${stakes.length ? 'All' : 'not recorded'}</option>${stakes.map((n) => `<option value="${n}">${n} chips</option>`).join('')}</select></label>
  <label class="check"><input type="checkbox" id="f-est"> Include estimated results</label>
  <button type="button" id="f-clear">Clear filters</button>
</details>
<div>
<section class="card" id="overview-card" data-views="overview" aria-labelledby="t-ov"><h2 id="t-ov">Overview</h2><div id="overview">${overviewHtml(slim, res, false)}</div>
${s.incomplete ? `<p class="warn">${s.incomplete} hand(s) have board cards that were never read; they show as ?? and are marked incomplete.</p>` : ''}
<p class="muted">Walks excluded from VPIP and PFR. A figure that cannot be told from the log shows unknown, never 0. Results marked * are estimated from the last stack seen.</p></section>
<section class="card" aria-labelledby="t-ch" data-views="overview"><h2 id="t-ch">Cumulative profit vs hands</h2>
<div id="chart">${chartHtml(slim, res.total.unit)}</div></section>
<section class="card" id="positions" aria-labelledby="t-gr" data-views="positions"><h2 id="t-gr">Results</h2>
<div class="seg" role="group" aria-label="Group by"><button type="button" data-by="position" aria-pressed="true">By Position</button><button type="button" data-by="session" aria-pressed="false">By Session</button><button type="button" data-by="date" aria-pressed="false">By Date</button><button type="button" disabled title="needs a table id, which the log does not record">By Table</button></div>
<div class="seg" role="group" aria-label="Columns"><button type="button" data-adv="0" aria-pressed="true">Basic</button><button type="button" data-adv="1" aria-pressed="false">Advanced</button></div>
<div class="scroll" id="grouped">${tableHtml(res, 'position', false, 'Position')}</div>
<p class="muted">MP = HJ and LJ, EP = UTG and earlier. Rows are tinted only from 20 hands with a result. All-in-adjusted results and opponent win rates are not recorded.</p></section>
<section class="card" id="opponents" aria-labelledby="t-op" data-views="opponents"><h2 id="t-op">Opponents, offline</h2>
${review.reminders?.length ? `<details><summary>Verification reminders (${review.reminders.length})</summary>` + listItems(review.reminders, p => (p.fresh ? '<strong>New</strong> ' : '') + esc(p.id) + ' · ' + p.reason + ' · ' + p.hands + ' completed hands') + '</details>' : ''}
${opponentView(review, review.opponentRows || [])}</section>
</div></div>
<div data-views="hands">
<p class="muted">Full session. ${exclusions(s)}</p>
${s.unit === 'mixed' ? '<p class="warn">Mixed units. Wins and losses are not ranked across units.</p>' :
  !s.counted ? '<p class="muted">No counted results to rank.</p>' : `
<h2>Biggest losses</h2>${listItems(s.biggestLosses, (r) => `${handRef(r)} ${resultHtml(r)}`)}
<h2>Biggest wins</h2>${listItems(s.biggestWins, (r) => `${handRef(r)} ${resultHtml(r)}`)}`}
<h2>Lost at showdown</h2>${listItems(s.showdownLosses, (r) => `${handRef(r)} lost to ${r.shown.map((o) => cardsHtml(pairs(o.cards))).join(' / ')} on ${cardsHtml(r.board)} ${resultHtml(r)}`)}
<h2>Played differently from the advice</h2>${listItems(s.differs, (r) => `${handRef(r)} ${r.streets.filter((x) => x.differs).map((x) => `${esc(x.street)}: you ${esc(x.did.toLowerCase())}, advice ${esc(x.headline || x.advised)}`).join('; ')} ${resultHtml(r)}`)}
${review.chart ? `<h2>Preflop next to the ${esc(review.chart.players)}-max bot${review.chart.label ? ' ' + esc(review.chart.label) : ''}</h2>
<p class="muted">${esc(s.botChecked)} spot(s) compared: first in, or facing one open with everyone in between folded. The bot was trained against scripted bots, so it shows what beat them, not sound play.</p>
${listItems(s.botDiffers, (r) => `${handRef(r)} ${esc(r.bot.spot)}: you ${esc(r.bot.did)}, bot ${esc(r.bot.advice)} ${resultHtml(r)}`)}` : ''}
<h2 id="hands">All hands</h2>
<div class="filters"><button class="on" data-f="">All</button><button data-f="lost">Lost</button><button data-f="differs">Differs from advice</button><button data-f="showdown">Showdown</button><button data-f="incomplete">Incomplete</button></div>
<div class="scroll"><table id="hands-table"><tr><th>#</th><th>Pos</th><th>Hand</th><th>Board</th><th>Net</th><th>Streets</th></tr>
${review.hands.map(handRow).join('\n')}
</table></div>
<p class="muted">What you did is worked out from the chips seen in front of you, so a quick call can be missed (shown as "not seen"). Result method: exact = stack read after the payout settled; stack-delta = next hand's starting stack; action-based = folded, minus the chips put in; * estimated = last stack seen. Advice is what the overlay showed on your turn.</p>
</div>
</main>
<script type="application/json" id="rows">${json}</script>
${THEME_JS}
<script>
${fns}
${PAGE_JS}
document.addEventListener('submit', e => {
  const form = e.target.closest('form[data-base]');
  if (!form) return;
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

module.exports = {textSummary, htmlReport, tableHtml, chartSvg, filterRows, aggregateOpp, sortOpp, oppTableHtml, oppDetailHtml};
