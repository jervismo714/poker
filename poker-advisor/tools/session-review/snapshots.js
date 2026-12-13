const {randomUUID} = require('crypto');
const {hash} = require('./review.js');

function parseSnapshotArgs(args) {
  const values = {hands: null, vpipPct: null, pfrPct: null, wonPct: null};
  for (const arg of args) {
    const match = /^(hands|vpip|pfr|won)=(\d+(?:\.\d{1,2})?)$/.exec(arg);
    if (!match) throw new Error('Expected hands=N, vpip=%, pfr=% or won=% with up to two decimals');
    const [, name, raw] = match;
    const field = name === 'hands' ? name : name + 'Pct';
    if (values[field] !== null) throw new Error('Duplicate field ' + name);
    if (name === 'hands' ? raw.includes('.') || !Number.isSafeInteger(+raw) : +raw > 100)
      throw new Error('Invalid ' + name);
    values[field] = name === 'hands' ? +raw : raw;
  }
  return values;
}

function latest(records, id, scope) {
  return records.filter(s => s.id === id && s.scope === scope).at(-1) || null;
}

function sinceVerification(rows, id, asOf) {
  return new Set(rows.filter(r => r.id === id && r.complete !== false && (!asOf || r.t0 > asOf.t0)).map(r => r.uid));
}

function snapshot(rows, history, {id, scope, kind, values}) {
  const newest = rows.filter(r => r.id === id && r.complete !== false).sort((a, b) => b.t0 - a.t0)[0];
  if (!newest) throw new Error('Unknown opponent or no completed hands');
  const {uid, log, t0} = newest;
  return {snap: randomUUID(), id, scope, kind, at: Date.now(), asOf: {uid, log, t0},
    supersedes: latest(history, id, scope)?.snap || null, ...values};
}

function unreliable(rows) {
  const seats = new Set(), fingerprints = new Map();
  for (const r of rows) {
    if (!r.id) seats.add(r.log + ':' + r.k);
    else if (r.sid) {
      const key = r.log + ':' + r.id;
      if (!fingerprints.has(key)) fingerprints.set(key, new Set());
      fingerprints.get(key).add(r.sid);
    }
  }
  return r => r.coverage.preflop === 'unknown' || r.coverage.order === 'unknown' ||
    r.id.startsWith('session:') || seats.has(r.log + ':' + r.k) ||
    fingerprints.get(r.log + ':' + r.id)?.size > 1;
}

function dueReminders(rows, history, announced, scope = 'session', every = 15) {
  const seen = new Set(announced.map(p => p.key)), pending = [];
  const uncertain = unreliable(rows);
  for (const id of new Set(rows.map(r => r.id).filter(Boolean))) {
    const snap = latest(history, id, scope);
    const point = snap?.kind === 'set' ? snap.asOf : null;
    const since = sinceVerification(rows, id, point);
    const issues = [...new Set(rows.filter(r => r.id === id && (!point || r.t0 > point.t0) && uncertain(r)).map(r => r.uid))].sort();
    for (const reason of ['due', 'unreliable']) {
      if (reason === 'due' ? since.size < every : !issues.length) continue;
      const key = hash(JSON.stringify([id, scope, reason, snap?.snap, Math.floor(since.size / every), reason === 'due' ? every : issues]));
      pending.push({key, id, reason, fresh: !seen.has(key), hands: since.size});
    }
  }
  return pending;
}

module.exports = {parseSnapshotArgs, latest, sinceVerification, snapshot, dueReminders};
