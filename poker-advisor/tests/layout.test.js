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
  .map((el) => { el.scrollIntoView({block: 'center'}); const r = el.getBoundingClientRect(); return {name: `${el.tagName.toLowerCase()}#${el.id || ''}.${el.className || ''} "${(el.textContent || el.value || '').trim().slice(0, 20)}"`, w: r.width, h: r.height}; });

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
    await page.tap('#rail [data-view=table]');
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
    assert.match(await page.textContent('#tbStamp'), /^Bot last updated .*\d{2}:\d{2} Paris · \d{2}:\d{2} Singapore\n[\d,]+ iterations · /);
    assert.match(await page.textContent('#built'), /^Page updated /);
  });
});

test('tapping a card opens the 52-card grid; one tap sets it; used cards are disabled; targets are big', {skip}, async () => {
  await withPage({width: 390, height: 844}, async (page) => {
    await page.setInputFiles('#scanFile', SCREENSHOT); // hand Qd 6c, board 3c 5s As 3s
    await page.waitForSelector('#scanFix');
    const slot = (zone, i) => `#${zone}Slots .slot[data-i="${i}"]`;
    const text = (sel) => page.evaluate((s) => document.querySelector(s).textContent.replace(/\s+/g, ''), sel);
    const cell = (name) => `#cardGrid [aria-label="${name}"]`;
    await page.tap(slot('hole', 0));
    assert.strictEqual(await page.locator('#cardGrid button').count(), 52);
    assert.strictEqual(await page.locator('#cardGrid button:disabled').count(), 5, 'the 5 other cards in play are disabled (own card stays tappable)');
    const heights = await page.$$eval('#cardGrid button', (bs) => bs.map((b) => Math.round(b.getBoundingClientRect().height)));
    assert.ok(Math.min(...heights) >= 54, `grid cells are at least 54px tall: ${Math.min(...heights)}`);
    await page.tap(cell('K of hearts'));
    assert.strictEqual(await text(slot('hole', 0)), 'K♥', 'one tap sets the card');
    assert.ok(await page.$eval('#cardSheet', (e) => e.classList.contains('hidden')), 'and closes the picker (hand was complete)');
    await page.tap(slot('board', 4)); // empty river slot
    await page.tap(cell('9 of diamonds'));
    assert.strictEqual(await text(slot('board', 4)), '9♦');
    await page.tap(slot('board', 4));
    await page.tap('#editClear');
    assert.strictEqual(await text(slot('board', 4)), '', 'river removed again');
  });
});

test('the grid moves on to the next empty slot after each pick: hole, hole, flop, flop, flop, then stops', {skip}, async () => {
  await withPage({width: 390, height: 844}, async (page) => {
    const status = () => page.textContent('#editStatus');
    await page.tap('#holeSlots .slot[data-i="0"]');
    await page.tap('#cardGrid [aria-label="A of spades"]');
    assert.match(await status(), /Your card 2/);
    await page.tap('#cardGrid [aria-label="K of spades"]');
    assert.match(await status(), /Board card 1/);
    assert.strictEqual(await page.locator('#cardGrid button:disabled').count(), 2, 'the two hole cards are disabled');
    await page.tap('#cardGrid [aria-label="2 of clubs"]');
    await page.tap('#cardGrid [aria-label="3 of clubs"]');
    assert.match(await status(), /Board card 3/);
    await page.tap('#cardGrid [aria-label="4 of clubs"]');
    assert.ok(await page.$eval('#cardSheet', (e) => e.classList.contains('hidden')), 'closes after the flop, the turn is not forced');
    assert.deepStrictEqual(await page.evaluate(() => [...document.querySelectorAll('.slot.filled')].map((s) => s.textContent.replace(/\s+/g, ''))), ['A♠', 'K♠', '2♣', '3♣', '4♣']);
  });
});

test('editing one hole card of a finished hand does not open other slots; Escape closes the grid', {skip}, async () => {
  await withPage({width: 390, height: 844}, async (page) => {
    await page.setInputFiles('#scanFile', SCREENSHOT);
    await page.waitForSelector('#scanFix');
    await page.tap('#holeSlots .slot[data-i="1"]');
    await page.keyboard.press('Escape');
    assert.ok(await page.$eval('#cardSheet', (e) => e.classList.contains('hidden')));
  });
});

test('a scan with unread hole cards keeps its board when you tap the hole slots', {skip}, async () => {
  await withPage({width: 390, height: 844}, async (page) => {
    await page.setInputFiles('#scanFile', path.join(__dirname, 'fixtures', 'table-board-only.png'));
    await page.waitForSelector('#scanApply');
    const filled = () => page.evaluate(() => [...document.querySelectorAll('.slot.filled')].map((s) => s.textContent.replace(/\s+/g, '')));
    const fields = () => page.evaluate(() => ['pot', 'toCall', 'stack', 'players'].map((id) => document.getElementById(id).value));
    assert.deepStrictEqual(await filled(), ['3♣', '5♠', 'A♠', '3♠'], 'slots show the pending scan, not the previous hand');
    const before = await fields();
    assert.deepStrictEqual(before.slice(0, 1).concat(before.slice(2)), ['6', '100', '9'], 'defaults untouched until Apply');
    await page.tap('#scanCancel');
    assert.deepStrictEqual(await fields(), before, 'Cancel leaves the page as it was');
    assert.deepStrictEqual(await filled(), [], 'and the old (empty) hand');
    await page.setInputFiles('#scanFile', path.join(__dirname, 'fixtures', 'table-board-only.png'));
    await page.waitForSelector('#scanApply');
    await page.tap('#holeSlots .slot[data-i="0"]'); // goes to that card in the scan picker, not a second editor
    assert.ok(await page.evaluate(() => !!document.querySelector('#scanApply')), 'scan picker still open');
    for (const [i, rank, suit] of [[0, 'Q', 'd'], [1, '6', 'c']]) {
      await page.tap(`#scanUI .scanCard[data-i="${i}"] [data-s=${suit}]`);
      await page.tap(`#scanUI .scanCard[data-i="${i}"] [data-r="${rank}"]`);
    }
    await page.tap('#boardSlots .slot[data-i="4"]'); // a slot the scan did not read: no crash, picker stays
    assert.ok(await page.evaluate(() => !!document.querySelector('#scanApply')));
    await page.tap('#scanApply');
    assert.deepStrictEqual(await filled(), ['Q♦', '6♣', '3♣', '5♠', 'A♠', '3♠']);
    assert.deepStrictEqual(await fields(), ['4', '2', '100', '9'], 'pot and call arrive with the cards; stack and players need the hero cards read');
  });
});

test('Escape closes the card editor, and a scan clears its outline', {skip}, async () => {
  await withPage({width: 390, height: 844}, async (page) => {
    await page.setInputFiles('#scanFile', SCREENSHOT);
    await page.waitForSelector('#scanFix');
    await page.tap('#holeSlots .slot[data-i="0"]');
    assert.strictEqual(await page.locator('.slot.editing').count(), 1);
    await page.keyboard.press('Escape');
    assert.strictEqual(await page.locator('.slot.editing').count(), 0);
    await page.tap('#boardSlots .slot[data-i="1"]');
    await page.setInputFiles('#scanFile', path.join(__dirname, 'fixtures', 'table-board-only.png'));
    await page.waitForSelector('#scanApply');
    assert.strictEqual(await page.locator('.slot.editing').count(), 0, 'no stale outline after a new scan');
  });
});

test('"Fix a card" edits survive tapping a slot, and "Remove card" keeps focus on the slot', {skip}, async () => {
  await withPage({width: 390, height: 844}, async (page) => {
    await page.setInputFiles('#scanFile', SCREENSHOT);
    await page.waitForSelector('#scanFix');
    await page.tap('#scanFix');
    await page.tap('#scanUI .scanCard[data-i="0"] [data-r="K"]'); // Q♦ -> K♦ in the picker
    await page.tap('#holeSlots .slot[data-i="1"]'); // routes to the picker instead of dropping the edit
    await page.tap('#scanApply');
    assert.strictEqual(await page.evaluate(() => document.querySelector('#holeSlots .slot').textContent.replace(/\s+/g, '')), 'K♦');
    await page.tap('#boardSlots .slot[data-i="3"]');
    await page.tap('#editClear');
    assert.strictEqual(await page.evaluate(() => document.activeElement.dataset.i + document.activeElement.dataset.zone), '3board');
  });
});

test('while a scan waits for Apply the old advice is hidden and the amounts are previewed; Cancel brings the advice back', {skip}, async () => {
  await withPage({width: 390, height: 844}, async (page) => {
    await page.setInputFiles('#scanFile', SCREENSHOT);
    await page.waitForSelector('#scanFix');
    await page.waitForFunction(() => !document.getElementById('result').classList.contains('hidden'));
    const resultHidden = () => page.evaluate(() => document.getElementById('result').classList.contains('hidden'));
    await page.setInputFiles('#scanFile', path.join(__dirname, 'fixtures', 'table-board-only.png'));
    await page.waitForSelector('#scanApply');
    assert.ok(await resultHidden(), 'no stale advice under the new cards');
    assert.match(await page.textContent('#hint'), /Press Apply/);
    assert.match(await page.textContent('#tbMsg'), /Press Apply/, 'trained bot panel waits too');
    assert.match(await page.textContent('.scanAmounts'), /Will fill when you press Apply: pot 4BB · call 2BB/);
    await page.tap('#boardSlots .slot[data-i="4"]');
    assert.match(await page.textContent('#scanStatus'), /Apply first, then tap this slot to add the turn or river/);
    await page.tap('#scanCancel');
    await page.waitForFunction(() => !document.getElementById('result').classList.contains('hidden'));
    assert.ok(!(await resultHidden()), 'advice for the applied hand is back');
  });
});

test('a scan shows the opponent seat; tapping it lets you set what they did', {skip}, async () => {
  await withPage({width: 360, height: 740}, async (page) => {
    assert.ok(await page.$eval('#seatsSec', (e) => e.classList.contains('hidden')), 'hidden before a scan');
    await page.setInputFiles('#scanFile', SCREENSHOT);
    await page.waitForSelector('#scanFix');
    assert.ok(await page.$eval('#seatsSec', (e) => !e.classList.contains('hidden')), 'shown after a scan');
    const seat = '#seatMap .seat:not(.hero)';
    assert.strictEqual((await page.$$(seat)).length, 1);
    assert.match(await page.textContent(seat), /Bet \/ raise 2/);
    assert.ok(await page.$eval(seat, (el) => { el.scrollIntoView({block: 'center'}); const r = el.getBoundingClientRect(); return el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)); }), 'nothing (the hero seat) covers the opponent button');
    await page.tap(seat);
    await page.waitForSelector('#seatSheet:not(.hidden)');
    const small = (await page.evaluate(tapTargets)).filter((t) => (t.w < MIN || t.h < MIN) && /seat/i.test(t.name));
    assert.deepStrictEqual(small, [], 'seat sheet targets are big enough');
    await page.tap('#seatActs >> text=Folded');
    assert.ok(await page.$eval('#seatSheet', (e) => e.classList.contains('hidden')), 'sheet closes after a plain choice');
    assert.match(await page.textContent(seat), /Folded/);
    assert.strictEqual(await page.inputValue('#opps'), '1', 'the advisor keeps at least one opponent');
  });
});

test('"Bet or raise to…" opens the amount, stepping it updates the seat and the advice without errors', {skip}, async () => {
  await withPage({width: 360, height: 740}, async (page) => {
    await page.setInputFiles('#scanFile', SCREENSHOT);
    await page.waitForSelector('#scanFix');
    const seat = '#seatMap .seat:not(.hero)';
    await page.tap(seat);
    await page.tap('#seatActs >> text=Fold');
    await page.tap(seat);
    await page.tap('#seatActs >> text=Bet or raise to');
    await page.fill('#seatAmt', '6');
    await page.dispatchEvent('#seatAmt', 'input');
    assert.match(await page.textContent('#seatSheetStatus'), /Bet \/ raise 6/);
    assert.strictEqual(await page.inputValue('#toCall'), '6');
  });
});

test('while a new scan waits for Apply, the old hand\'s seats are hidden', {skip}, async () => {
  await withPage({width: 360, height: 740}, async (page) => {
    await page.setInputFiles('#scanFile', SCREENSHOT);
    await page.waitForSelector('#scanFix');
    await page.setInputFiles('#scanFile', path.join(__dirname, 'fixtures', 'table-board-only.png'));
    await page.waitForSelector('#scanApply');
    assert.ok(await page.$eval('#seatsSec', (e) => e.classList.contains('hidden')));
  });
});

test('changing a hole card of a hand with no board does not open the flop picker, and the picker takes focus', {skip}, async () => {
  await withPage({width: 390, height: 844}, async (page) => {
    await page.tap('#holeSlots .slot[data-i="0"]');
    assert.strictEqual(await page.evaluate(() => document.activeElement.id), 'editStatus', 'focus moves into the picker');
    await page.tap('#cardGrid [aria-label="A of spades"]');
    await page.tap('#cardGrid [aria-label="K of spades"]'); // hole filled; flop opens (it was filling)
    await page.tap('#cardGrid [aria-label="2 of clubs"]');
    await page.tap('#editDone');
    await page.tap('#holeSlots .slot[data-i="0"]');
    await page.tap('#cardGrid [aria-label="Q of spades"]'); // a change, not a fill
    assert.ok(await page.$eval('#cardSheet', (e) => e.classList.contains('hidden')));
  });
});

test('the raise sheet offers one-tap bet sizes that fill the amount', {skip}, async () => {
  await withPage({width: 360, height: 740}, async (page) => {
    await page.setInputFiles('#scanFile', SCREENSHOT); // flop, pot 4, opponent 2 in front
    await page.waitForSelector('#scanFix');
    await page.tap('#seatMap .seat:not(.hero)');
    await page.tap('#seatActs >> text=Bet or raise to');
    const sizes = await page.$$eval('#seatSizes button', (bs) => bs.map((b) => [b.textContent.replace('✓ ', ''), Math.round(b.getBoundingClientRect().height)]));
    assert.ok(sizes.length >= 4 && sizes.every(([, h]) => h >= 54), JSON.stringify(sizes));
    await page.tap('#seatSizes button:text-is("pot")');
    assert.strictEqual(await page.inputValue('#seatAmt'), '2', 'the opponent bet 2 into a pot of 2: a pot-sized bet is 2, not 8');
    assert.match(await page.textContent('#seatSheetStatus'), /Bet \/ raise 2/);
    await page.tap('#seatSizes button:text-is("all-in")');
    assert.strictEqual(await page.inputValue('#seatAmt'), '99', 'all-in is the cap: hero 99, opponent 97 + 2 in front');
  });
});

test('the advice shows an expected-value row per action, the suggested one marked', {skip}, async () => {
  await withPage({width: 390, height: 844}, async (page) => {
    await page.setInputFiles('#scanFile', SCREENSHOT);
    await page.waitForSelector('#scanFix');
    await page.waitForSelector('#ev .evRow');
    const rows = await page.$$eval('#ev .evRow', (rs) => rs.map((r) => [r.className, r.textContent.replace(/\s+/g, ' ').trim()]));
    assert.ok(rows.length >= 3, JSON.stringify(rows));
    assert.strictEqual(rows.filter(([c]) => c.includes('best')).length, 1, 'exactly one suggested row');
    assert.match(rows.find(([c]) => c.includes('best'))[1], /Fold.*suggested.*\+0\.0/);
    assert.ok(rows.some(([c, t]) => c.includes('down') && /Call 2.*−\d/.test(t)), 'calling is shown as a loss against folding');
  });
});
