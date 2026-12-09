// PNG decoder for test fixtures: the mirror helper's decoder, reading from a path.
const fs = require('fs');
const {decodePngBuffer} = require('../tools/mirror-advisor/lib/png.js');

const decodePng = (path) => decodePngBuffer(fs.readFileSync(path));

module.exports = {decodePng};
