// Local overlay: a page at http://127.0.0.1:PORT that follows the helper through server-sent events.
// Bound to loopback only; settings changes are accepted only from that page.
const http = require('http');
const fs = require('fs');
const path = require('path');

const {parseLog, reviewHand, seatsOf, summarize, summarizeOpponents} = require('../../session-review/review.js');
const PAGE = fs.readFileSync(path.join(__dirname, '..', 'ui.html'));

// Reports only. Reuse Review's ordered hand reconstruction rather than the live model's
// seat heuristics. Neither the equity calculation nor the strategy reads these totals.
function report(source) {
  if (source === null) return {disabled: true};
  const {text, session, pending, writeFailed} = typeof source === 'string' ? {text: source} : source;
  const lines = text.split('\n').filter(line => {
    let h;
    try { h = JSON.parse(line); } catch { return true; } // counted as skipped by Review
    if (h?.kind === 'fix') return true;
    if (h?.complete === false || (session && h?.session !== session)) return false;
    return true;
  });
  const {hands: records, skipped} = parseLog(lines.join('\n'));
  const hands = [], rows = [];
  const unknown = {n: 0, opp: 0, unknown: 1};
  records.forEach((record, i) => {
    if (record.ghost) return;
    const hand = reviewHand(records, i, 'live');
    hands.push(hand);
    if (!hand.opponents.some(r => r.id && r.sid)) return;
    const seats = seatsOf(record);
    // An unexpected opening contribution may be an ante or dead blind.
    const uncertainPosts = seats.some(p => {
      const [amount, frame] = p.bets[0][0] || [];
      return !p.pos || (frame === 1 && amount > 0 && amount !== p.post);
    });
    const postingHigh = Math.max(1, ...seats.map(p => p.post));
    const open = seats.map(p => p.bets[0].find(([to]) => to > postingHigh)).filter(Boolean)
      .sort((a, b) => a[1] - b[1] || b[0] - a[0])[0];
    for (const r of hand.opponents) {
      if (!r.id || !r.sid) continue;
      const stats = {...r.stats};
      if (uncertainPosts) stats.vpip = stats.pfr = stats.threeBet = unknown;
      else if (stats.threeBet.opp && !stats.threeBet.n && firstResponseUnclear(seats.find(p => p.k === r.k), open))
        stats.threeBet = unknown;
      rows.push({...r, id: r.sid, stats}); // group by this session's seat identity, not a cross-session hash
    }
  });
  const summary = summarize(hands);
  const observed = Object.fromEntries(summarizeOpponents(rows, 1)
    .map(({id, stats: {vpip, pfr, threeBet}}) => [id, {vpip, pfr, threeBet}]));
  const row = ({n, hole, position, net, reached, unit, estimated, check, netWhy}) =>
    ({n, hole, position, net, reached, unit, estimated, check, netWhy});
  return {summary: {...summary, biggestWins: summary.biggestWins.map(row), biggestLosses: summary.biggestLosses.map(row),
    showdownLosses: undefined, differs: summary.differs.length}, recent: hands.slice(-15).reverse().map(row),
    observed, skipped, pending, writeFailed};
}

// A first response below the open may be a short all-in or a partial read.
// The bet and zero stack can arrive on different frames. A later short call
// after an ordinary first response doesn't erase the earlier opportunity.
function firstResponseUnclear(seat, open) {
  if (!open) return false;
  const [amount, openedAt] = open;
  const zeroStackAt = seat.allin?.[0] === 0 ? seat.allin[1] : null;
  let high = seat.post, first = null, lastBeforeZero = null;
  for (const [bet, frame] of seat.bets[0]) {
    if (bet <= high) continue;
    high = bet;
    if (frame <= openedAt) continue;
    if (first === null) {
      if (bet < amount) return true;
      first = frame;
    }
    if (zeroStackAt !== null && frame <= zeroStackAt) lastBeforeZero = frame;
  }
  return first !== null && first === lastBeforeZero;
}

function startServer(analyzer, port, reviewText = () => '') {
  const clients = new Set();
  const origins = new Set([`http://127.0.0.1:${port}`, `http://localhost:${port}`]);
  const send = (res, state) => res.write(`data: ${JSON.stringify({state, settings: analyzer.settings, frameAt: analyzer.frameAt || null, popup: analyzer.popupDiag || null, now: Date.now()})}\n\n`);

  const hosts = new Set([`127.0.0.1:${port}`, `localhost:${port}`]);

  const server = http.createServer((req, res) => {
    // A page on another site that re-points its name at 127.0.0.1 (DNS rebinding) arrives with its own Host.
    if (!hosts.has(req.headers.host)) { res.writeHead(403); return res.end(); }
    if (req.method === 'GET' && req.url === '/') {
      res.writeHead(200, {'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store'});
      return res.end(PAGE);
    }
    if (req.method === 'GET' && req.url === '/review') {
      const headers = {'content-type': 'application/json', 'cache-control': 'no-store'};
      try {
        const body = JSON.stringify(report(reviewText()));
        res.writeHead(200, headers);
        return res.end(body);
      } catch {
        res.writeHead(503, headers);
        return res.end('{"error":"Review unavailable"}');
      }
    }
    if (req.method === 'GET' && req.url === '/events') {
      res.writeHead(200, {'content-type': 'text/event-stream', 'cache-control': 'no-store', connection: 'keep-alive'});
      clients.add(res);
      req.on('close', () => clients.delete(res));
      return send(res, analyzer.state);
    }
    const handlers = {
      '/config': (b) => analyzer.configure(b),
      '/seat': (b) => analyzer.setOpponent(b.n, b.action),
      '/nickname': (b) => analyzer.setNickname(b.n, b.name),
      '/stats': (b) => analyzer.setStats(b.n, {vpip: b.vpip, pfr: b.pfr}),
      '/card': (b) => analyzer.setCard(b.zone, b.i, b.card),
      '/wipe': () => analyzer.wipeProfiles(),
    };
    if (req.method === 'POST' && handlers[req.url]) {
      if (!origins.has(req.headers.origin)) { res.writeHead(403); return res.end(); }
      const apply = handlers[req.url];
      let body = '';
      req.on('data', (chunk) => { body += chunk; if (body.length > 4096) req.destroy(); });
      req.on('end', () => {
        try { broadcast(apply(JSON.parse(body))); res.writeHead(204); } catch (err) { res.writeHead(400, {'content-type': 'text/plain'}); res.write(err.message); }
        res.end();
      });
      return undefined;
    }
    res.writeHead(404);
    return res.end();
  });

  const broadcast = (state) => clients.forEach((res) => send(res, state));
  return new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(port, '127.0.0.1', () => resolve({server, broadcast, url: `http://127.0.0.1:${port}/`}));
  });
}

module.exports = {startServer};
