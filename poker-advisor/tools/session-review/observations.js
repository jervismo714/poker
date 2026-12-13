// Only the offline review CLI writes these files.
const fs = require('fs');
const path = require('path');
const {randomUUID} = require('crypto');
const {hash} = require('./review.js');

function read(file) {
  if (!fs.existsSync(file)) return [];
  return fs.readFileSync(file, 'utf8').split('\n').filter(Boolean).map(line => JSON.parse(line));
}

function save(file, records, append = false) {
  const dir = path.dirname(file);
  fs.mkdirSync(dir, {recursive: true, mode: 0o700});
  fs.chmodSync(dir, 0o700);
  const data = records.map(r => JSON.stringify(r) + '\n').join('');
  if (append) {
    fs.appendFileSync(file, data, {mode: 0o600});
    fs.chmodSync(file, 0o600);
    return;
  }
  const tmp = file + '.' + randomUUID();
  try {
    fs.writeFileSync(tmp, data, {flag: 'wx', mode: 0o600});
    fs.renameSync(tmp, file);
  } finally { fs.rmSync(tmp, {force: true}); }
}

function upsert(previous, rows) {
  const prior = new Map(previous.map(r => [r.obs, r]));
  const keys = new Set(), duplicates = new Set();
  for (const r of rows) {
    const key = r.uid + ':' + r.id;
    if (keys.has(key)) duplicates.add(key);
    keys.add(key);
  }
  const records = new Map(prior);
  const incoming = new Set(rows.map(r => r.uid));
  for (const [key, r] of prior) if (incoming.has(r.uid)) records.delete(key);
  let added = 0, updated = 0, unattributed = 0;
  const sessions = new Map(previous.map(r => [r.uid, r.log]));
  for (const row of rows) {
    const r = {...row};
    if (!r.id || duplicates.has(r.uid + ':' + r.id)) {
      // Retain only the coverage gap needed for same-seat verification.
      r.id = r.shown = r.cls = r.sid = null;
      unattributed++;
    }
    r.log = sessions.get(r.uid) || r.log;
    if (r.id?.startsWith('session:')) r.id = 'session:' + r.log + ':' + r.sid;
    r.obs = hash(r.uid + ':' + (r.id || 'unknown:' + r.k));
    const old = prior.get(r.obs);
    if (old && old.revision > r.revision) {
      records.set(r.obs, old);
      continue;
    }
    if (!old) added++;
    else if (JSON.stringify(old) !== JSON.stringify(r)) updated++;
    records.set(r.obs, r);
  }
  return {records: [...records.values()], added, updated, unattributed};
}

module.exports = {read, save, upsert};
