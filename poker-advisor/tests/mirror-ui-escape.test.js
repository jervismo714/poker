const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const html = fs.readFileSync(path.join(__dirname, '..', 'tools', 'mirror-advisor', 'ui.html'), 'utf8');
const grab = (re) => html.match(re)[0];
const {text, who} = new Function(`${grab(/const text = .*/)}\n${grab(/function who\(p\) \{[\s\S]*?\n\}/)}\nreturn {text, who};`)();

test('mirror ui: text() is safe inside attribute values', () => {
  assert.strictEqual(text(`" onfocus="x' &<>`), '&quot; onfocus=&quot;x&#39; &amp;&lt;&gt;');
});

test('mirror ui: nameImage must be a PNG data URL', () => {
  assert.match(who({n: 1, nameImage: 'data:image/png;base64,AAAA=='}), /<img class="nameplate" src="data:image\/png;base64,AAAA=="/);
  for (const bad of ['x" onerror="alert(1)', 'javascript:alert(1)', 'https://evil.example/a.png', 'data:image/png;base64,AA" onerror="x'])
    assert.strictEqual(who({n: 2, nameImage: bad}), '<b>Player 2</b>', bad);
});
