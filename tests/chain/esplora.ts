import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import { createServer } from 'node:tls';
import { once } from 'node:events';
import { randomBytes } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { setTimeout as delay } from 'node:timers/promises';
import { BIP32Factory } from 'bip32';
import * as ecc from '@bitcoinerlab/secp256k1';
import { networks, payments, Transaction } from 'bitcoinjs-lib';
import { bitcoinProvider } from '../../work/upstream/packages/shared/src/direct/bitcoin';
import {
  genesis,
  initialPolicy,
  endpoints,
} from '../../work/upstream/packages/shared/src/direct/endpoints';
import { BITCOIN_NETWORKS } from '../../work/upstream/packages/shared/src/blockchain/bitcoin/networks';
import { createTransferTransaction } from '../../work/upstream/packages/shared/src/blockchain/bitcoin/transfer';
import {
  fetchUtxos,
  fetchTransactionHex,
  broadcastTransaction,
  fetchBitcoinAccountBalance,
} from '../../work/upstream/packages/shared/src/api/services/bitcoin';

const [tmp, container] = process.argv.slice(2);
assert.match(container, /^[a-f0-9]{64}$/);
const run = (...args: string[]) =>
  execFileSync(
    'docker',
    ['exec', container, 'bitcoin-cli', '-regtest', '-datadir=/home/bitcoin/.bitcoin', ...args],
    { encoding: 'utf8', timeout: 30000 },
  ).trim();
assert.equal(JSON.parse(run('getblockchaininfo')).chain, 'regtest');
const chain = 'bitcoin-testnet';
// P2PKH addresses use the same encoding on regtest and testnet. Pin *this
// process only* to the actual Core block 0, and never modify an RPC response.
const block0 = run('getblockhash', '0');
assert(!Object.values(genesis).includes(block0));
genesis[chain] = block0;
const streams = new Set<any>();
// Transport only. Forward the original Esplora HTTP bytes through Docker
// stdin/stdout. No port on the containers is exposed to the LAN or host.
const proxy = createServer(
  { key: readFileSync(tmp + '/server.key'), cert: readFileSync(tmp + '/server.crt') },
  (socket) => {
    streams.add(socket);
    const pipe = spawn(
      'docker',
      [
        'exec',
        '-i',
        container,
        'bash',
        '-c',
        'exec 4<&0 3<>/dev/tcp/127.0.0.1/3002; cat <&4 >&3 & cat <&3',
      ],
      { stdio: ['pipe', 'pipe', 'ignore'] },
    );
    pipe.on('exit', () => socket.destroy());
    socket.on('close', () => {
      streams.delete(socket);
      pipe.stdin.end();
      pipe.kill();
    });
    pipe.stdin.on('error', () => socket.destroy());
    socket.on('error', () => pipe.kill());
    socket.pipe(pipe.stdin);
    pipe.stdout.pipe(socket);
  },
);
proxy.listen(0, '127.0.0.1');
await once(proxy, 'listening');
async function waitFor<T>(query: () => Promise<T>, predicate: (x: T) => boolean) {
  for (let n = 0; n < 40; n++) {
    const value = await query();
    if (predicate(value)) return value;
    await delay(800);
  }
  throw Error('Index did not catch up');
}
try {
  const state = tmp + '/state.json';
  await endpoints.init(
    {
      read: async () => {
        try {
          return readFileSync(state, 'utf8');
        } catch (e) {
          if (e.code === 'ENOENT') return null;
          throw e;
        }
      },
      write: async (_, data) => writeFileSync(state, data),
    },
    fetch,
  );
  const endpoint = { http: 'https://127.0.0.1:' + proxy.address().port };
  await endpoints.save({ ...initialPolicy(), customOnly: true, nodes: { [chain]: [endpoint] } });
  await endpoints.probe(chain, endpoint);
  console.log('PASS live Esplora HTTPS genesis matches Bitcoin Core block zero');
  const wallet = BIP32Factory(ecc).fromSeed(randomBytes(32), networks.testnet);
  const leaf = (i: number) => wallet.derivePath("m/44'/1'/0'/0/" + i);
  const receive = (i: number) =>
    payments.p2pkh({ pubkey: leaf(i).publicKey, network: networks.testnet }).address!;
  const address = receive(0),
    dest = receive(1);
  run('generatetoaddress', '1', address);
  run('generatetoaddress', '100', receive(2));
  const api = bitcoinProvider(chain);
  const coins = await waitFor(
    () => api.utxos(address),
    (list) => list.length > 0,
  );
  assert.equal(coins.length, 1);
  assert.equal(coins[0].satoshis, 5000000000);
  const parent = Transaction.fromHex(await api.hex(coins[0].txid));
  assert.equal(parent.getId(), coins[0].txid);
  const node = leaf(0);
  const created = await createTransferTransaction(
    BITCOIN_NETWORKS[chain],
    { node, address, publicKey: node.publicKey },
    dest,
    0.005,
    fetchUtxos,
    fetchTransactionHex,
  );
  const tx = Transaction.fromHex(created.serializedTx);
  assert.equal(tx.getId(), created.txId);
  const fee = 5000000000 - tx.outs.reduce((n, v) => n + Number(v.value), 0);
  assert.equal(fee, 446);
  const result = await broadcastTransaction(chain, address, created.serializedTx);
  assert(result.success && result.txId === tx.getId());
  assert.deepEqual(JSON.parse(run('getrawmempool')), [created.txId]);
  const before = await waitFor(
    () => api.history(dest),
    (h) => h.items.some((x) => x.id === created.txId),
  );
  assert.equal(before.items.find((x) => x.id === created.txId)?.confirmations, 0);
  console.log(
    'PASS real Esplora UTXO, parent txid, wallet PSBT, 446 sat fee, /tx broadcast and unconfirmed history',
  );
  run('generatetoaddress', '1', receive(2));
  await waitFor(
    () => api.status(created.txId),
    (s) => s.confirmed,
  );
  const after = await api.history(dest);
  assert(
    after.items.some((x) => x.id === created.txId && x.confirmations === 1 && x.amount === 500000),
  );
  const paid = await fetchBitcoinAccountBalance(chain, dest);
  assert.equal(Number(paid[0].uiAmount), 0.005);
  assert.equal((await api.utxos(address))[0].satoshis, 5000000000 - 500000 - fee);
  console.log(
    'PASS mined Esplora confirmation, exact amount received and correct change, no external network',
  );
} finally {
  for (const socket of streams) socket.destroy();
  proxy.close();
}
