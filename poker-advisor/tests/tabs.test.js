// The rail switches real views. Static check (no browser): every rail tab has panels, the choice is remembered, and the
// panels the JS fills stay in the DOM (hidden by CSS only). A browser check for the table advisor runs with Playwright.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const PAGES = {
  'table advisor': path.join(__dirname, '..', 'src', 'index.template.html'),
  'mirror advisor': path.join(__dirname, '..', 'tools', 'mirror-advisor', 'ui.html'),
  dashboard: path.join(__dirname, '..', '..', 'dashboard', 'index.html'),
};

for (const [name, file] of Object.entries(PAGES)) {
  test(`${name}: every rail tab has panels, is a button, and the last tab is remembered`, () => {
    const html = fs.readFileSync(file, 'utf8');
    const rail = html.match(/<aside class="rail"[\s\S]*?<\/aside>/)[0];
    const tabs = [...rail.matchAll(/<button[^>]*data-view="([^"]+)"[^>]*aria-label="[^"]+"/g)].map((m) => m[1]);
    assert.ok(tabs.length >= 4, 'at least four tabs');
    for (const view of tabs) {
      const owners = [...html.matchAll(/data-views="([^"]+)"/g)].filter((m) => m[1].split(' ').includes(view));
      assert.ok(owners.length, `view ${view} has panels`);
    }
    assert.match(html, /localStorage\.setItem\([^)]*\)/);
    assert.match(html, /try\s*\{[^}]*localStorage/, 'storage access is guarded');
    assert.match(html, /aria-current/);
  });
}

test('mirror advisor: the JS-filled panels are in the page whichever view is open', () => {
  const html = fs.readFileSync(PAGES['mirror advisor'], 'utf8');
  for (const id of ['cards', 'primary', 'rulesLine', 'rules', 'opps', 'profiling', 'position', 'bb', 'profile', 'banner']) {
    assert.ok(html.includes(`id="${id}"`), `#${id} kept`);
  }
});

for (const [name, file] of Object.entries(PAGES)) {
  test(`${name}: theme toggle is a rail button, saved, and applied before first paint`, () => {
    const html = fs.readFileSync(file, 'utf8');
    assert.match(html, /<button[^>]*id="themeBtn"[^>]*aria-pressed=/);
    assert.ok(html.indexOf('dataset.theme') < html.indexOf('<style>') + 1 || html.indexOf('dataset.theme=') < html.indexOf('<style>'), 'head script runs before the styles');
    assert.match(html, /:root\[data-theme=light\]\{/);
    assert.match(html, /prefers-color-scheme:\s*light\)\s*\{:root\[data-theme=system\]/);
    assert.match(html, /localStorage\.setItem\(K,t\)/);
  });
}
