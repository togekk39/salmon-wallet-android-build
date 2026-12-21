import assert from 'node:assert/strict';
import { createServer } from 'node:https';
import { once } from 'node:events';
import { readFile, writeFile, rm, readdir } from 'node:fs/promises';
import { endpoints, initialPolicy } from '../../work/upstream/packages/shared/src/direct/endpoints';
import { snapshots } from '../../work/upstream/packages/shared/src/direct/snapshots';
import { remoteImage } from '../../work/upstream/packages/shared/src/direct/images';

const tmp = process.argv[2];
const storage = {
  read: async (k: string) => {
    try {
      return await readFile(tmp + '/' + k, 'utf8');
    } catch (e) {
      if (e.code === 'ENOENT') return null;
      throw e;
    }
  },
  write: async (k: string, v: string) => writeFile(tmp + '/' + k, v, { mode: 0o600 }),
  remove: async (k: string) => rm(tmp + '/' + k, { force: true }),
};
await endpoints.init(storage, fetch);
const first = 'balance_' + 'a'.repeat(64),
  second = 'balance_' + 'b'.repeat(64);
const epoch = snapshots.generation();
const view = JSON.stringify({ at: Date.now(), balance: { items: [] } });
await Promise.all([snapshots.write(first, view, epoch), snapshots.write(second, view, epoch)]);
assert.equal(await snapshots.read(first, epoch), view);
assert.equal(await snapshots.read(second, epoch), view);
await assert.rejects(snapshots.write('direct_rpc_v1', '', epoch));
await Promise.all([
  snapshots.write(first, view, epoch),
  snapshots.clear(),
  snapshots.write(second, view, epoch),
]);
assert.equal(
  (await readdir(tmp)).filter((k) => k.includes('balance') || k.includes('snapshots')).length,
  0,
);
assert.equal(await snapshots.read(first, epoch), null);
await snapshots.write(first, view, snapshots.generation());
assert.equal(await snapshots.read(first, epoch), null);
assert.equal(await snapshots.read(first, snapshots.generation()), view);
await snapshots.clear();
console.log('PASS real filesystem snapshots, remove and reset with stale and concurrent writers');
const seen: string[] = [];
const icon = await readFile('apps/mobile/assets/images/icon.png');
const server = createServer(
  { cert: await readFile(tmp + '/server.crt'), key: await readFile(tmp + '/server.key') },
  (req, res) => {
    seen.push(req.url!);
    if (req.url === '/redirect') res.writeHead(302, { location: '/unapproved' }).end();
    else if (req.url === '/large') {
      res.writeHead(200, { 'content-type': 'image/png' });
      res.write(icon);
      res.end(icon);
    } else if (req.url === '/wrong')
      res.writeHead(200, { 'content-type': 'image/png' }).end('<svg>invalid</svg>');
    else if (req.url === '/wait') {
      res.writeHead(200, { 'content-type': 'image/png' });
      res.write(icon.subarray(0, 128));
    } else res.writeHead(200, { 'content-type': 'image/png' }).end(icon);
  },
);
server.listen(0, '127.0.0.1');
await once(server, 'listening');
try {
  const origin = 'https://127.0.0.1:' + server.address().port;
  const image = (ref: string) => remoteImage(origin + ref, AbortSignal.timeout(3000), fetch);
  await assert.rejects(image('/off'));
  await endpoints.save({ ...initialPolicy(), images: true, customOnly: true });
  await assert.rejects(image('/only'));
  assert.equal(seen.length, 0);
  await endpoints.save({ ...initialPolicy(), images: true });
  await assert.rejects(
    remoteImage('https://api.salmonwallet.io/image', AbortSignal.timeout(1000), fetch),
    /restricted/,
  );
  assert.equal(await image('/ok'), 'data:image/png;base64,' + icon.toString('base64'));
  for (const path of ['/redirect', '/large', '/wrong']) await assert.rejects(image(path));
  const received = once(server, 'request');
  const aborted = assert.rejects(image('/wait'));
  await received;
  await endpoints.save(initialPolicy());
  await aborted;
  assert.deepEqual(seen, ['/ok', '/redirect', '/large', '/wrong', '/wait']);
  console.log(
    'PASS TLS PNG byte comparison, redirect target never contacted, rejection of oversize / invalid content, cancellation on privacy change',
  );
} finally {
  server.closeAllConnections();
  server.close();
}
