const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const {spawnSync} = require('child_process');

const read = (...p) => fs.readFileSync(path.join(__dirname, '..', ...p), 'utf8');

test('dist/index.html is the current build of the template and modules (run `python3 build.py`)', () => {
  const run = spawnSync('python3', ['build.py', '--check'], {cwd: path.join(__dirname, '..'), encoding: 'utf8'});
  if (run.error) return; // no python3 here: the check is a build-hygiene guard, not a behaviour test
  assert.strictEqual(run.status, 0, run.stdout + run.stderr);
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
