// The profiler's small JSON file: owner-only, in the system temp folder by default, never anything but the counts.
const fs = require('fs');
const os = require('os');
const path = require('path');

const defaultFile = (port) => path.join(os.tmpdir(), `mirror-advisor-opponents-${port}.json`); // one per overlay port: two helpers never share a file

class ProfileStore {
  constructor(file, port = 8765) { this.file = file || defaultFile(port); }

  load() {
    try { return JSON.parse(fs.readFileSync(this.file, 'utf8')); } catch { return null; }
  }

  save(data) {
    try {
      fs.writeFileSync(this.file, JSON.stringify(data), {mode: 0o600});
      fs.chmodSync(this.file, 0o600); // the mode above only applies when the file is created
    } catch (err) { console.error(`Could not save opponent notes (${err.message}); they stay in memory only.`); }
  }

  clear() {
    try { fs.rmSync(this.file, {force: true}); } catch { /* nothing to remove */ }
  }
}

module.exports = {ProfileStore, defaultFile};
