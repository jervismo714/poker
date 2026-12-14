// Local overlay: a page at http://127.0.0.1:PORT that follows the helper through server-sent events.
// Bound to loopback only; settings changes are accepted only from that page.
const http = require('http');
const fs = require('fs');
const path = require('path');

const {reviewSession} = require('../../session-review/review.js');
const PAGE = fs.readFileSync(path.join(__dirname, '..', 'ui.html'));

// Hands cut off mid-hand (complete:false) are left out of Review: no provisional data for them. Unparsable lines pass on to the parser.
const isComplete = (line) => { try { return JSON.parse(line).complete !== false; } catch { return true; } };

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
      res.writeHead(200, {'content-type': 'application/json', 'cache-control': 'no-store'});
      const {summary, hands} = reviewSession(reviewText().split('\n').filter(isComplete).join('\n'), 'live');
      const row = ({n, hole, position, net, reached}) => ({n, hole, position, net, reached});
      return res.end(JSON.stringify({summary: {...summary, biggestWins: summary.biggestWins.map(row), biggestLosses: summary.biggestLosses.map(row), showdownLosses: undefined, differs: summary.differs.length, byPosition: summary.byPosition}, recent: hands.slice(-15).reverse().map(row)}));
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
