'use strict';
// Keep the upstream transform list intact except for the ESM-only SVG parser dependencies
// used by react-native-svg. Never relax coverage floors or remove tests.
const config = require(process.cwd() + '/apps/mobile/jest.config.js');
const patterns = config.transformIgnorePatterns;
if (!Array.isArray(patterns) || patterns.length !== 1 || !patterns[0].includes('|p-limit|')) {
  throw new Error('Review changed upstream Jest transform configuration');
}
const next = patterns[0].replace('|p-limit|', '|css-what/|domutils/|domhandler/|dom-serializer/|domelementtype/|entities/|p-limit|');
const ignored = new RegExp(next);
if (['css-what','domutils','domhandler','dom-serializer','domelementtype','entities'].some(name => ignored.test('node_modules/' + name + '/dist/index.js')) || !ignored.test('node_modules/other/index.js')) {
  throw new Error('Unexpected SVG parser transform');
}
process.stdout.write(next);
