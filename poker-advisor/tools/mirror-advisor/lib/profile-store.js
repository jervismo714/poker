// The profiler's small JSON file: owner-only, in the system temp folder by default, never anything but the counts.
const fs = require('fs');
const os = require('os');
const path = require('path');

const DEFAULT_FILE = path.join(os.tmpdir(), 'mirror-advisor-opponents.json');

class ProfileStore {
  constructor(file = DEFAULT_FILE) { this.file = file; }

  load() {
    try { return JSON.parse(fs.readFileSync(this.file, 'utf8')); } catch { return null; }
  }

  save(data) {
    try {
      fs.writeFileSync(this.file, JSON.stringify(data), {mode: 0o600});
    } catch (err) { console.error(`Could not save opponent notes (${err.message}); they stay in memory only.`); }
  }

  clear() {
    try { fs.rmSync(this.file, {force: true}); } catch { /* nothing to remove */ }
  }
}

module.exports = {ProfileStore, DEFAULT_FILE};
