// Public-data fork, without external signing authority or a remote write path.
// The two mint accounts are byte-for-byte reads. Source SPL balances are
// local validator genesis allocations, never real USDC or real stock claims.
import { strict as assert } from 'node:assert';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { setTimeout as sleep } from 'node:timers/promises';
import { address, createSolanaRpc, generateKeyPairSigner, lamports, some, none } from '@solana/kit';
import { stringifyJsonWithBigInts } from '@solana/rpc-spec-types';
import {
  getTokenEncoder,
  getMintDecoder,
  AccountState,
  findAssociatedTokenPda,
  TOKEN_2022_PROGRAM_ADDRESS,
} from '@solana-program/token-2022';
import {
  createTransfer,
  estimateFee,
} from '../../work/upstream/packages/shared/src/blockchain/solana/transfer';
import { genesis } from '../../work/upstream/packages/shared/src/direct/endpoints';

const spl = address('TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA');
const tokens = [
  {
    label: 'USDC',
    mint: address('EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v'),
    program: spl,
    decimals: 6,
    amount: '1.002003',
  },
  {
    label: 'Jupiter-listed AAPLx',
    mint: address('XsbEhLAtcf6HdfpFZ5xEMdqW8nfAvcsP5bdudRLJzJp'),
    program: TOKEN_2022_PROGRAM_ADDRESS,
    decimals: 8,
    amount: '0.125',
  },
];
const base = 'http://127.0.0.1:18899';
const dir = process.argv[2];
const args = [
  '--bind-address',
  '127.0.0.1',
  '--rpc-port',
  '18899',
  '--faucet-port',
  '18990',
  '--gossip-port',
  '18992',
  '--ledger',
  dir + '/issuer-ledger',
  '--quiet',
];
async function publicRecords() {
  const rpc = createSolanaRpc('https://api.mainnet-beta.solana.com');
  assert.equal(await rpc.getGenesisHash().send(), genesis['solana-mainnet']);
  return (
    await rpc
      .getMultipleAccounts(
        tokens.map((t) => t.mint),
        { encoding: 'base64', commitment: 'finalized' },
      )
      .send()
  ).value;
}
function allocate(pubkey, account) {
  const file = dir + '/' + pubkey + '.json';
  writeFileSync(file, stringifyJsonWithBigInts({ pubkey, account }), { mode: 0o600, flag: 'wx' });
  args.push('--account', pubkey, file);
}
async function run() {
  const originals = await publicRecords();
  const sender = await generateKeyPairSigner(),
    receiver = await generateKeyPairSigner();
  const initial = 1_000_000_000n;
  const allocations = [];
  for (const [i, { mint, program, decimals }] of tokens.entries()) {
    const origin = originals[i];
    assert(origin && origin.owner === program && !origin.executable && origin.data[1] === 'base64');
    const meta = getMintDecoder().decode(Buffer.from(origin.data[0], 'base64'));
    assert(meta.isInitialized && meta.decimals === decimals);
    allocate(mint, origin);
    const [ata] = await findAssociatedTokenPda({
      owner: sender.address,
      mint,
      tokenProgram: program,
    });
    const extensions =
      program === spl
        ? none()
        : some([
            { __kind: 'ImmutableOwner' },
            { __kind: 'TransferHookAccount', transferring: false },
            { __kind: 'PausableAccount' },
          ]);
    const encoded = getTokenEncoder().encode({
      mint,
      owner: sender.address,
      amount: initial,
      state: AccountState.Initialized,
      delegate: none(),
      delegatedAmount: 0n,
      isNative: none(),
      closeAuthority: none(),
      extensions,
    });
    allocate(ata, {
      owner: program,
      data: [Buffer.from(encoded).toString('base64'), 'base64'],
      executable: false,
      rentEpoch: 0n,
      lamports: 10_000_000n,
      space: encoded.length,
    });
    allocations.push(ata);
  }
  const validator = spawn(dir + '/solana-release/bin/solana-test-validator', args, {
    cwd: dir,
    stdio: 'ignore',
    env: { PATH: process.env.PATH, HOME: dir, SOLANA_METRICS_CONFIG: '', RAYON_NUM_THREADS: '3' },
  });
  try {
    let ready = false;
    for (let i = 0; i < 60; i++) {
      assert.equal(validator.exitCode, null, 'Isolated validator failed to start');
      try {
        if ((await (await fetch(base + '/health')).text()) === 'ok') {
          ready = true;
          break;
        }
      } catch (e) {
        if (e.cause?.code !== 'ECONNREFUSED') throw e;
      }
      await sleep(1000);
    }
    assert(ready);
    await sleep(18000);
    const rpc = createSolanaRpc(base);
    const id = await rpc.getGenesisHash().send();
    assert(!Object.values(genesis).includes(id));
    async function settle(signature) {
      for (let i = 0; i < 75; i++) {
        const result = (await rpc.getSignatureStatuses([signature]).send()).value[0];
        if (result) {
          assert.equal(result.err, null);
          if (result.confirmationStatus === 'finalized') return;
        }
        await sleep(500);
      }
      throw Error('not finalized');
    }
    await settle(await rpc.requestAirdrop(sender.address, lamports(1_000_000_000n)).send());
    for (const [i, { mint, label, program, decimals, amount }] of tokens.entries()) {
      const clone = (await rpc.getAccountInfo(mint, { encoding: 'base64' }).send()).value;
      assert(clone?.owner === program && clone.data[0] === originals[i].data[0]);
      const digest = createHash('sha256')
        .update(Buffer.from(clone.data[0], 'base64'))
        .digest('hex');
      console.log(
        'PASS exact public mint bytes on isolated genesis',
        label,
        decimals,
        'decimals SHA256',
        digest,
      );
      const src = allocations[i];
      const [dst] = await findAssociatedTokenPda({
        owner: receiver.address,
        mint,
        tokenProgram: program,
      });
      const balance = async (ata) =>
        BigInt((await rpc.getTokenAccountBalance(ata).send()).value.amount);
      assert.equal(await balance(src), initial);
      assert.equal((await rpc.getAccountInfo(dst, { encoding: 'base64' }).send()).value, null);
      let costs;
      const options = {
        review: true,
        version: 0,
        decimals,
        amountText: amount,
        onCosts: (v) => {
          costs = v;
        },
      };
      const fee = await estimateFee(rpc, sender, receiver.address, mint, Number(amount), options);
      assert(fee > 0 && costs && BigInt(costs.rawUnits) > 0n && BigInt(costs.withheldUnits) === 0n);
      if (program !== spl) assert(costs.permanentDelegate);
      assert.equal(await rpc.getGenesisHash().send(), id);
      const transfer = await createTransfer(
        rpc,
        sender,
        receiver.address,
        mint,
        Number(amount),
        options,
      );
      await settle(transfer.txId);
      const debit = initial - (await balance(src));
      assert(debit > 0n);
      assert.equal(await balance(dst), debit);
      assert.equal(debit, BigInt(costs.rawUnits));
      const displayed = (await rpc.getTokenAccountBalance(dst).send()).value;
      assert.equal(Number(displayed.uiAmountString), Number(amount));
      const account = (await rpc.getAccountInfo(dst, { encoding: 'base64' }).send()).value;
      assert(account.owner === program && account.lamports === BigInt(costs.rentLamports));
      console.log(
        'PASS local genesis allocation',
        label,
        'simulation, signing, finality, exact debit and receipt, ATA rent. Units',
        String(debit),
      );
    }
  } finally {
    if (validator.exitCode === null) {
      const exit = once(validator, 'exit');
      validator.kill('SIGTERM');
      await exit;
    }
  }
}
run().catch((e) => {
  console.error(
    'Fork verification unavailable',
    e.name,
    e.context?.__code ?? '',
    String(e.stack)
      .match(/issuer\.mjs:\d+/g)
      ?.slice(0, 4),
  );
  process.exitCode = 1;
});
