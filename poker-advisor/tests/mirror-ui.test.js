// Real-browser checks of the Mirror Advisor page: the warning chip opens clear of the cards, stays open across live refreshes,
// is keyboard accessible, and closes with Escape. Skipped when Playwright or Chrome is missing (see layout.test.js).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const {execSync} = require('child_process');
const {startServer} = require('../tools/mirror-advisor/lib/server.js');
const {rangeView} = require('../tools/mirror-advisor/lib/range-view.js');

function loadPlaywright() {
  for (const resolve of [() => require.resolve('playwright'), () => path.join(execSync('npm root -g').toString().trim(), 'playwright')]) {
    try { return require(resolve()); } catch (e) { /* try the next place */ }
  }
  return null;
}
const chrome = [process.env.CHROME_PATH, '/usr/bin/google-chrome', '/usr/bin/chromium'].find((p) => p && fs.existsSync(p));
const playwright = loadPlaywright();
const skip = !playwright || !chrome ? 'Playwright or Chrome not available' : false;

const STATE = {status: 'ready', hand: 1, shown: {hole: 'Ks Qs', board: 'Js Tc 2d'}, canPick: true, picked: {}, heroTurn: true, action: 'RAISE', headline: 'RAISE to 6 BB',
  position: {name: 'CO', fromButton: true}, bot: null, why: ['Strong draw.'], notes: [], ev: [{label: 'Raise to 6 BB', bb: 3.4, best: true}], sizes: [],
  live: {equity: .58, margin: .03, players: 2, hand: 'Open-ended straight flush draw', rangePct: 25}, opponents: [], assumptions: [], ranges: [1, 2, 3].map((n) => rangeView({n, stats: null, badge: null, label: `Seat ${n}`}, 'normal')), profiling: [], problems: [],
  warnings: [{key: 'a', text: 'Hand read twice with a different board.', level: 'warn'}, {key: 'b', text: 'Pot does not add up to the chips shown.', level: 'bad'}]};

async function withMirror(viewport, fn, reviewText) {
  const analyzer = {state: STATE, settings: {position: 'CO', profile: 'normal'}, frameAt: Date.now(), configure: () => STATE};
  const port = 20000 + Math.floor(Math.random() * 20000);
  const {server, broadcast, url} = await startServer(analyzer, port, reviewText);
  const browser = await playwright.chromium.launch({executablePath: chrome, args: ['--no-sandbox']});
  try {
    const page = await (await browser.newContext({viewport})).newPage();
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto(url);
    await page.waitForSelector('#bannerToggle');
    await fn(page, (state) => broadcast(state));
    assert.deepStrictEqual(errors, [], 'no page errors');
  } finally { await browser.close(); server.close(); }
}

const overlap = (a, b) => a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
const rects = (page, sel) => page.$$eval(sel, (els) => els.map((e) => { const r = e.getBoundingClientRect(); return {left: r.left, right: r.right, top: r.top, bottom: r.bottom}; }));

for (const viewport of [{width: 1280, height: 720}, {width: 390, height: 844}]) {
  test(`warning chip (${viewport.width}px): opens clear of the cards, survives a live refresh, closes with Escape`, {skip}, async () => {
    await withMirror(viewport, async (page, push) => {
      assert.strictEqual(await page.getAttribute('#bannerToggle', 'aria-expanded'), 'false');
      assert.ok(!(await page.isVisible('#bannerPanel')), 'collapsed: the list is not shown');
      await page.focus('#bannerToggle');
      await page.keyboard.press('Enter'); // keyboard accessible
      assert.strictEqual(await page.getAttribute('#bannerToggle', 'aria-expanded'), 'true');
      const panel = (await rects(page, '#bannerPanel'))[0];
      for (const card of await rects(page, '#cards .card')) assert.ok(!overlap(panel, card), 'the open list never covers a hole or board card');
      if (viewport.width < 720) for (const r of await rects(page, '#ranges .rcard')) assert.ok(!overlap(panel, r), 'on a phone the open list drops inline and never covers the range cards');
      for (const sel of ['#primary', '#rulesLine']) for (const r of await rects(page, sel)) assert.ok(!overlap(panel, r) || viewport.width < 720, `${sel} stays clear on a desktop window`);
      const hit = await page.evaluate(() => { const c = document.querySelector('#cards .card').getBoundingClientRect(); return document.elementFromPoint(c.left + c.width / 2, c.top + c.height / 2).closest('#cards') !== null; });
      assert.ok(hit, 'a click on a hole card reaches the card');
      push(STATE); push({...STATE, live: {...STATE.live, equity: .57}}); // identical warnings, new frame
      await page.waitForFunction(() => document.getElementById('live').textContent.includes('57%'));
      assert.strictEqual(await page.getAttribute('#bannerToggle', 'aria-expanded'), 'true', 'still open after live refreshes');
      assert.strictEqual(await page.evaluate(() => document.activeElement.id), 'bannerToggle', 'focus is not lost by a refresh');
      assert.match(await page.textContent('#live'), /same assumed range, the top 25% of hands, from the shared table profile/);
      await page.keyboard.press('Escape');
      assert.strictEqual(await page.getAttribute('#bannerToggle', 'aria-expanded'), 'false');
      await page.click('#bannerToggle');
      await page.click('#dismissBanner');
      assert.ok(await page.$eval('#banner', (e) => e.hidden), 'dismiss hides the warning for this hand');
    });
  });
}

test('card picker layers above the rail and the warning panel, and closes the warning', {skip}, async () => {
  for (const viewport of [{width: 1280, height: 720}, {width: 390, height: 844}]) {
    await withMirror(viewport, async (page) => {
      await page.click('#bannerToggle');
      await page.click('#cards button.slot');
      assert.strictEqual(await page.getAttribute('#bannerToggle', 'aria-expanded'), 'false', 'opening the picker closes the warning');
      const inPicker = (sel) => page.evaluate((q) => { const r = document.querySelector(q).getBoundingClientRect(); const el = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return !!el && !!el.closest('#picker'); }, sel);
      assert.ok(await inPicker('#picker .box'), 'the picker box is on top');
      assert.ok(await page.evaluate(() => { const r = document.querySelector('.rail button').getBoundingClientRect(); const el = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return !!el.closest('#picker'); }), 'the rail is covered by the picker backdrop');
    });
  }
});

test('picker keeps keyboard focus, fits 44px targets and restores the current slot after refresh', {skip}, async () => {
  for (const viewport of [{width: 1440, height: 960}, {width: 390, height: 844}]) {
    await withMirror(viewport, async (page, push) => {
      const trigger = '.hand button[data-i="0"]';
      const focused = (selector) => page.evaluate((s) => document.activeElement.matches(s), selector);
      await page.press(trigger, 'Enter');
      assert.ok(await focused('#pickGrid button:enabled'));
      const cards = await rects(page, '#pickGrid button');
      assert.strictEqual(cards.length, 52);
      for (const r of cards) {
        assert.ok(r.right - r.left >= 44 && r.bottom - r.top >= 44);
        assert.ok(r.left >= 0 && r.right <= viewport.width);
      }
      await page.keyboard.press('Shift+Tab');
      assert.ok(await focused('#pickCancel'));
      await page.keyboard.press('Tab');
      assert.ok(await focused('#pickGrid button:enabled'));
      await page.keyboard.press('Tab');
      assert.ok(await focused('#pickGrid button:enabled'));
      push({...STATE, shown: {...STATE.shown, hole: 'As Qs'}});
      await page.waitForSelector('.hand button:has-text("A")');
      await page.keyboard.press('Escape');
      assert.ok(await focused(trigger));
      await page.press(trigger, 'Enter');
      await page.click('#pickCancel');
      assert.ok(await focused(trigger));
    });
  }
});

test('People and Review show evidence separately from overrides and clear stale results on errors', {skip}, async () => {
  const card = {v:1, uid:'test', hand:1, t0:1, t1:2, hole:{card:'AsKd'}, board:[], street:0,
    streets:[{observed:true, bet:5}], unit:'BB', startStack:100, lastStack:95, fromDeal:true, dealer:'hero',
    opp:[{k:'4,8', x:.15, y:.45, sid:'s1', named:true, first:1, bets:[[[.5,1],[9,3]]]},
      {k:'12,1', x:.5, y:.1, first:1, bets:[[[1,1]]]}, {k:'21,8', x:.85, y:.45, first:1, bets:[[[3,2]]]}]};
  let unavailable = false;
  await withMirror({width:780, height:560}, async (page, push) => {
    push({...STATE, profiling:[{id:'s1', n:1, hands:4, manual:{vpip:36}, app:true, pfr:12, threeBet:200}]});
    await page.click('#rail [data-view="opps"]');
    await page.waitForFunction(() => document.getElementById('profiling').textContent.includes('1/1'), null, {timeout:3000});
    assert.equal(await page.inputValue('[data-stat="vpip"]'), '36');
    assert.match(await page.textContent('#profiling'), /profile: 12%/);
    assert.match(await page.textContent('#profiling'), /3-bet100%1\/1/);
    await page.click('#rail [data-view="review"]');
    await page.waitForFunction(() => !reviewing);
    assert.match(await page.textContent('#review'), /Estimate -5 BB · not counted/);
    unavailable = true;
    await page.evaluate(() => loadReview());
    assert.match(await page.textContent('#review'), /Review unavailable/);
    assert.doesNotMatch(await page.textContent('#review'), /Estimate/);
    unavailable = false;
    await page.evaluate(() => loadReview());
    assert.match(await page.textContent('#review'), /Estimate -5 BB/);
  }, () => {
    if (unavailable) throw new Error('synthetic read failure');
    return JSON.stringify(card);
  });
});
