// Scans frames and keeps the advice steady: a reading must repeat on two frames in a row before it is
// advised on (cards flip and chips slide for a moment), and an unchanged reading is not advised twice.
const {scan} = require('../../../src/scanner.js');
const amountsReader = require('../../../src/amounts.js');
const {buildSpot, advise, summarize} = require('./advice.js');

const WAITING = {status: 'waiting', message: 'Looking for the table…'};
const SETTINGS = ['position', 'profile'];

class Analyzer {
  /** `settings`: {position, profile, players, iterations}; position and profile can change live via `configure`. */
  constructor(settings = {}) {
    this.settings = {iterations: 5000, ...settings};
    this.state = WAITING;
    this.read = null;
    this.candidate = null;
    this.stableKey = null;
  }

  /** Reads one frame; returns the new summary when the advice changed, else null. */
  analyze(img) {
    const cards = scan(img);
    this.read = {cards, amounts: amountsReader.read(img, cards)};
    const spot = buildSpot(cards, this.read.amounts, this.settings);
    const key = JSON.stringify([spot.status, spot.shown, spot.reason, spot.inp && [spot.inp.pot, spot.inp.toCall, spot.inp.stack, spot.inp.players, spot.inp.opponents]]);
    if (key !== this.candidate) { this.candidate = key; return null; } // wait for a second matching frame
    if (key === this.stableKey) return null;
    this.stableKey = key;
    return this.publish(spot);
  }

  publish(spot) {
    const advice = spot.status === 'ready' ? advise(spot, this.settings) : null;
    this.state = {...summarize(spot, advice), at: Date.now()};
    return this.state;
  }

  /** Applies new position/profile to the last reading and re-advises. */
  configure(patch) {
    for (const k of SETTINGS) if (typeof patch[k] === 'string') this.settings[k] = patch[k];
    if (!this.read) return this.state;
    return this.publish(buildSpot(this.read.cards, this.read.amounts, this.settings));
  }
}

module.exports = {Analyzer};
