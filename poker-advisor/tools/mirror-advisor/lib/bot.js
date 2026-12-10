// Loads the trained bot from the repo's committed blueprint (dist/blueprint.mwb.gz, refreshed from the shared
// training pool by the advisor-blueprint workflow; the launcher pulls it with the rest of the repo).
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const C = require('../../../src/core.js');
const T = require('../../../src/trained.js');

const DEFAULT_FILE = path.join(__dirname, '..', '..', '..', 'dist', 'blueprint.mwb.gz');

/** `{blueprint, abstraction, iterations, exportedAt}`; throws with a plain message when the file is missing or unreadable. */
function loadBot(file = DEFAULT_FILE) {
  const blueprint = T.parseBlueprint(zlib.gunzipSync(fs.readFileSync(file)));
  const {iterations, exported_at: exportedAt} = blueprint.header;
  return {blueprint, abstraction: T.makeAbstraction(blueprint.header, C.evaluate), iterations, exportedAt};
}

module.exports = {loadBot, DEFAULT_FILE};
