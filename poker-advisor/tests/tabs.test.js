// The rail switches real views. Static check (no browser): every rail tab has panels, the choice is remembered, and the
// panels the JS fills stay in the DOM (hidden by CSS only). A browser check for the table advisor runs with Playwright.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const PAGES = {
  'table advisor': path.join(__dirname, '..', 'src', 'index.template.html'),
  'mirror advisor': path.join(__dirname, '..', 'tools', 'mirror-advisor', 'ui.html'),
  dashboard: path.join(__dirname, '..', '..', 'dashboard', 'details.html'),
};

for (const [name, file] of Object.entries(PAGES)) {
  test(`${name}: every rail tab has panels, is a button, and the last tab is remembered`, () => {
    const html = fs.readFileSync(file, 'utf8');
    const rail = html.match(/<nav class="rail"[\s\S]*?<\/nav>/)[0];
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
    assert.match(html, /<button[^>]*id="themeBtn"[^>]*aria-label=/);
    assert.ok(!/id="themeBtn"[^>]*aria-pressed/.test(html) && !html.includes('"aria-pressed"'), 'tri-state theme is not a pressed toggle; aria-label names it');
    assert.ok(html.indexOf('dataset.theme') < html.indexOf('<style>') + 1 || html.indexOf('dataset.theme=') < html.indexOf('<style>'), 'head script runs before the styles');
    assert.match(html, /:root\[data-theme=light\]\{/);
    assert.match(html, /prefers-color-scheme:\s*light\)\s*\{:root\[data-theme=system\]/);
    assert.match(html, /localStorage\.setItem\(K,t\)/);
  });
}

test('table advisor: sheets sit above the rail and bet-size chips keep 54px targets (regressions)', () => {
  const css = fs.readFileSync(PAGES['table advisor'], 'utf8').match(/<style>([\s\S]*?)<\/style>/)[1];
  const z = (sel) => Number([...css.matchAll(new RegExp(`${sel.replace(/\./g, '\\.')}\\{[^}]*z-index:(\\d+)`, 'g'))].pop()[1]);
  assert.ok(z('.sheet') > z('.rail'), 'a sheet (card picker, bet sheet, keypad) must not sit under the rail');
  const minHeights = [...css.matchAll(/\.chips button\{[^}]*?min-height:(\d+)px/g)].map((m) => Number(m[1]));
  assert.ok(minHeights.length && minHeights[minHeights.length - 1] >= 54, `last .chips button min-height wins: ${minHeights}`);
});

test('mirror advisor: Live equity says every opponent shares one range and it is not the per-player range', () => {
  const html = fs.readFileSync(PAGES['mirror advisor'], 'utf8');
  assert.match(html, /same assumed range, the top \$\{l\.rangePct\}% of hands, from the shared table profile/);
  assert.match(html, /not the per-player range shown above/);
  assert.match(html, /not these individual ranges/);
});

for (const [name, file] of Object.entries(PAGES)) {
  test(`${name}: the rail is a labelled nav with aria-current, not a tablist; no invalid roles (regression)`, () => {
    const html = fs.readFileSync(file, 'utf8');
    assert.match(html, /<nav class="rail" id="rail" aria-label="[^"]+">/);
    const rail = html.match(/<nav class="rail"[\s\S]*?<\/nav>/)[0];
    assert.ok(!/role="tab|tablist|aria-selected|aria-orientation/.test(rail), 'no tab roles on plain buttons');
  });
}

test('mirror advisor: picker layers above rail and warning panel, banner has no stray tab stop, light-safe colours, caveats kept (regression)', () => {
  const html = fs.readFileSync(PAGES['mirror advisor'], 'utf8');
  const z = (sel) => Number(html.match(new RegExp(`${sel}\\s*\\{[^}]*z-index:\\s*(\\d+)`))[1]);
  assert.ok(z('#picker') > z('#bannerPanel') && z('#picker') > z('\\.rail'));
  assert.ok(!/id="banner"[^>]*tabindex/.test(html));
  assert.ok(!/--line:\s*var\(--line\)/.test(html), 'no self-referencing variable');
  assert.doesNotMatch(html, /#bannerToggle \.more\s*\{[^}]*opacity:/);
  assert.ok(!html.includes('fill="#aec3b8"'), 'unread-card "?" uses the theme colour');
  assert.match(html, /a seat empty for 90 seconds is forgotten/);
  assert.match(html, /VPIP counts only raises and calls \(limps are not read yet/);
});

test('dashboard: light "bad" is not the chart-series amber (regression)', () => {
  const html = fs.readFileSync(PAGES.dashboard, 'utf8');
  const m = html.match(/:root\[data-theme=light\]\{[^}]*--bad:[^}]*\}/)[0];
  assert.notStrictEqual(m.match(/--bad:(#\w+)/)[1], m.match(/--c1:(#\w+)/)[1]);
});

test('light dashboard score badges maintain 4.5:1 contrast on tinted surfaces', () => {
  const html = fs.readFileSync(PAGES.dashboard, 'utf8');
  assert.doesNotMatch(html, /\.ref \.score\{[^}]*opacity:\./);
  const luminance = (rgb) => rgb.reduce((sum, channel, i) => {
    const v = channel / 255;
    return sum + [0.2126, 0.7152, 0.0722][i] * (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
  }, 0);
  for (const theme of ['light', 'system']) {
    const css = html.match(new RegExp(`:root\\[data-theme=${theme}\\]\\{[^}]*--good:[^}]*\\}`))[0];
    const rgb = (key) => {
      const hex = css.match(new RegExp(`--${key}:#([a-f0-9]+)`))[1];
      const full = hex.length === 3 ? hex.replace(/./g, '$&$&') : hex;
      return full.match(/../g).map((v) => parseInt(v, 16));
    };
    const good = rgb('good');
    for (const surface of ['card', 'soft']) {
      const background = rgb(surface).map((v, i) => v * 0.84 + good[i] * 0.16);
      assert.ok((luminance(background) + 0.05) / (luminance(good) + 0.05) >= 4.5, theme + ' ' + surface);
    }
  }
});
