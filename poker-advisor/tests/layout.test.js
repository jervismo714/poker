// Real-browser layout checks (tap-target sizes, keypad fit). Skipped when Playwright or Chrome is missing:
// set CHROME_PATH to a Chrome/Chromium binary and make `playwright` resolvable to run them.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const {execSync} = require('child_process');

function loadPlaywright() {
  for (const resolve of [() => require.resolve('playwright'), () => path.join(execSync('npm root -g').toString().trim(), 'playwright')]) {
    try { return require(resolve()); } catch (e) { /* try the next place */ }
  }
  return null;
}
const chrome = [process.env.CHROME_PATH, '/usr/bin/google-chrome', '/usr/bin/chromium'].find((p) => p && fs.existsSync(p));
const playwright = loadPlaywright();
const PAGE = 'file://' + path.join(__dirname, '..', 'dist', 'index.html');
const SCREENSHOT = path.join(__dirname, 'fixtures', 'table-qd6c-3c5sAs3s.png');
const MIN = 44;

/** Every visible tappable thing, as {name, w, h}; a checkbox counts through its label. */
const tapTargets = () => [...document.querySelectorAll('button, input:not([type=file]), summary, label')]
  .filter((el) => el.tagName !== 'LABEL' || el.querySelector('input[type=checkbox]'))
  .filter((el) => !(el.tagName === 'INPUT' && el.type === 'checkbox'))
  .filter((el) => el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden')
  .map((el) => { const r = el.getBoundingClientRect(); return {name: `${el.tagName.toLowerCase()}#${el.id || ''}.${el.className || ''} "${(el.textContent || el.value || '').trim().slice(0, 20)}"`, w: r.width, h: r.height}; });

async function withPage(viewport, fn) {
  const browser = await playwright.chromium.launch({executablePath: chrome, args: ['--no-sandbox']});
  try {
    const page = await (await browser.newContext({viewport, hasTouch: true, isMobile: true})).newPage();
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto(PAGE);
    await fn(page);
    assert.deepStrictEqual(errors, [], 'no page errors');
  } finally { await browser.close(); }
}

const skip = !playwright || !chrome ? 'Playwright or Chrome not available' : false;

test('every tap target is at least 44px in both directions, in each page state', {skip}, async () => {
  await withPage({width: 360, height: 740}, async (page) => {
    const small = async (state) => {
      const bad = (await page.evaluate(tapTargets)).filter((t) => t.w < MIN || t.h < MIN);
      assert.deepStrictEqual(bad.map((t) => `${t.name} ${Math.round(t.w)}x${Math.round(t.h)}`), [], `small targets: ${state}`);
    };
    await small('empty page');
    await page.setInputFiles('#scanFile', SCREENSHOT);
    await page.waitForSelector('#scanFix');
    await small('after a scan');
    await page.tap('#scanFix');
    await small('card picker open');
    await page.tap('#unit [data-v=chips]');
    await small('chips mode');
    await page.evaluate(() => document.getElementById('pot').click());
    await small('number pad open');
  });
});

test('the number pad fits a landscape phone and closes with Escape', {skip}, async () => {
  await withPage({width: 740, height: 360}, async (page) => {
    await page.evaluate(() => document.getElementById('stack').click());
    const box = await page.evaluate(() => JSON.parse(JSON.stringify(document.querySelector('.padCard').getBoundingClientRect())));
    assert.ok(box.top >= 0 && box.bottom <= 360, `pad inside the screen: ${JSON.stringify(box)}`);
    await page.keyboard.press('Escape');
    assert.ok(await page.evaluate(() => document.getElementById('pad').classList.contains('hidden')), 'closed');
  });
});

test('a scan fills pot, call and stack in big blinds and shows when the bot was last updated', {skip}, async () => {
  await withPage({width: 390, height: 844}, async (page) => {
    await page.setInputFiles('#scanFile', SCREENSHOT);
    await page.waitForSelector('.scanAmounts');
    assert.deepStrictEqual(await page.evaluate(() => ['pot', 'toCall', 'stack', 'players'].map((id) => document.getElementById(id).value)), ['4', '2', '99', '2']);
    assert.match(await page.textContent('#tbStamp'), /^Bot last updated .*\d{2}:\d{2}/);
    assert.match(await page.textContent('#built'), /^Page updated /);
  });
});
