// PNG decoder for test fixtures, reading from a path.
const fs = require('fs');
const {decodePngBuffer} = require('../src/png.js');

const decodePng = (path) => decodePngBuffer(fs.readFileSync(path));

module.exports = {decodePng};
