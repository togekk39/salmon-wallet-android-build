'use strict';
// Keep the upstream transform list intact except for the new ESM-only parser
// used by react-native-svg. Never relax coverage floors or remove tests.
const config = require(process.cwd() + '/apps/mobile/jest.config.js');
const patterns = config.transformIgnorePatterns;
if (!Array.isArray(patterns) || patterns.length !== 1 || !patterns[0].includes('|p-limit|')) {
  throw new Error('Review changed upstream Jest transform configuration');
}
const next = patterns[0].replace('|p-limit|', '|css-what/|p-limit|');
const ignored = new RegExp(next);
if (ignored.test('node_modules/css-what/dist/index.js') || !ignored.test('node_modules/other/index.js')) {
  throw new Error('Unexpected SVG parser transform');
}
process.stdout.write(next);
