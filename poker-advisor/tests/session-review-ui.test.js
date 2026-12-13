// Real-browser check of the report's filter panel. Skipped when Playwright or Chrome is missing (see layout.test.js).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const {execSync} = require('child_process');
const {reviewSession} = require('../tools/session-review/review.js');
const {htmlReport} = require('../tools/session-review/render.js');

function loadPlaywright() {
  for (const resolve of [() => require.resolve('playwright'), () => path.join(execSync('npm root -g').toString().trim(), 'playwright')]) {
    try { return require(resolve()); } catch (e) { /* try the next place */ }
  }
  return null;
}
const chrome = [process.env.CHROME_PATH, '/usr/bin/google-chrome', '/usr/bin/chromium'].find((p) => p && fs.existsSync(p));
const playwright = loadPlaywright();
const skip = !playwright || !chrome ? 'Playwright or Chrome not available' : false;

const line = (n, o = {}) => JSON.stringify({v: 1, hand: n, t0: n * 1000, t1: n * 1000 + 500, frames: 10, hole: {card: 'AsKd', n: 5, of: 5}, board: [], boardSeen: 0, street: 0,
  unit: 'BB', startStack: 100, lastStack: 92, endStack: 92, pot: 10, players: 6, position: {name: 'CO', fromButton: true}, folded: null, allIn: null,
  streets: [{bet: 8, raised: false, faced: 0, advice: null}, {bet: 0}, {bet: 0}, {bet: 0}].map((s) => ({observed: true, raised: false, faced: 0, advice: null, ...s})), shown: [], ...o});

test('Clear filters resets the editable filters and leaves the disabled Player and Stake fields alone', {skip}, async (t) => {
  const file = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'review-ui-')), 'report.html');
  t.after(() => fs.rmSync(path.dirname(file), {recursive: true, force: true}));
  fs.writeFileSync(file, htmlReport(reviewSession([line(1), line(2, {players: 9, unit: 'chips'}), line(3)].join('\n')), 'x'));
  const browser = await playwright.chromium.launch({executablePath: chrome, args: ['--no-sandbox']});
  try {
    const page = await browser.newPage({viewport: {width: 1300, height: 900}});
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('file://' + file);
    const chart = page.locator('#chart');
    assert.match(await chart.innerText(), /different units/);
    await page.selectOption('#f-size', '6');
    assert.match(await chart.locator('svg').getAttribute('aria-label'), /in BB .*ending at -16/);
    await page.selectOption('#f-size', '9');
    assert.match(await chart.locator('svg').getAttribute('aria-label'), /in chips .*ending at -8/);
    assert.strictEqual(await chart.locator('table tr').count(), 2);
    await page.check('#f-est');
    assert.match(await page.textContent('#overview'), /Hands\s*1/);
    await page.click('#f-clear');
    assert.match(await chart.innerText(), /different units/);
    assert.strictEqual(await chart.locator('svg, table, #readout').count(), 0);
    assert.strictEqual(await page.inputValue('#f-size'), '');
    assert.strictEqual(await page.isChecked('#f-est'), false);
    assert.match(await page.textContent('#overview'), /Hands\s*3/);
    assert.strictEqual(await page.$eval('select[aria-label="Player"]', (el) => el.options[el.selectedIndex]?.text), 'Hero');
    assert.strictEqual(await page.$eval('#f-stake', (el) => el.disabled && el.selectedIndex), 0);
    await page.click('.rail [data-view=hands]');                     // the hand-list filters live in the Hands view
    const h = await page.$$eval('.filters button', (bs) => bs.map((b) => b.getBoundingClientRect().height));
    assert.ok(h.length && h.every((x) => x >= 44), 'filter buttons are at least 44px tall: ' + h);
    assert.deepStrictEqual(errors, []);
  } finally { await browser.close(); }
});
