// Local overlay: a page at http://127.0.0.1:PORT that follows the helper through server-sent events.
// Bound to loopback only; settings changes are accepted only from that page.
const http = require('http');
const fs = require('fs');
const path = require('path');

const PAGE = fs.readFileSync(path.join(__dirname, '..', 'ui.html'));

function startServer(analyzer, port) {
  const clients = new Set();
  const origins = new Set([`http://127.0.0.1:${port}`, `http://localhost:${port}`]);
  const send = (res, state) => res.write(`data: ${JSON.stringify({state, settings: analyzer.settings})}\n\n`);

  const server = http.createServer((req, res) => {
    if (req.method === 'GET' && req.url === '/') {
      res.writeHead(200, {'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store'});
      return res.end(PAGE);
    }
    if (req.method === 'GET' && req.url === '/events') {
      res.writeHead(200, {'content-type': 'text/event-stream', 'cache-control': 'no-store', connection: 'keep-alive'});
      clients.add(res);
      req.on('close', () => clients.delete(res));
      return send(res, analyzer.state);
    }
    if (req.method === 'POST' && req.url === '/config') {
      if (!origins.has(req.headers.origin)) { res.writeHead(403); return res.end(); }
      let body = '';
      req.on('data', (chunk) => { body += chunk; if (body.length > 4096) req.destroy(); });
      req.on('end', () => {
        try { broadcast(analyzer.configure(JSON.parse(body))); res.writeHead(204); } catch { res.writeHead(400); }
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
