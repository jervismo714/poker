const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const read = (...p) => fs.readFileSync(path.join(__dirname, '..', ...p), 'utf8');

test('dist/index.html is the current build of the template and modules (run `python3 build.py`)', () => {
  let page = read('src', 'index.template.html');
  const modules = {'/*CORE*/': 'core.js', '/*SCAN_TEMPLATES*/': 'scan-templates.js', '/*SCANNER*/': 'scanner.js', '/*AMOUNTS*/': 'amounts.js'};
  for (const [marker, file] of Object.entries(modules)) page = page.replace(marker, () => read('src', file));
  assert.ok(read('dist', 'index.html') === page, 'dist is stale');
});

test('every tap target the page defines is at least 44px tall', () => {
  const css = read('src', 'index.template.html');
  for (const rule of ['.seg button', '.chips button', '.stepper button', 'input[type=number]', '.scanRanks button', '.scanSuits button', '.padKeys button', 'button.big', 'button.reset']) {
    const at = css.indexOf(rule + '{');
    assert.ok(at >= 0, `${rule} rule exists`);
    const body = css.slice(at, css.indexOf('}', at));
    const h = /min-height:(\d+)px/.exec(body);
    assert.ok(h && +h[1] >= 44, `${rule} min-height >= 44px`);
  }
});
