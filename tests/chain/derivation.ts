import assert from 'node:assert/strict';
import { mkdtemp, rm, writeFile, readFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { resolve } from 'node:path';
import {
  endpoints,
  initialPolicy,
} from '../../work/upstream/packages/shared/src/direct/endpoints';
import { entropyToMnemonic } from '@scure/bip39';
import { wordlist } from '@scure/bip39/wordlists/english.js';
import { restoreAccount } from '../../work/upstream/packages/shared/src/hooks/useAccounts';
import { ensureMirrorNetworks } from '../../work/upstream/packages/shared/src/utils/derived-accounts';
async function check() {
  const dir = await mkdtemp(resolve(tmpdir(), 'avd-btc-'));
  try {
    const local = {
      read: async (k) =>
        readFile(resolve(dir, k), 'utf8').catch((e) => {
          if (e.code === 'ENOENT') return null;
          throw e;
        }),
      write: async (k, v) => writeFile(resolve(dir, k), v),
      remove: async (k) => rm(resolve(dir, k)),
    };
    await endpoints.init(local, fetch);
    await endpoints.save({
      ...initialPolicy(),
      customOnly: true,
      nodes: { 'bitcoin-regtest': [{ http: 'https://127.0.0.1:18898' }] },
    });
    // Published all-zero BIP39 example. This check never connects to a network.
    const secret = {
      kind: 'mnemonic',
      mnemonic: entropyToMnemonic(new Uint8Array(16), wordlist),
    };
    const pathIndexes = { 'solana-mainnet': [0], 'bitcoin-mainnet': [0] };
    const base = await restoreAccount({ secret, pathIndexes });
    const missing = [
      'bitcoin-testnet',
      'bitcoin-regtest',
      'solana-testnet',
      'solana-devnet',
    ];
    const derived = await ensureMirrorNetworks(base, missing);
    assert.equal(derived.length, missing.length);
    for (const entry of derived) pathIndexes[entry.network.id] = [entry.index];
    await endpoints.init(local, fetch);
    const recovered = await restoreAccount({
      secret,
      pathIndexes: JSON.parse(JSON.stringify(pathIndexes)),
    });
    const registry = recovered.networksAccounts;
    for (const [id, slots] of Object.entries(base.networksAccounts))
      assert(
        slots[0].getReceiveAddress() === registry[id][0].getReceiveAddress(),
      );
    for (const entry of derived)
      assert(
        entry.getReceiveAddress() ===
          registry[entry.network.id][0].getReceiveAddress(),
      );
    assert(
      registry['bitcoin-regtest'][0].getReceiveAddress() ===
        'n1M8ZVQtL7QoFvGMg24D6b2ojWvFXCGpoS',
    );
    console.log(
      'PASS offline initial account, mirror creation, path index reload, same 6 addresses and exact Regtest fixture',
    );
  } finally {
    await rm(dir, { recursive: true });
  }
}
check().catch(() => {
  console.error(
    'Offline wallet restoration or derived addresses did not match',
  );
  process.exitCode = 1;
});
