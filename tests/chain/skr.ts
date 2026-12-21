// Check the production read path against current public program activity.
// No wallet inputs, third-party index, signing, addresses or txids in logs.
import { strict as assert } from 'node:assert';
import { setTimeout as delay } from 'node:timers/promises';
import { readFile, writeFile, rm } from 'node:fs/promises';
import { address, getAddressDecoder } from '@solana/kit';
import { endpoints } from '../../work/upstream/packages/shared/src/direct/endpoints';
import { directSolana } from '../../work/upstream/packages/shared/src/direct/rpc';
import { snapshots } from '../../work/upstream/packages/shared/src/direct/snapshots';
import { recordStake } from '../../work/upstream/packages/shared/src/direct/skr-history';
import { getSkrStake } from '../../work/upstream/packages/shared/src/api/services/staking';

async function main() {
  const dir = process.argv[2];
  const calls = new Set<string>();
  await endpoints.init(
    {
      read: async (key) =>
        readFile(dir + '/' + key, 'utf8').catch((e) => {
          if (e.code === 'ENOENT') return null;
          throw e;
        }),
      write: async (k, v) => writeFile(dir + '/' + k, v),
      remove: async (k) => rm(dir + '/' + k, { force: true }),
    },
    async (input, init) => {
      assert.equal(new URL(String(input)).origin, 'https://api.mainnet-beta.solana.com');
      const method = JSON.parse(init.body).method;
      assert(
        [
          'getSignaturesForAddress',
          'getTransaction',
          'getMultipleAccounts',
          'getGenesisHash',
          'getTokenAccountsByOwner',
          'getProgramAccounts',
        ].includes(method),
      );
      await delay(1250);
      calls.add(method);
      return fetch(input, init);
    },
  );
  const program = address('SKRskrmtL83pcL4YqLWt6iPefDqwXQWHSw9S9vz94BZ');
  const rpc = directSolana('solana-mainnet').rpc;
  const signatures = await rpc
    .getSignaturesForAddress(program, { limit: 20, commitment: 'confirmed' })
    .send();
  let found = false;
  for (const { signature, err } of signatures.filter((r) => r.err === null).slice(0, 6)) {
    assert.equal(err, null);
    const tx = await rpc
      .getTransaction(signature, {
        commitment: 'confirmed',
        encoding: 'jsonParsed',
        maxSupportedTransactionVersion: 0,
      })
      .send();
    if (!tx || tx.meta?.err !== null) continue;
    const keys = tx.transaction.message.accountKeys.filter((k) => k.writable).map((k) => k.pubkey);
    const { value } = await rpc
      .getMultipleAccounts(keys, {
        encoding: 'base64',
        commitment: 'confirmed',
      })
      .send();
    const index = value.findIndex(
      (v) => v?.owner === program && Buffer.from(v.data[0], 'base64').length === 169,
    );
    if (index < 0) continue;
    const stake = Buffer.from(value[index].data[0], 'base64');
    const user = getAddressDecoder().decode(stake, 41);
    const result = await getSkrStake(user);
    const position = result.positions.find((p) => p.address === keys[index]);
    if (!position || BigInt(position.staked) === 0n) continue;
    assert.equal(result.mint, 'SKRbvo6Gf7GondiT3BbTfuRDPqLWei4j2Qy2NPGZhW3');
    assert.equal(result.decimals, 6);
    assert.equal(position.guardian.pool, getAddressDecoder().decode(stake, 73));
    assert(
      BigInt(result.liquid) >= 0n &&
        BigInt(result.sharePrice) > 0n &&
        BigInt(result.totalStaked) > 0n,
    );
    assert(BigInt(position.staked) > 0n || BigInt(position.unstaking?.amount ?? '0') > 0n);
    assert(result.historyAvailable === true && result.apy === null);
    if (BigInt(position.staked) > 0n) {
      assert(
        result.historySince && result.historySince > 0 && result.historySince <= Date.now() + 60000,
      );
      const stored = JSON.parse(await readFile(dir + '/direct_snapshots_v1', 'utf8'));
      assert(stored.length > 0);
      const records = JSON.parse(await readFile(dir + '/' + stored[0], 'utf8'));
      assert(records.length === 1 && records[0].at === result.historySince);
      assert(position.history.length === 0);
      console.log('PASS SKR real clock snapshot saved, no unobserved yield');
      const next = await getSkrStake(user);
      const saved = JSON.parse(await readFile(dir + '/' + stored[0], 'utf8'));
      assert(next.historyAvailable && next.apy === null);
      assert(saved.length === 2 && saved[1].slot > saved[0].slot && saved[1].at > saved[0].at);
      const epoch = snapshots.generation();
      await snapshots.clear();
      await assert.rejects(readFile(dir + '/' + stored[0]), { code: 'ENOENT' });
      await assert.rejects(recordStake(position, saved[0], epoch));
      console.log('PASS two SKR bank snapshots, removal and stale-write protection');

      // Arithmetic unit cases in a separate, cleared test store. These are
      // input vectors, not historical prices or evidence of investment returns.
      const day = 86400000;
      const rate = (days: number, shares = 1000000000n, active = true) =>
        recordStake(
          position,
          {
            at: saved[1].at + days * day,
            slot: saved[1].slot + days * 216000,
            price: String(1000000000n + BigInt(days) * 100000n),
            basis: '1000000000',
            shares: String(shares),
            active,
          },
          snapshots.generation(),
        );
      assert.equal((await rate(0)).apy, null);
      assert.equal((await rate(6)).apy, null);
      const week = await rate(7);
      assert(week.apy !== null && Math.abs(week.apy - (1.0007 ** (365 / 7) - 1)) < 1e-12);
      assert.equal(
        week.history.reduce((a, e) => a + BigInt(e.earned), 0n),
        700000n,
      );
      await assert.rejects(rate(6));
      const deposit = await rate(8, 2000000000n);
      assert.equal(deposit.apy, null);
      assert.deepEqual(deposit.history, []);
      const inactive = await rate(16, 2000000000n, false);
      assert.equal(inactive.apy, null);
      assert.deepEqual(inactive.history, []);
      await snapshots.clear();
      console.log(
        'PASS SKR arithmetic unit vectors only, seven-day boundary, deposits and guardian changes',
      );
    }
    assert(calls.has('getProgramAccounts') && calls.has('getTokenAccountsByOwner'));
    found = true;
    console.log(
      'PASS SKR public position, guardian, program-derived addresses, liquid and staked units, no estimated APY or fake history',
    );
    break;
  }
  assert(found, 'No verifiable public SKR position in recent sample');
}
main().catch((e) => {
  const line = String(e.stack)
    .match(/stake\.mjs:\d+/g)
    ?.slice(0, 3);
  console.error('SKR read unavailable', e.name, e.category ?? '', e.context?.__code ?? '', line);
  process.exitCode = 1;
});
