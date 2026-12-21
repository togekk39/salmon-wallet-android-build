import { strict as assert } from 'node:assert';
import { execFileSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { BIP32Factory } from 'bip32';
import * as ecc from '@bitcoinerlab/secp256k1';
import { payments, networks, Transaction } from 'bitcoinjs-lib';
import {
  createTransferTransaction,
  estimateBitcoinFee,
} from '../../work/upstream/packages/shared/src/blockchain/bitcoin/transfer';
import { BITCOIN_NETWORKS } from '../../work/upstream/packages/shared/src/blockchain/bitcoin/networks';
import { bitcoinProvider } from '../../work/upstream/packages/shared/src/direct/bitcoin';
import { endpoints, initialPolicy } from '../../work/upstream/packages/shared/src/direct/endpoints';
import { optionalPrices } from '../../work/upstream/packages/shared/src/direct/market';
import { readFileSync, writeFileSync } from 'node:fs';

async function regtest() {
  const [cli, home] = process.argv.slice(3);
  const call = (...args: string[]) =>
    execFileSync(cli, ['-regtest', '-datadir=' + home, ...args], {
      encoding: 'utf8',
      timeout: 30000,
    }).trim();
  assert.equal(JSON.parse(call('getblockchaininfo')).chain, 'regtest');
  assert.equal(call('getconnectioncount'), '0');
  const network = networks.regtest;
  const wallet = BIP32Factory(ecc).fromSeed(randomBytes(32), network);
  const derive = (index: number) => wallet.derivePath("m/84'/1'/0'/0/" + index);
  const receive = (node) => payments.p2wpkh({ pubkey: node.publicKey, network }).address!;
  const node = derive(0),
    address = receive(node),
    dest = receive(derive(1));
  const hashes = JSON.parse(call('generatetoaddress', '101', address));
  assert.equal(hashes.length, 101);
  const list = async (_id, owner) => {
    assert.equal(owner, address);
    const scan = JSON.parse(call('scantxoutset', 'start', JSON.stringify(['addr(' + owner + ')'])));
    assert.equal(scan.success, true);
    return scan.unspents
      .filter((u) => scan.height - u.height >= 100)
      .map((u) => ({ txid: u.txid, vout: u.vout, satoshis: Math.round(u.amount * 1e8) }));
  };
  const parent = async (_id, id) => call('getrawtransaction', id);
  const chain = { ...BITCOIN_NETWORKS['bitcoin-testnet'], config: { network } };
  const created = await createTransferTransaction(
    chain,
    { node, address, publicKey: node.publicKey },
    dest,
    0.005,
    list,
    parent,
  );
  const raw = Transaction.fromHex(created.serializedTx);
  assert.equal(raw.getId(), created.txId);
  assert.equal(raw.ins.length, 1);
  assert.equal(raw.outs.length, 2);
  const fee = estimateBitcoinFee(1, 2);
  assert.equal(5000000000 - raw.outs.reduce((n, o) => n + Number(o.value), 0), fee);
  const [check] = JSON.parse(call('testmempoolaccept', JSON.stringify([created.serializedTx])));
  assert.equal(check.allowed, true);
  const sent = call('sendrawtransaction', created.serializedTx);
  assert.equal(sent, created.txId);
  call('generatetoaddress', '1', address);
  assert.equal(JSON.parse(call('getrawtransaction', sent, 'true')).confirmations, 1);
  const received = JSON.parse(
    call('scantxoutset', 'start', JSON.stringify(['addr(' + dest + ')'])),
  );
  assert.equal(received.total_amount, 0.005);
  console.log(
    'PASS isolated regtest, real UTXO, parent transaction, PSBT signing, fee ' +
      fee +
      ' sat, mempool, broadcast, mining, receipt and confirmation',
  );
}
async function publicReads() {
  const tmp = process.argv[3];
  const state = {
    read: async (k) => {
      try {
        return readFileSync(tmp + '/' + k, 'utf8');
      } catch (e) {
        if (e.code === 'ENOENT') return null;
        throw e;
      }
    },
    write: async (k, v) => writeFileSync(tmp + '/' + k, v),
  };
  await endpoints.init(state, fetch);
  const id = 'bitcoin-testnet',
    api = bitcoinProvider(id);
  const sample = await endpoints.run(id, async (n, epoch) => {
    const read = (path) => endpoints.request(n.http + path, {}, [epoch]);
    const block = String(await read('/block-height/2500000')).trim();
    assert.match(block, /^[0-9a-f]{64}$/);
    const rows = JSON.parse(await read('/block/' + block + '/txs'));
    for (const row of rows)
      for (const output of row.vout)
        if (output.scriptpubkey_address)
          return { account: output.scriptpubkey_address, hash: row.txid };
    throw new Error('No address in block');
  });
  const prev = await api.hex(sample.hash);
  assert.equal(Transaction.fromHex(prev).getId(), sample.hash);
  assert((await api.status(sample.hash)).confirmed);
  const unspent = await api.utxos(sample.account);
  assert(Array.isArray(unspent));
  const recent = await api.history(sample.account);
  assert(recent.items.length > 0);
  console.log(
    'PASS public Testnet Esplora, genesis, on-chain transaction, verified txid, status, UTXOs, history',
  );
  const basket = [
    { symbol: 'SOL', name: 'Solana', amount: 1e9, decimals: 9, uiAmount: 1, coingeckoId: 'solana' },
  ];
  for (const prices of ['jupiter', 'coingecko'] as const) {
    await endpoints.save({ ...initialPolicy(), prices });
    const result = await optionalPrices('solana-mainnet', basket);
    assert.equal(result[0].amount, 1e9);
    console.log(
      (result[0].usdBalance > 0 ? 'READ price ' : 'UNAVAILABLE price ') +
        prices +
        '; native units intact',
    );
    await endpoints.save({ ...initialPolicy(), prices, customOnly: true });
    assert.equal(await optionalPrices('solana-mainnet', basket), basket);
  }
}
if (process.argv[2] === 'regtest') await regtest();
else if (process.argv[2] === 'read') await publicReads();
else throw new Error('Choose an isolated test or public reads');
